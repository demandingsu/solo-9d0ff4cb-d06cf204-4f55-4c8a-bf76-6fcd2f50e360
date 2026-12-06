"""精确有理数区间与集合代数。

设计要点
--------
* 所有端点都使用 ``fractions.Fraction``，避免浮点误差，端点是否包含
  （漏掉单个端点）可以被精确判定。
* 一个集合表示为规范化并集 ``list[Interval]``：按左端点排序、互不相交、
  已经合并。
* 并 / 交 / 差统一通过“端点原子化”实现：把所有端点切成
  ``(-∞, p0) / {p0} / (p0, p1) / {p1} / ... / (pn, +∞)`` 原子，
  逐原子判定隶属关系，再把连续的真原子归并成规范区间。
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Callable, Optional, Sequence, Union as TypedUnion

Number = Fraction
Union = list["Interval"]

# 端点哨兵（仅解析器内部使用）
NEG_INF = "neg_inf"
POS_INF = "pos_inf"


@dataclass(frozen=True)
class Interval:
    """单个区间。``lo/hi`` 为 None 表示对应方向无穷。"""

    lo: Optional[Fraction] = None
    lo_inc: bool = True
    hi: Optional[Fraction] = None
    hi_inc: bool = True


def make_interval(
    lo: Optional[Fraction],
    lo_inc: bool,
    hi: Optional[Fraction],
    hi_inc: bool,
) -> Optional[Interval]:
    """构造区间并规范化退化情形；空区间返回 None。"""
    if lo is not None and hi is not None:
        if lo > hi:
            return None
        if lo == hi:
            # 同点必须两端都包含才是单点
            if lo_inc and hi_inc:
                return Interval(lo, True, hi, True)
            return None
    return Interval(lo, lo_inc, hi, hi_inc)


def whole_line() -> Interval:
    return Interval(None, True, None, True)


def fmt_fraction(x: Optional[Fraction]) -> Optional[str]:
    if x is None:
        return None
    return str(x)


def fmt_decimal(x: Optional[Fraction]) -> Optional[str]:
    if x is None:
        return None
    d = float(x)
    if d == 0:
        return "0"
    if abs(d) >= 1e10 or abs(d) < 1e-7:
        return f"{d:.3g}"
    s = f"{d:.6f}".rstrip("0").rstrip(".")
    return s


def interval_text(iv: Interval) -> str:
    if iv.lo is not None and iv.hi is not None and iv.lo == iv.hi:
        return f"{{{fmt_fraction(iv.lo)}}}"
    left = "-∞" if iv.lo is None else fmt_fraction(iv.lo)
    right = "+∞" if iv.hi is None else fmt_fraction(iv.hi)
    # 无穷端按数学惯例永远写成开括号
    lb = "(" if iv.lo is None else ("[" if iv.lo_inc else "(")
    rb = ")" if iv.hi is None else ("]" if iv.hi_inc else ")")
    return f"{lb}{left}, {right}{rb}"


def union_text(u: Union) -> str:
    if not u:
        return "∅"
    return " ∪ ".join(interval_text(iv) for iv in u)


def interval_dict(iv: Optional[Interval]) -> Optional[dict]:
    if iv is None:
        return None
    return {
        "lo": fmt_fraction(iv.lo),
        "lo_decimal": fmt_decimal(iv.lo),
        "lo_inclusive": iv.lo_inc,
        "hi": fmt_fraction(iv.hi),
        "hi_decimal": fmt_decimal(iv.hi),
        "hi_inclusive": iv.hi_inc,
        "text": interval_text(iv),
    }


def union_dict(u: Union) -> dict:
    return {
        "intervals": [interval_dict(iv) for iv in u],
        "text": union_text(u),
        "empty": len(u) == 0,
    }


def contains_interval(iv: Interval, x: Fraction) -> bool:
    if iv.lo is not None:
        if x < iv.lo or (x == iv.lo and not iv.lo_inc):
            return False
    if iv.hi is not None:
        if x > iv.hi or (x == iv.hi and not iv.hi_inc):
            return False
    return True


def union_contains_point(u: Union, x: Fraction) -> bool:
    return any(contains_interval(iv, x) for iv in u)


def intersect_intervals(a: Interval, b: Interval) -> Optional[Interval]:
    """两个单区间求交（分支条件沿层取交集时使用）。"""
    if a.lo is None:
        lo, lo_inc = b.lo, b.lo_inc
    elif b.lo is None:
        lo, lo_inc = a.lo, a.lo_inc
    elif a.lo > b.lo:
        lo, lo_inc = a.lo, a.lo_inc
    elif b.lo > a.lo:
        lo, lo_inc = b.lo, b.lo_inc
    else:
        lo = a.lo
        lo_inc = a.lo_inc and b.lo_inc

    if a.hi is None:
        hi, hi_inc = b.hi, b.hi_inc
    elif b.hi is None:
        hi, hi_inc = a.hi, a.hi_inc
    elif a.hi < b.hi:
        hi, hi_inc = a.hi, a.hi_inc
    elif b.hi < a.hi:
        hi, hi_inc = b.hi, b.hi_inc
    else:
        hi = a.hi
        hi_inc = a.hi_inc and b.hi_inc

    return make_interval(lo, lo_inc, hi, hi_inc)


# ---------------------------------------------------------------------------
# 原子化集合运算
# ---------------------------------------------------------------------------

Atom = TypedUnion[tuple[str, Optional[Fraction], Optional[Fraction]], tuple[str, Fraction]]


def _atoms_from_points(points: Sequence[Fraction]) -> list[Atom]:
    pts = sorted(set(points))
    atoms: list[Atom] = []
    if not pts:
        atoms.append(("gap", None, None))
        return atoms
    atoms.append(("gap", None, pts[0]))  # (-∞, p0)
    for i, p in enumerate(pts):
        atoms.append(("point", p))
        if i < len(pts) - 1:
            atoms.append(("gap", p, pts[i + 1]))  # (pi, p{i+1})
        else:
            atoms.append(("gap", p, None))  # (pn, +∞)
    return atoms


def _gap_sample(lo: Optional[Fraction], hi: Optional[Fraction]) -> Fraction:
    if lo is None and hi is not None:
        return hi - Fraction(1)
    if lo is not None and hi is None:
        return lo + Fraction(1)
    if lo is None and hi is None:
        return Fraction(0)
    return (lo + hi) / 2  # type: ignore[operator]


def _atom_in_union(u: Union, atom: Atom) -> bool:
    if atom[0] == "point":
        return union_contains_point(u, atom[1])  # type: ignore[index]
    _, lo, hi = atom
    x = _gap_sample(lo, hi)
    return union_contains_point(u, x)


def union_from_atoms(
    points: Sequence[Fraction],
    member: Callable[[Atom], bool],
) -> Union:
    """按端点原子的隶属标志，归并出规范区间并集。"""
    atoms = _atoms_from_points(points)
    flags = [bool(member(a)) for a in atoms]
    result: Union = []
    n = len(atoms)
    j = 0
    while j < n:
        if not flags[j]:
            j += 1
            continue
        k = j
        while k + 1 < n and flags[k + 1]:
            k += 1
        first, last = atoms[j], atoms[k]

        if first[0] == "point":
            lo, lo_inc = first[1], True  # type: ignore[index]
        else:
            _, glo, _ = first
            if glo is None:
                lo, lo_inc = None, True
            else:
                lo, lo_inc = glo, False  # 左侧点原子为假，端点不含

        if last[0] == "point":
            hi, hi_inc = last[1], True  # type: ignore[index]
        else:
            _, _, ghi = last
            if ghi is None:
                hi, hi_inc = None, True
            else:
                hi, hi_inc = ghi, False  # 右侧点原子为假，端点不含

        iv = make_interval(lo, lo_inc, hi, hi_inc)
        if iv is not None:
            result.append(iv)
        j = k + 1
    # 每个真原子连续段已映射为一个极大区间；段间至少隔着一个假原子，
    # 因此 result 已是排序、互不相交的规范并集，无需再合并。
    return result


def _all_endpoints(*unions: Union) -> list[Fraction]:
    pts: list[Fraction] = []
    for u in unions:
        for iv in u:
            if iv.lo is not None:
                pts.append(iv.lo)
            if iv.hi is not None:
                pts.append(iv.hi)
    return pts


def binary_union(a: Union, b: Union, mode: str) -> Union:
    """mode: 'and' 交 / 'or' 并 / 'sub' a-b。"""
    pts = _all_endpoints(a, b)

    def member(atom: Atom) -> bool:
        ma = _atom_in_union(a, atom)
        mb = _atom_in_union(b, atom)
        if mode == "and":
            return ma and mb
        if mode == "or":
            return ma or mb
        if mode == "sub":
            return ma and not mb
        raise ValueError(f"unknown set op {mode!r}")

    return union_from_atoms(pts, member)


def intersect_u(a: Union, b: Union) -> Union:
    return binary_union(a, b, "and")


def union_u(a: Union, b: Union) -> Union:
    return binary_union(a, b, "or")


def subtract_u(a: Union, b: Union) -> Union:
    return binary_union(a, b, "sub")


def merge_unions(unions: Sequence[Union]) -> Union:
    unions = [u for u in unions if u]
    if not unions:
        return []
    pts = _all_endpoints(*unions)

    def member(atom: Atom) -> bool:
        return any(_atom_in_union(u, atom) for u in unions)

    return union_from_atoms(pts, member)


def merge_intervals(ivs: Sequence[Interval]) -> Union:
    return merge_unions([list(ivs)])


def singleton_points(u: Union) -> list[Fraction]:
    return [iv.lo for iv in u if iv.lo is not None and iv.lo == iv.hi]  # type: ignore[return-value]


def representative_point(iv: Interval) -> Fraction:
    """为某个差集连通分量选一个可代入验算的代表点。"""
    if iv.lo is not None and iv.hi is not None and iv.lo == iv.hi:
        return iv.lo
    if iv.lo is not None and iv.hi is not None:
        return (iv.lo + iv.hi) / 2
    if iv.lo is None and iv.hi is not None:
        return iv.hi - Fraction(1)
    if iv.lo is not None and iv.hi is None:
        return iv.lo + Fraction(1)
    return Fraction(0)
