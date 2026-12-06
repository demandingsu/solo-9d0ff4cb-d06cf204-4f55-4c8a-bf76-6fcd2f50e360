"""批阅引擎：把一份完整录入（题面 + 至多两层分支树）批阅成结构化报告。

同一份 :class:`Problem` 只计算一次真值集合 ``T``，所有末支结论与
整题 / 父支覆盖结论都由 ``T`` 与“各层条件交集”派生，保证上下层
结论对应同一份题面（报告带 problem_hash 与 statement_text 快照）。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from fractions import Fraction
from typing import Any, Optional

from .mathset import (
    Interval,
    Union,
    contains_interval,
    fmt_decimal,
    fmt_fraction,
    interval_dict,
    interval_text,
    intersect_intervals,
    intersect_u,
    make_interval,
    merge_unions,
    representative_point,
    subtract_u,
    union_dict,
    union_from_atoms,
    union_contains_point,
    whole_line,
)
from .parsing import EntryError, parse_answer, parse_condition, parse_factor

MAX_TOP_BRANCHES = 8
MAX_CHILD_BRANCHES = 8

OP_SYMBOL = {">": ">", "<": "<", ">=": "≥", "<=": "≤"}
_OP_ALIASES = {
    ">": ">", "＞": ">",
    "<": "<", "＜": "<",
    "≥": ">=", "＞=": ">=", ">=": ">=",
    "≤": "<=", "＜=": "<=", "<=": "<=",
}


class ValidationError(Exception):
    """录入校验失败；``errors`` 为带位置的错误字典列表。"""

    def __init__(self, errors: list[dict]):
        super().__init__(f"{len(errors)} 处录入错误")
        self.errors = errors


def _error(loc: str, message: str, position: Optional[int] = None,
           text: Optional[str] = None) -> dict:
    return {"loc": loc, "message": message, "position": position, "text": text}


def _entry_error_dict(exc: EntryError) -> dict:
    return exc.to_dict()


def normalize_op(raw: Any) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    return _OP_ALIASES.get(raw.strip())


@dataclass(frozen=True)
class Factor:
    a: int
    b: int
    raw: str

    @property
    def root(self) -> Fraction:
        return Fraction(-self.b, self.a)


@dataclass(frozen=True)
class Problem:
    op: str
    numerator: list[Factor]
    denominator: list[Factor]


@dataclass
class Node:
    loc: str
    condition_text: str
    cond: Optional[Interval]
    is_leaf: bool
    bid: Optional[str] = None
    answer_text: Optional[str] = None
    answer: Optional[Union] = None
    children: list["Node"] = field(default_factory=list)


# ---------------------------------------------------------------------------
# 题面解析与结构校验（一次性收集全部错误）
# ---------------------------------------------------------------------------

def _parse_factor_list(value: Any, loc: str, errors: list[dict],
                       out: list[Factor]) -> None:
    if not isinstance(value, list):
        errors.append(_error(loc, "因式必须是最多 4 个文本输入框组成的列表"))
        return
    if len(value) > 4:
        errors.append(_error(loc, "分子 / 分母最多填写 4 个一次因式", None, str(value)))
    for i, item in enumerate(value):
        item_loc = f"{loc}[{i}]"
        if item is None or (isinstance(item, str) and item.strip() == ""):
            continue
        if not isinstance(item, str):
            errors.append(_error(item_loc, "因式必须是文本，例如 x-1、2x+3"))
            continue
        try:
            a, b = parse_factor(item, item_loc)
        except EntryError as exc:
            errors.append(_entry_error_dict(exc))
            continue
        out.append(Factor(a=a, b=b, raw=item.strip()))


def _parse_problem(payload: dict, errors: list[dict]) -> Optional[Problem]:
    p = payload.get("problem")
    if not isinstance(p, dict):
        errors.append(_error("problem", "缺少题面 problem 对象"))
        return None

    op = normalize_op(p.get("op"))
    if op not in OP_SYMBOL:
        errors.append(_error(
            "problem.op",
            f"比较符无效：{p.get('op')!r}；只能是 >、<、>=（≥）、<=（≤）",
            0 if p.get("op") is not None else None,
            str(p.get("op")),
        ))
        op = ">="

    numerator: list[Factor] = []
    denominator: list[Factor] = []
    _parse_factor_list(p.get("numerator"), "problem.numerator", errors, numerator)
    _parse_factor_list(p.get("denominator"), "problem.denominator", errors, denominator)

    if not numerator:
        errors.append(_error("problem.numerator", "分子至少填写一个一次因式（留空的行不算）"))
    if not denominator:
        errors.append(_error("problem.denominator", "分母至少填写一个一次因式；分母为零的点始终排除"))
    return Problem(op=op, numerator=numerator, denominator=denominator)


def _parse_branch(raw: Any, loc: str, errors: list[dict], depth: int) -> Optional[Node]:
    if not isinstance(raw, dict):
        errors.append(_error(loc, "分支必须是对象"))
        return None

    cond_raw = raw.get("condition")
    cond: Optional[Interval] = None
    if not isinstance(cond_raw, str) or not cond_raw.strip():
        errors.append(_error(f"{loc}.condition", "请填写该分支的区间条件，例如 x<-1 或 1≤x<2"))
    else:
        try:
            cond = parse_condition(cond_raw, f"{loc}.condition")
        except EntryError as exc:
            errors.append(_entry_error_dict(exc))

    children_raw = raw.get("children")
    has_children = isinstance(children_raw, list) and len(children_raw) > 0

    if depth >= 2 and isinstance(children_raw, list) and len(children_raw) > 0:
        errors.append(_error(f"{loc}.children", "最多两层分支：第二层（末层）分支下不能再嵌套子分支"))

    if has_children and depth == 1:
        if len(children_raw) > MAX_CHILD_BRANCHES:
            errors.append(_error(f"{loc}.children", f"每个父支最多 {MAX_CHILD_BRANCHES} 个第二层分支"))
        children: list[Node] = []
        for j, child_raw in enumerate(children_raw[:MAX_CHILD_BRANCHES]):
            child = _parse_branch(child_raw, f"{loc}.children[{j}]", errors, depth + 1)
            if child is not None:
                children.append(child)
        return Node(
            loc=loc,
            bid=raw.get("id") if isinstance(raw.get("id"), str) else None,
            condition_text=cond_raw.strip() if isinstance(cond_raw, str) else "",
            cond=cond,
            is_leaf=False,
            children=children,
        )

    answer_raw = raw.get("answer")
    answer: Optional[Union] = None
    answer_text = ""
    if not isinstance(answer_raw, str) or not answer_raw.strip():
        errors.append(_error(f"{loc}.answer",
                             "末支必须填写解集；没有解请填 ∅ 或 空集（支持区间并集与单点）"))
    else:
        answer_text = answer_raw.strip()
        try:
            answer = parse_answer(answer_raw, f"{loc}.answer")
        except EntryError as exc:
            errors.append(_entry_error_dict(exc))
    return Node(
        loc=loc,
        bid=raw.get("id") if isinstance(raw.get("id"), str) else None,
        condition_text=cond_raw.strip() if isinstance(cond_raw, str) else "",
        cond=cond,
        is_leaf=True,
        answer_text=answer_text,
        answer=answer if answer is not None else [],
    )


def grade_payload(payload: Any) -> dict:
    if not isinstance(payload, dict):
        raise ValidationError([_error("payload", "请求体必须是 JSON 对象")])

    errors: list[dict] = []
    problem = _parse_problem(payload, errors)

    branches_raw = payload.get("branches")
    if not isinstance(branches_raw, list) or not branches_raw:
        errors.append(_error("branches", "至少需要一个第一层分支"))
        branches_raw = []
    elif len(branches_raw) > MAX_TOP_BRANCHES:
        errors.append(_error("branches", f"第一层分支最多 {MAX_TOP_BRANCHES} 个"))

    nodes: list[Node] = []
    for i, raw_branch in enumerate(branches_raw[:MAX_TOP_BRANCHES]):
        node = _parse_branch(raw_branch, f"branches[{i}]", errors, depth=1)
        if node is not None:
            nodes.append(node)

    if errors:
        raise ValidationError(errors)
    assert problem is not None  # 有错误时已抛出

    return build_report(problem, nodes, payload)


# ---------------------------------------------------------------------------
# 题面真值
# ---------------------------------------------------------------------------

def linear_text(a: int, b: int) -> str:
    if a == 1:
        ax = "x"
    elif a == -1:
        ax = "-x"
    else:
        ax = f"{a}x"
    if b == 0:
        return ax
    if b > 0:
        return f"{ax}+{b}"
    return f"{ax}{b}"


def statement_text(problem: Problem) -> str:
    num = "".join(f"({linear_text(f.a, f.b)})" for f in problem.numerator)
    den = "".join(f"({linear_text(f.a, f.b)})" for f in problem.denominator)
    return f"({num}) / ({den}) {OP_SYMBOL[problem.op]} 0"


def problem_hash(problem: Problem) -> str:
    canon = json.dumps(
        {"op": problem.op,
         "n": [[f.a, f.b] for f in problem.numerator],
         "d": [[f.a, f.b] for f in problem.denominator]},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:12]


def eval_at(problem: Problem, x: Fraction) -> tuple[Optional[Fraction], Fraction, Fraction]:
    """返回 ``(f(x), 分子值, 分母值)``；分母为 0 时 f(x) 为 None。"""
    num_value = Fraction(1)
    den_value = Fraction(1)
    for f in problem.numerator:
        num_value *= f.a * x + f.b
    for f in problem.denominator:
        den_value *= f.a * x + f.b
    if den_value == 0:
        return None, num_value, den_value
    return num_value / den_value, num_value, den_value


def compare_zero(value: Fraction, op: str) -> bool:
    if op == ">":
        return value > 0
    if op == ">=":
        return value >= 0
    if op == "<":
        return value < 0
    if op == "<=":
        return value <= 0
    raise ValueError(f"unknown op {op!r}")


def holds(problem: Problem, x: Fraction) -> bool:
    value, _, _ = eval_at(problem, x)
    if value is None:
        return False
    return compare_zero(value, problem.op)


def compute_truth(problem: Problem) -> tuple[Union, list[dict], list[Fraction], Union]:
    """计算 T（已排除分母零点）、临界点清单、分母根列表。"""
    info: dict[Fraction, dict] = {}

    def bucket(p: Fraction) -> dict:
        if p not in info:
            info[p] = {"numerator": [], "denominator": []}
        return info[p]

    for idx, f in enumerate(problem.numerator):
        bucket(f.root)["numerator"].append({"index": idx, "text": f.raw,
                                            "linear": linear_text(f.a, f.b)})
    for idx, f in enumerate(problem.denominator):
        bucket(f.root)["denominator"].append({"index": idx, "text": f.raw,
                                              "linear": linear_text(f.a, f.b)})

    pts = sorted(info)
    den_roots = sorted(p for p in pts if info[p]["denominator"])

    def gap_member(atom) -> bool:
        _, lo, hi = atom
        if lo is None and hi is not None:
            x = hi - Fraction(1)
        elif lo is not None and hi is None:
            x = lo + Fraction(1)
        elif lo is None and hi is None:
            x = Fraction(0)
        else:
            x = (lo + hi) / 2
        return holds(problem, x)

    def point_member(p: Fraction) -> bool:
        if info[p]["denominator"]:
            return False  # 分母为零：始终排除
        return holds(problem, p)

    truth = union_from_atoms(pts, lambda atom: (
        gap_member(atom) if atom[0] == "gap" else point_member(atom[1])  # type: ignore[index]
    ))

    domain = union_from_atoms(pts, lambda atom: (
        True if atom[0] == "gap"
        else not info[atom[1]]["denominator"]  # type: ignore[index]
    ))

    critical = []
    for p in pts:
        critical.append({
            "x": fmt_fraction(p),
            "decimal": fmt_decimal(p),
            "numerator_factors": info[p]["numerator"],
            "denominator_factors": info[p]["denominator"],
            "denominator_zero": bool(info[p]["denominator"]),
        })

    return truth, critical, den_roots, domain  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# 反例（可代入验算的具体点）
# ---------------------------------------------------------------------------

def _sign_word(value: Fraction) -> str:
    if value > 0:
        return "正数"
    if value < 0:
        return "负数"
    return "0"


def make_witness(problem: Problem, x: Fraction, kind: str,
                 scope: Optional[Interval] = None) -> dict:
    value, num_value, den_value = eval_at(problem, x)
    w = {
        "x": fmt_fraction(x),
        "decimal": fmt_decimal(x),
        "kind": kind,
        "value_text": fmt_fraction(value) if value is not None else None,
        "value_decimal": fmt_decimal(value) if value is not None else None,
        "numerator_value": fmt_fraction(num_value),
        "denominator_value": fmt_fraction(den_value),
    }
    sym = OP_SYMBOL[problem.op]
    if value is None:
        w.update(
            reason="denominator_zero",
            reason_label="分母为零 · 无定义",
            detail=f"x={fmt_fraction(x)} 时分母取值为 0，分式无定义；"
                   f"无论解集怎么写，该点都必须排除。",
        )
        return w
    if kind == "missing":
        w.update(
            reason="true_solution_missing",
            reason_label="真解被漏录",
            detail=f"代入得 f(x)={fmt_fraction(value)}，满足 {sym} 0；"
                   f"它属于按各层条件交集得到的标准真解，却不在录入解集中。",
        )
        return w
    # extra
    if scope is not None and not contains_interval(scope, x):
        w.update(
            reason="outside_scope",
            reason_label="超出本支条件范围",
            detail=f"x={fmt_fraction(x)} 不满足本支各层条件的交集"
                   f"（{interval_text(scope)}），不能归入本支。",
        )
    else:
        w.update(
            reason="inequality_false",
            reason_label="不满足原不等式",
            detail=f"代入得 f(x)={fmt_fraction(value)}（{_sign_word(value)}），"
                   f"不满足 {sym} 0，属于增解。",
        )
    return w


def witnesses_for(diff: Union, problem: Problem, kind: str,
                  scope: Optional[Interval] = None, limit: int = 6) -> list[dict]:
    out: list[dict] = []
    seen: set[str] = set()
    for iv in diff:
        if len(out) >= limit:
            break
        x = representative_point(iv)
        key = str(x)
        if key in seen:
            continue
        seen.add(key)
        out.append(make_witness(problem, x, kind, scope))
    return out


def diff_block(diff: Union, problem: Problem, kind: str,
               scope: Optional[Interval] = None) -> dict:
    singletons = [fmt_fraction(p) for p in [iv.lo for iv in diff
                                            if iv.lo is not None and iv.lo == iv.hi]]
    return {
        "set": union_dict(diff),
        "singleton_points": singletons,
        "component_count": len(diff),
        "witnesses": witnesses_for(diff, problem, kind, scope),
    }


def denominator_violations(answer: Union, problem: Problem) -> list[dict]:
    seen: set[Fraction] = set()
    out: list[dict] = []
    for f in problem.denominator:
        r = f.root
        if r in seen:
            continue
        seen.add(r)
        if union_contains_point(answer, r):
            out.append(make_witness(problem, r, "extra"))
    return out


# ---------------------------------------------------------------------------
# 覆盖检查（整题 / 各父支）
# ---------------------------------------------------------------------------

def build_coverage(scope: Optional[Interval], child_nodes: list[Node],
                   delivered: list[Union], problem: Problem,
                   truth: Union) -> dict:
    scope_u: Union = [scope] if scope is not None else []
    in_range_true = intersect_u(truth, scope_u)
    covered = merge_unions(delivered)
    uncovered = subtract_u(in_range_true, covered)

    child_scopes: list[Interval] = []
    for c in child_nodes:
        if c.cond is None or scope is None:
            continue
        cs = intersect_intervals(scope, c.cond)
        if cs is not None:
            child_scopes.append(cs)
    condition_union = merge_unions([[iv] for iv in child_scopes])
    condition_gaps = subtract_u(scope_u, condition_union)
    condition_gap_true = intersect_u(truth, condition_gaps)

    return {
        "scope": union_dict(scope_u),
        "in_range_true": union_dict(in_range_true),
        "covered_by_children": union_dict(covered),
        "uncovered_true": diff_block(uncovered, problem, "missing"),
        "condition_gaps": union_dict(condition_gaps),
        "condition_gap_true": union_dict(condition_gap_true),
        "condition_gap_witnesses": witnesses_for(condition_gap_true, problem, "missing"),
        "child_count": len(child_nodes),
    }


# ---------------------------------------------------------------------------
# 递归批阅树
# ---------------------------------------------------------------------------

def _status_for(missing: Union, extra: Union) -> str:
    has_m = bool(missing)
    has_e = bool(extra)
    if has_m and has_e:
        return "both"
    if has_m:
        return "missing"
    if has_e:
        return "extra"
    return "correct"


def grade_node(node: Node, parent_scope: Optional[Interval], problem: Problem,
                truth: Union, level: int) -> tuple[dict, Union]:
    warnings: list[str] = []
    if node.cond is None:
        warnings.append("该分支条件被解析为空集（如填写了 ∅），本支范围为空。")

    if parent_scope is None or node.cond is None:
        scope: Optional[Interval] = None
    else:
        scope = intersect_intervals(parent_scope, node.cond)
    scope_u: Union = [scope] if scope is not None else []

    base = {
        "id": node.bid,
        "loc": node.loc,
        "level": level,
        "kind": "leaf" if node.is_leaf else "parent",
        "condition_text": node.condition_text,
        "condition": interval_dict(node.cond),
        "path_scope": interval_dict(scope),
        "warnings": warnings,
    }

    if node.is_leaf:
        answer = node.answer or []
        expected = intersect_u(truth, scope_u)
        missing = subtract_u(expected, answer)
        extra = subtract_u(answer, expected)
        status = _status_for(missing, extra)
        base.update({
            "answer_text": node.answer_text or "",
            "answer": union_dict(answer),
            "expected": union_dict(expected),
            "missing": diff_block(missing, problem, "missing", scope),
            "extra": diff_block(extra, problem, "extra", scope),
            "denominator_violations": denominator_violations(answer, problem),
            "status": status,
        })
        return base, answer

    child_reports: list[dict] = []
    delivered: list[Union] = []
    for child in node.children:
        child_report, child_answer = grade_node(
            child, scope, problem, truth, level + 1,
        )
        child_reports.append(child_report)
        delivered.append(child_answer)

    subtree_answer = merge_unions(delivered)
    coverage = build_coverage(
        scope, node.children, delivered, problem, truth,
    )
    leaf_statuses = [c["status"] for c in _iter_leaves(child_reports)]
    if any(s != "correct" for s in leaf_statuses) or coverage["uncovered_true"]["set"]["intervals"]:
        status = "issue"
    else:
        status = "correct"
    base.update({
        "children": child_reports,
        "coverage": coverage,
        "status": status,
        "leaf_count": len(leaf_statuses),
        "correct_leaf_count": sum(1 for s in leaf_statuses if s == "correct"),
    })
    return base, subtree_answer


def _iter_leaves(reports: list[dict]):
    for r in reports:
        if r.get("kind") == "leaf":
            yield r
        else:
            yield from _iter_leaves(r.get("children", []))


def build_report(problem: Problem, nodes: list[Node], raw_payload: dict) -> dict:
    truth, critical, den_roots, domain = compute_truth(problem)

    tree_reports: list[dict] = []
    delivered: list[Union] = []
    for node in nodes:
        rep, subtree = grade_node(node, whole_line(), problem, truth, level=1)
        tree_reports.append(rep)
        delivered.append(subtree)

    root_coverage = build_coverage(whole_line(), nodes, delivered, problem, truth)

    leaves = list(_iter_leaves(tree_reports))
    parent_reports = [r for r in _iter_parents(tree_reports)]

    missing_leaves = [r for r in leaves if r["status"] in ("missing", "both")]
    extra_leaves = [r for r in leaves if r["status"] in ("extra", "both")]
    denom_violation_count = sum(len(r.get("denominator_violations", [])) for r in leaves)

    uncovered_region_count = len(root_coverage["uncovered_true"]["set"]["intervals"])
    for p in parent_reports:
        uncovered_region_count += len(p["coverage"]["uncovered_true"]["set"]["intervals"])

    all_ok = (
        all(r["status"] == "correct" for r in leaves)
        and not root_coverage["uncovered_true"]["set"]["intervals"]
        and all(not p["coverage"]["uncovered_true"]["set"]["intervals"] for p in parent_reports)
        and denom_violation_count == 0
    )

    return {
        "ok": True,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "problem_hash": problem_hash(problem),
        "statement_text": statement_text(problem),
        "op": problem.op,
        "op_symbol": OP_SYMBOL[problem.op],
        "problem_echo": {
            "op": problem.op,
            "op_symbol": OP_SYMBOL[problem.op],
            "numerator": [{"raw": f.raw, "a": f.a, "b": f.b,
                           "linear": linear_text(f.a, f.b),
                           "root": fmt_fraction(f.root)} for f in problem.numerator],
            "denominator": [{"raw": f.raw, "a": f.a, "b": f.b,
                             "linear": linear_text(f.a, f.b),
                             "root": fmt_fraction(f.root)} for f in problem.denominator],
        },
        "truth": union_dict(truth),
        "domain": union_dict(domain),
        "critical_points": critical,
        "denominator_roots": [fmt_fraction(r) for r in den_roots],
        "root_coverage": root_coverage,
        "tree": tree_reports,
        "summary": {
            "top_branch_count": len(nodes),
            "leaf_count": len(leaves),
            "parent_count": len(parent_reports) + 1,  # 含整题根
            "correct_leaf_count": sum(1 for r in leaves if r["status"] == "correct"),
            "missing_leaf_count": len(missing_leaves),
            "extra_leaf_count": len(extra_leaves),
            "denominator_violation_count": denom_violation_count,
            "uncovered_region_count": uncovered_region_count,
            "all_ok": all_ok,
        },
    }


def _iter_parents(reports: list[dict]):
    for r in reports:
        if r.get("kind") == "parent":
            yield r
            yield from _iter_parents(r.get("children", []))
