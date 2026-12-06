#!/usr/bin/env python3
"""交付前自测脚本：不依赖 Flask / pytest，直接跑引擎场景。

用法：
    python3 scripts/selfcheck.py
退出码 0 表示全部断言通过。
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.engine import ValidationError, grade_payload  # noqa: E402

FAILURES: list[str] = []
CHECKS = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global CHECKS
    CHECKS += 1
    mark = "PASS" if cond else "FAIL"
    print(f"[{mark}] {name}" + (f" -- {detail}" if detail and not cond else ""))
    if not cond:
        FAILURES.append(name + (f": {detail}" if detail else ""))


DEMO = {
    "problem": {"op": ">=",
                "numerator": ["x-1", "x-2", "", ""],
                "denominator": ["x+1", "x-3", "", ""]},
    "branches": [
        {"id": "b1", "condition": "x<=-1", "answer": "x<=-1"},
        {"id": "b2", "condition": "-1<=x<=3", "children": [
            {"id": "c1", "condition": "-1<x<1", "answer": "∅"},
            {"id": "c2", "condition": "1<=x<=2", "answer": "(1,2)"},
            {"id": "c3", "condition": "2<x<3", "answer": "空集"}]},
        {"id": "b3", "condition": "x>3", "answer": "x>=3"},
    ],
}

CORRECT = {
    "problem": {"op": ">=", "numerator": ["x-1", "x-2"], "denominator": ["x+1", "x-3"]},
    "branches": [
        {"condition": "x<=-1", "answer": "x<-1"},
        {"condition": "-1<x<3", "children": [
            {"condition": "-1<x<1", "answer": "∅"},
            {"condition": "1<=x<=2", "answer": "[1,2]"},
            {"condition": "2<x<3", "answer": "∅"}]},
        {"condition": "x>=3", "answer": "x>3"},
    ],
}


def main() -> int:
    print("=" * 72)
    print("场景 A：典型错误示例（端点漏报 + 分母零点误入 + 两层分支）")
    print("=" * 72)
    r = grade_payload(DEMO)
    print("题面:", r["statement_text"], "| 快照", r["problem_hash"])
    print("真值:", r["truth"]["text"])
    print("定义域:", r["domain"]["text"])
    json.dumps(r, ensure_ascii=False)  # 报告必须可 JSON 序列化
    check("报告可 JSON 序列化", True)
    check("真值区间正确", r["truth"]["text"] == "(-∞, -1) ∪ [1, 2] ∪ (3, +∞)",
          r["truth"]["text"])
    check("分母根识别", r["denominator_roots"] == ["-1", "3"], str(r["denominator_roots"]))

    b1, parent, b3 = r["tree"]
    check("支1 增解且分母零点 -1",
          b1["status"] == "extra" and [w["x"] for w in b1["denominator_violations"]] == ["-1"])
    c2 = parent["children"][1]
    check("二层中支漏端点 1、2",
          c2["status"] == "missing" and c2["missing"]["singleton_points"] == ["1", "2"],
          str(c2["missing"]["singleton_points"]))
    check("漏解反例含精确代入值 0",
          {w["x"] for w in c2["missing"]["witnesses"]} == {"1", "2"}
          and all(w["value_text"] == "0" for w in c2["missing"]["witnesses"]))
    check("父支覆盖报出端点",
          parent["coverage"]["uncovered_true"]["singleton_points"] == ["1", "2"])
    check("整题覆盖报出端点",
          r["root_coverage"]["uncovered_true"]["singleton_points"] == ["1", "2"])
    check("支3 增解且分母零点 3",
          b3["status"] == "extra" and [w["x"] for w in b3["denominator_violations"]] == ["3"])
    check("空集末支判定正确",
          parent["children"][0]["status"] == "correct"
          and parent["children"][2]["status"] == "correct")
    check("汇总 all_ok=False", r["summary"]["all_ok"] is False)

    print()
    print("=" * 72)
    print("场景 B：全对示例（含父支划分与严格/非严格端点）")
    print("=" * 72)
    rc = grade_payload(CORRECT)
    check("全对示例 all_ok", rc["summary"]["all_ok"] is True, json.dumps(rc["summary"], ensure_ascii=False))
    check("整题覆盖无未覆盖", rc["root_coverage"]["uncovered_true"]["set"]["intervals"] == [])
    check("条件划分无缺口", rc["root_coverage"]["condition_gaps"]["text"] == "∅",
          rc["root_coverage"]["condition_gaps"]["text"])

    print()
    print("=" * 72)
    print("场景 C：严格不等式 > 的端点规则 + 两层条件交集")
    print("=" * 72)
    strict = {
        "problem": {"op": ">", "numerator": ["x-1"], "denominator": ["x-2"]},
        "branches": [
            {"condition": "x>0", "mode": "parent", "children": [
                {"condition": "0<x<1", "answer": "∅"},
                {"condition": "1<=x<2", "answer": "∅"},
                {"condition": "x>2", "answer": "x>2"},
            ]},
        ],
    }
    rs = grade_payload(strict)
    # (x-1)/(x-2)>0 真值：(-∞,1) ∪ (2,+∞)；在父范围 x>0 内：(0,1) ∪ (2,+∞)
    check("严格不等式真值", rs["truth"]["text"] == "(-∞, 1) ∪ (2, +∞)", rs["truth"]["text"])
    p = rs["tree"][0]
    check("路径交集后 (0,1) 支为漏解",
          p["children"][0]["status"] == "missing"
          and p["children"][0]["expected"]["text"] == "(0, 1)",
          p["children"][0]["expected"]["text"])
    # 1 是分子零点但严格不等号不含；条件 1<=x<2 下标准真解为空
    check("严格号下分子端点 1 不算真解",
          p["children"][1]["expected"]["text"] == "∅",
          p["children"][1]["expected"]["text"])
    check("x>2 支正确（分母 2 已由条件排除）",
          p["children"][2]["status"] == "correct", p["children"][2]["status"])
    check("父支覆盖发现 (0,1) 未覆盖",
          [iv["text"] for iv in p["coverage"]["uncovered_true"]["set"]["intervals"]] == ["(0, 1)"],
          p["coverage"]["uncovered_true"]["set"]["text"])

    print()
    print("=" * 72)
    print("场景 D：录错定位与错误聚合")
    print("=" * 72)
    bad = {"problem": {"op": "=", "numerator": ["x^2"], "denominator": []},
           "branches": [{"condition": "x>1", "answer": "[1,2"}]}
    try:
        grade_payload(bad)
        check("错误载荷应抛 ValidationError", False)
    except ValidationError as exc:
        locs = {e["loc"] for e in exc.errors}
        check("聚合多处位置错误",
              {"problem.op", "problem.numerator[0]", "problem.denominator",
               "branches[0].answer"} <= locs, str(sorted(locs)))
        sample = next(e for e in exc.errors if e["loc"] == "problem.numerator[0]")
        check("错误带字符位置", sample["position"] is not None, str(sample))

    print()
    print(f"共 {CHECKS} 项检查，失败 {len(FAILURES)} 项。")
    if FAILURES:
        print("失败项：")
        for f in FAILURES:
            print(" -", f)
        return 1
    print("全部自测通过 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
