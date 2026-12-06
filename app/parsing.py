"""老师录入文本的解析器。

支持的写法（错误都会抛出 :class:`EntryError`，携带字段 loc 与字符位置）：

* 一次因式：``x``、``-x``、``2x``、``x-1``、``2x+3``、``-x+1``；
* 区间条件 / 不等式链：``x>1``、``x≥2``、``1≤x<3``、``-2<x≤0``、
  ``2x-1>0``、``x=2``、``(1,3]``；
* 末支解集：``∅`` / ``空集``、单点 ``{2}`` / ``x=2`` / ``2``、
  区间 ``[1,2]``、``(1,2)``、``[1,2)``、``(-∞,2]``、``(3,+∞)``、
  并集 ``[1,2) ∪ {3} ∪ (4,+∞)``，顶层也可用逗号 / 中文逗号 / ``或`` 分隔。

解析全部基于 :class:`fractions.Fraction`，支持整数、分数 ``1/2`` 与小数。
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Optional

from .mathset import (
    Interval,
    NEG_INF,
    POS_INF,
    Union,
    make_interval,
    merge_unions,
    union_from_atoms,
)


class EntryError(Exception):
    """录入错误。

    ``loc`` 是 JSON 字段路径（如 ``branches[0].children[1].answer``），
    ``position`` 是相对该文本的字符下标（从 0 开始）。
    """

    def __init__(self, loc: str, message: str, position: Optional[int] = None,
                 text: Optional[str] = None):
        super().__init__(message)
        self.loc = loc
        self.message = message
        self.position = position
        self.text = text

    def to_dict(self) -> dict:
        return {"loc": self.loc, "message": self.message,
                "position": self.position, "text": self.text}


EMPTY_TOKENS = {"∅", "Φ", "φ", "ϕ", "空集", "空", "无", "\\emptyset", "{}"}
WHOLE_TOKENS = {"ℝ", "R", "r", "实数", "实数集", "全体实数", "整个实数轴"}

_UNSIGNED_NUM = re.compile(r"\d+/\d+|\d+\.\d+|\.\d+|\d+")
_NUMBER_TOKEN = re.compile(r"[+-]?(?:\d+/\d+|\d+\.\d+|\.\d+|\d+)")

_COMPARE_OPS = ("<=", ">=", "!=", "≤", "≥", "≠", "<", ">", "=")
_OP_NORMALIZE = {"≤": "<=", "≥": ">=", "≠": "!="}
_FLIP = {">": "<", ">=": "<=", "<": ">", "<=": ">=", "=": "=", "!=": "!="}


def _skip_ws(s: str, i: int) -> int:
    while i < len(s) and s[i].isspace():
        i += 1
    return i


def parse_number_token(tok: str, loc: str, pos: Optional[int] = None) -> Fraction:
    t = tok.strip().replace(" ", "").replace("＋", "+").replace("－", "-")
    if not _NUMBER_TOKEN.fullmatch(t):
        raise EntryError(loc, f"数字无法解析：{tok!r}（支持整数、1/2、0.5）", pos, tok)
    try:
        return Fraction(t)
    except (ValueError, ZeroDivisionError) as exc:
        raise EntryError(loc, f"数字非法：{tok!r}（分数分母不能为 0）", pos, tok) from exc


def parse_bound_token(tok: str, loc: str, pos: Optional[int] = None):
    """解析区间端点，返回 Fraction 或 NEG_INF / POS_INF 哨兵。"""
    s = tok.strip().replace(" ", "")
    if s in ("∞", "+∞", "＋∞", "inf", "INF", "infinity", "+inf", "+infinity"):
        return POS_INF
    if s in ("-∞", "－∞", "-inf", "-INF", "-infinity"):
        return NEG_INF
    return parse_number_token(s, loc, pos)


def parse_linear(s: str, loc: str, what: str = "表达式", base: int = 0):
    """解析 ``ax+b`` 形式的一次式，返回 ``(Fraction(a), Fraction(b))``。

    ``base`` 是该片段在整段文本中的起始下标，用于错误定位。
    """
    n = len(s)
    i = _skip_ws(s, 0)
    sign = 1
    if i < n and s[i] in "+-":
        sign = -1 if s[i] == "-" else 1
        i += 1
        i = _skip_ws(s, i)

    coef_raw = None
    m = _UNSIGNED_NUM.match(s, i)
    if m:
        coef_raw = m.group(0)
        i = _skip_ws(s, m.end())

    if i >= n or s[i] not in "xX":
        if coef_raw is not None and i == n:
            # 纯常数
            return Fraction(0), sign * Fraction(coef_raw)
        raise EntryError(
            loc,
            f"{what}格式不正确：应为 ax+b（例如 x-1、2x+3、-x），在第 {base + i + 1} 个字符附近",
            base + i,
            s,
        )

    i += 1  # 跳过 x
    i = _skip_ws(s, i)
    const = Fraction(0)
    if i < n and s[i] in "+-":
        csign = -1 if s[i] == "-" else 1
        i += 1
        i = _skip_ws(s, i)
        m = _UNSIGNED_NUM.match(s, i)
        if not m:
            raise EntryError(loc, f"常数项缺少数字，在第 {base + i + 1} 个字符附近",
                              base + i, s)
        const = csign * Fraction(m.group(0))
        i = _skip_ws(s, m.end())

    if i != n:
        raise EntryError(
            loc,
            f"{what}末尾有无法解析的内容（第 {base + i + 1} 个字符附近：{s[i:]!r}）",
            base + i,
            s,
        )

    coef = sign * (Fraction(coef_raw) if coef_raw is not None else Fraction(1))
    return coef, const


def parse_factor(raw: str, loc: str) -> tuple[int, int]:
    """解析题面因式，要求整数系数且 x 系数非零；返回 ``(a, b)``。"""
    coef, const = parse_linear(raw, loc, what="因式")
    if coef == 0:
        raise EntryError(loc, "因式必须是一次因式：x 的系数不能为 0（例如 x-1、2x+3）", 0, raw)
    if coef.denominator != 1 or const.denominator != 1:
        raise EntryError(loc, "题面因式的系数必须是整数（例如 2x-3，不要填 0.5x+1）", 0, raw)
    return int(coef), int(const)


# ---------------------------------------------------------------------------
# 比较链
# ---------------------------------------------------------------------------

def split_chain(text: str):
    """按比较符把文本切成 ``(片段, 操作符, 操作符位置)`` 交替序列。"""
    parts: list[tuple[str, int]] = []
    ops: list[tuple[str, int]] = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        two = text[i:i + 2]
        if two in ("<=", ">=", "!="):
            parts.append((text[start:i], start))
            ops.append((two, i))
            i += 2
            start = i
            continue
        ch = text[i]
        if ch in "≤≥≠<>=":
            op = _OP_NORMALIZE.get(ch, ch)
            parts.append((text[start:i], start))
            ops.append((op, i))
            i += 1
            start = i
            continue
        i += 1
    parts.append((text[start:], start))
    return parts, ops


def _bound_interval(op: str, p: Fraction) -> Optional[Interval]:
    if op == ">":
        return make_interval(p, False, None, True)
    if op == ">=":
        return make_interval(p, True, None, True)
    if op == "<":
        return make_interval(None, True, p, False)
    if op == "<=":
        return make_interval(None, True, p, True)
    if op == "=":
        return make_interval(p, True, p, True)
    if op == "!=":
        # 不是区间，但集合运算支持；返回 None 由调用方展开
        return None
    raise EntryError("?", f"不支持的比较符 {op!r}")


def _constraint_union(op: str, left: tuple[Fraction, Fraction],
                      right: tuple[Fraction, Fraction], loc: str,
                      op_pos: int) -> Union:
    """把 ``L op R``（L/R 均为 ax+b）转成 x 的集合约束。"""
    ac = left[0] - right[0]
    bc = left[1] - right[1]  # ac*x + bc op 0
    if ac == 0:
        ok = _constant_holds(bc, op)
        if op == "!=":
            return [make_interval(None, True, None, True)] if not ok else []
        return [make_interval(None, True, None, True)] if ok else []
    if op == "!=":
        p = -bc / ac
        # ac*x + bc != 0  <=>  x != p
        return [
            make_interval(None, True, p, False),
            make_interval(p, False, None, True),
        ] if ac > 0 else [
            make_interval(None, True, p, False),
            make_interval(p, False, None, True),
        ]
    solved_op = _FLIP[op] if ac < 0 else op
    p = -bc / ac
    iv = _bound_interval(solved_op, p)
    return [iv] if iv is not None else []


def _constant_holds(value: Fraction, op: str) -> bool:
    if op == ">":
        return value > 0
    if op == ">=":
        return value >= 0
    if op == "<":
        return value < 0
    if op == "<=":
        return value <= 0
    if op == "=":
        return value == 0
    if op == "!=":
        return value != 0
    return False


def parse_chain_union(text: str, loc: str, base: int = 0) -> Union:
    """解析一条比较链为规范化集合（链中各比较为“且”）。"""
    parts, ops = split_chain(text)
    if not ops:
        raise EntryError(
            loc,
            "缺少比较符：可写成 x>1、1≤x<3、x=2、2x-1>0 等",
            base, text,
        )
    if len(parts) != len(ops) + 1:
        raise EntryError(loc, "比较链结构不完整", base, text)

    constraints: list[Union] = []
    for idx, (op, op_pos) in enumerate(ops):
        seg, seg_base = parts[idx]
        seg = seg.strip()
        if not seg:
            raise EntryError(loc, f"比较符 {op} 一侧缺少表达式", base + op_pos, text)
        try:
            left = parse_linear(seg, loc, what="不等式左侧", base=base + seg_base)
        except EntryError:
            raise
        seg2, seg_base2 = parts[idx + 1]
        seg2 = seg2.strip()
        if not seg2:
            raise EntryError(loc, f"比较符 {op} 一侧缺少表达式", base + op_pos, text)
        try:
            right = parse_linear(seg2, loc, what="不等式右侧", base=base + seg_base2)
        except EntryError:
            raise
        constraints.append(_constraint_union(op, left, right, loc, base + op_pos))

    result: Union = [make_interval(None, True, None, True)]  # type: ignore[list-item]
    for c in constraints:
        from .mathset import intersect_u
        result = intersect_u(result, c)
    return result


# ---------------------------------------------------------------------------
# 区间括号
# ---------------------------------------------------------------------------

def parse_bracket(text: str, loc: str, base: int = 0) -> Interval:
    t = text.strip()
    if len(t) < 4 or t[0] not in "[(" or t[-1] not in "])":
        raise EntryError(loc, "区间应写成 (a,b)、[a,b]、(a,b]、[a,b) 形式",
                         base, text)
    inner = t[1:-1]
    comma_positions = [p for p in (inner.find(","), inner.find("，")) if p >= 0]
    if not comma_positions:
        raise EntryError(loc, "区间两个端点之间需要逗号，例如 [1,3] 或 (-∞,2)",
                          base + 1, text)
    ci = min(comma_positions)
    left_tok = inner[:ci].strip()
    right_tok = inner[ci + 1:].strip().replace("，", ",")
    if not left_tok or not right_tok:
        raise EntryError(loc, "区间端点不能为空", base + 1 + ci, text)
    try:
        lv = parse_bound_token(left_tok, loc, base + 1)
        rv = parse_bound_token(right_tok, loc, base + 1 + ci + 1)
    except EntryError:
        raise
    lo = None if lv == NEG_INF else lv
    hi = None if rv == POS_INF else rv
    if lv == POS_INF or rv == NEG_INF:
        raise EntryError(loc, "无穷端点方向写反：左侧只能是 -∞，右侧只能是 +∞",
                          base + 1, text)
    iv = make_interval(lo, t[0] == "[", hi, t[-1] == "]")
    if iv is None:
        raise EntryError(loc, "区间端点或开闭组合非法（左端点不能大于右端点）",
                          base + 1, text)
    return iv


# ---------------------------------------------------------------------------
# 条件（单个区间）与答案（区间并集 / 单点 / 空集）
# ---------------------------------------------------------------------------

def parse_condition(raw: str, loc: str) -> Optional[Interval]:
    """解析分支条件为单个区间；``∅`` 返回 None 表示空范围。"""
    t = raw.strip()
    if not t:
        raise EntryError(loc, "请填写分支的区间条件，例如 x<-1 或 1≤x<2", 0, raw)
    if t in EMPTY_TOKENS:
        return None
    if "!=" in t or "≠" in t:
        raise EntryError(
            loc,
            "分支条件要求是单个区间，不能使用 ≠；请改写成区间（如 (-∞,2) 或 (2,+∞)）",
            t.find("!=") if "!=" in t else t.find("≠"), t,
        )
    if "∪" in t or "或" in t or "，" in t and t[0] not in "[(":
        raise EntryError(
            loc,
            "一个分支只能填写单个区间条件；多个不相连区间请拆成多个同层分支分别录入",
            next((p for p in (t.find("∪"), t.find("或"), t.find("，")) if p >= 0), 0),
            t,
        )
    if t[0] in "[(" and t[-1] in "])" and ("," in t or "，" in t):
        return parse_bracket(t, loc)
    u = parse_chain_union(t, loc)
    if not u:
        return None
    if len(u) > 1:
        raise EntryError(loc, "该条件解析出多个不相连区间；一个分支只能用一个区间条件", 0, t)
    return u[0]


def _split_top_level(text: str):
    """在括号/花括号深度为 0 处按并集分隔符切分。"""
    parts: list[tuple[str, int]] = []
    depth = 0
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth = max(0, depth - 1)
        if depth == 0:
            if text.startswith("∪", i) or text.startswith("|", i):
                parts.append((text[start:i], start))
                i += 1
                start = i
                continue
            if ch in ",，;；":
                parts.append((text[start:i], start))
                i += 1
                start = i
                continue
            if text.startswith("或者", i):
                parts.append((text[start:i], start))
                i += 2
                start = i
                continue
            if text.startswith("或", i):
                parts.append((text[start:i], start))
                i += 1
                start = i
                continue
        i += 1
    parts.append((text[start:], start))
    return parts


def _parse_brace_set(part: str, loc: str, base: int) -> Union:
    inner = part[1:-1].strip()
    if not inner:
        return []
    points = []
    # 花括号内只按逗号切分
    for item in inner.split(","):
        item = item.strip()
        if not item:
            raise EntryError(loc, "花括号点集里存在空项", base, part)
        try:
            points.append(parse_number_token(item, loc, base + part.find(item)))
        except EntryError:
            raise
    return [make_interval(p, True, p, True) for p in points]  # type: ignore[list-item]


def parse_answer_element(part: str, loc: str, base: int = 0) -> Union:
    p = part.strip()
    if not p:
        raise EntryError(loc, "解集里有空项（多余的并集符号或逗号）", base)
    if p in EMPTY_TOKENS:
        return []
    if p in WHOLE_TOKENS:
        return [make_interval(None, True, None, True)]  # type: ignore[list-item]
    if p.startswith("{"):
        if not p.endswith("}"):
            raise EntryError(loc, "点集花括号没有闭合，例如 {1,2}", base, p)
        return _parse_brace_set(p, loc, base)
    if p[0] in "[(" and p[-1] in "])":
        return [parse_bracket(p, loc, base)]
    # 纯数字 => 单点
    try:
        x = parse_number_token(p, loc, base)
        return [make_interval(x, True, x, True)]  # type: ignore[list-item]
    except EntryError:
        pass
    return parse_chain_union(p, loc, base=base)


def parse_answer(raw: str, loc: str) -> Union:
    """解析末支解集，返回规范并集；空集返回 ``[]``。"""
    t = raw.strip()
    if not t:
        raise EntryError(loc, "末支解集不能为空；若无解请填写 ∅ 或 空集", 0, raw)
    if t in EMPTY_TOKENS:
        return []
    pieces = _split_top_level(t)
    collected: list[Union] = []
    for part, off in pieces:
        stripped = part.strip()
        if not stripped:
            raise EntryError(loc, "并集分隔符两侧不能为空（检查是否多写了 ∪ 或逗号）",
                             off, t)
        lead = len(part) - len(part.lstrip())
        collected.append(parse_answer_element(stripped, loc, off + lead))
    return merge_unions(collected)
