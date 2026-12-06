"""批阅引擎与 Flask API 的自测（unittest，无需第三方依赖即可跑引擎部分）。

运行：
    cd /workspace
    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import os
import sys
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.mathset import (  # noqa: E402
    Interval,
    intersect_u,
    make_interval,
    subtract_u,
    union_text,
)
from app.parsing import EntryError, parse_answer, parse_condition, parse_factor  # noqa: E402
from app.engine import ValidationError, grade_payload  # noqa: E402


def iv(lo=None, lo_inc=True, hi=None, hi_inc=True):
    return make_interval(lo, lo_inc, hi, hi_inc)  # type: ignore[return-value]


DEMO_PAYLOAD = {
    "problem": {
        "op": ">=",
        "numerator": ["x-1", "x-2", "", ""],
        "denominator": ["x+1", "x-3", "", ""],
    },
    "branches": [
        {"id": "b1", "condition": "x<=-1", "answer": "x<=-1"},
        {
            "id": "b2", "condition": "-1<=x<=3",
            "children": [
                {"id": "c1", "condition": "-1<x<1", "answer": "∅"},
                {"id": "c2", "condition": "1<=x<=2", "answer": "(1,2)"},
                {"id": "c3", "condition": "2<x<3", "answer": "空集"},
            ],
        },
        {"id": "b3", "condition": "x>3", "answer": "x>=3"},
    ],
}

CORRECT_PAYLOAD = {
    "problem": {
        "op": ">=",
        "numerator": ["x-1", "x-2"],
        "denominator": ["x+1", "x-3"],
    },
    "branches": [
        {"condition": "x<=-1", "answer": "x<-1"},
        {
            "condition": "-1<x<3",
            "children": [
                {"condition": "-1<x<1", "answer": "∅"},
                {"condition": "1<=x<=2", "answer": "[1,2]"},
                {"condition": "2<x<3", "answer": "∅"},
            ],
        },
        {"condition": "x>=3", "answer": "x>3"},
    ],
}


class SetAlgebraTests(unittest.TestCase):
    def test_open_interval_subtracted_from_closed_leaves_endpoints(self):
        closed = [iv(Fraction(1), True, Fraction(2), True)]
        opened = [iv(Fraction(1), False, Fraction(2), False)]
        diff = subtract_u(closed, opened)
        self.assertEqual(union_text(diff), "{1} ∪ {2}")

    def test_closed_minus_itself_empty(self):
        a = [iv(Fraction(0), True, Fraction(1), True)]
        self.assertEqual(subtract_u(a, a), [])

    def test_intersection_chain(self):
        a = [iv(Fraction(-1), True, Fraction(3), True)]
        b = [iv(Fraction(0), False, Fraction(2), False)]
        inter = intersect_u(a, b)
        self.assertEqual(union_text(inter), "(0, 2)")

    def test_point_inside_open_vs_boundary(self):
        # [0,1] ∩ (0,1] = (0,1]
        a = [iv(Fraction(0), True, Fraction(1), True)]
        b = [iv(Fraction(0), False, Fraction(1), True)]
        self.assertEqual(union_text(intersect_u(a, b)), "(0, 1]")


class ParsingTests(unittest.TestCase):
    def test_factor_forms(self):
        self.assertEqual(parse_factor("x-1", "loc"), (1, -1))
        self.assertEqual(parse_factor("2x+3", "loc"), (2, 3))
        self.assertEqual(parse_factor("-x", "loc"), (-1, 0))
        self.assertEqual(parse_factor("-2x-3", "loc"), (-2, -3))
        self.assertEqual(parse_factor("X+2", "loc"), (1, 2))

    def test_factor_must_be_linear_integer(self):
        with self.assertRaises(EntryError) as cm:
            parse_factor("3", "problem.numerator[0]")
        self.assertEqual(cm.exception.loc, "problem.numerator[0]")
        with self.assertRaises(EntryError):
            parse_factor("0.5x+1", "loc")
        with self.assertRaises(EntryError) as cm:
            parse_factor("x^2-1", "loc")
        self.assertIsNotNone(cm.exception.position)

    def test_condition_forms(self):
        c = parse_condition("1≤x<3", "c")
        self.assertEqual((c.lo, c.lo_inc, c.hi, c.hi_inc),
                         (Fraction(1), True, Fraction(3), False))
        c2 = parse_condition("-2<x<=0", "c")
        self.assertEqual((c2.lo, c2.lo_inc, c2.hi, c2.hi_inc),
                         (Fraction(-2), False, Fraction(0), True))
        c3 = parse_condition("2x-1>0", "c")
        self.assertEqual((c3.lo, c3.lo_inc), (Fraction(1, 2), False))
        c4 = parse_condition("[1,3]", "c")
        self.assertTrue(c4.lo_inc and c4.hi_inc)
        c5 = parse_condition("x=2", "c")
        self.assertEqual(c5.lo, Fraction(2))
        self.assertEqual(c5.hi, Fraction(2))
        self.assertIsNone(parse_condition("∅", "c"))

    def test_condition_rejects_not_equal(self):
        with self.assertRaises(EntryError):
            parse_condition("x≠2", "c")

    def test_condition_chinese_comma_bracket(self):
        c = parse_condition("[1，3]", "c")
        self.assertEqual((c.lo, c.hi), (Fraction(1), Fraction(3)))

    def test_condition_rejects_union(self):
        with self.assertRaises(EntryError) as cm:
            parse_condition("x<-1或x>3", "branches[0].condition")
        self.assertEqual(cm.exception.loc, "branches[0].condition")
        self.assertIsNotNone(cm.exception.position)

    def test_answer_forms(self):
        self.assertEqual(parse_answer("∅", "a"), [])
        self.assertEqual(union_text(parse_answer("空集", "a")), "∅")
        self.assertEqual(union_text(parse_answer("{1,2}", "a")), "{1} ∪ {2}")
        self.assertEqual(union_text(parse_answer("2", "a")), "{2}")
        self.assertEqual(union_text(parse_answer("x=3", "a")), "{3}")
        self.assertEqual(
            union_text(parse_answer("[1,2) ∪ {3} ∪ (4,+∞)", "a")),
            "[1, 2) ∪ {3} ∪ (4, +∞)",
        )
        self.assertEqual(
            union_text(parse_answer("(-∞,-1]或(2,3)", "a")),
            "(-∞, -1] ∪ (2, 3)",
        )
        self.assertEqual(
            union_text(parse_answer("0.5,1/2", "a")),
            "{1/2}",  # 0.5 与 1/2 是同一点，合并
        )

    def test_answer_error_has_position(self):
        with self.assertRaises(EntryError) as cm:
            parse_answer("[1,2", "branches[0].answer")
        self.assertEqual(cm.exception.loc, "branches[0].answer")
        with self.assertRaises(EntryError):
            parse_answer("x >> 1", "c")
        with self.assertRaises(EntryError) as cm2:
            parse_answer("∪ [1,2]", "c")
        self.assertIsNotNone(cm2.exception.position)


class EngineDemoTests(unittest.TestCase):
    def setUp(self):
        self.report = grade_payload(DEMO_PAYLOAD)

    def test_truth_and_statement(self):
        self.assertEqual(self.report["statement_text"],
                         "((x-1)(x-2)) / ((x+1)(x-3)) ≥ 0")
        self.assertEqual(self.report["truth"]["text"],
                         "(-∞, -1) ∪ [1, 2] ∪ (3, +∞)")
        self.assertEqual(self.report["denominator_roots"], ["-1", "3"])
        self.assertFalse(self.report["summary"]["all_ok"])
        self.assertEqual(self.report["problem_hash"], self.report["problem_hash"][:12])

    def test_top_leaf_denominator_violation(self):
        b1 = self.report["tree"][0]
        self.assertEqual(b1["status"], "extra")
        self.assertEqual([w["x"] for w in b1["denominator_violations"]], ["-1"])
        self.assertEqual(b1["extra"]["singleton_points"], ["-1"])
        self.assertEqual(b1["expected"]["text"], "(-∞, -1)")

    def test_two_level_endpoint_missing_reported_at_leaf_and_parent(self):
        parent = self.report["tree"][1]
        self.assertEqual(parent["kind"], "parent")
        child_mid = parent["children"][1]
        self.assertEqual(child_mid["condition_text"], "1<=x<=2")
        self.assertEqual(child_mid["status"], "missing")
        self.assertEqual(child_mid["missing"]["singleton_points"], ["1", "2"])
        self.assertEqual(child_mid["missing"]["set"]["text"], "{1} ∪ {2}")
        # 反例带精确值与验算说明
        xs = [w["x"] for w in child_mid["missing"]["witnesses"]]
        self.assertEqual(set(xs), {"1", "2"})
        self.assertTrue(all(w["value_text"] == "0" for w in child_mid["missing"]["witnesses"]))
        # 父支覆盖同样报出端点
        self.assertEqual(parent["coverage"]["uncovered_true"]["singleton_points"], ["1", "2"])
        # 整题覆盖同样报出
        self.assertEqual(self.report["root_coverage"]["uncovered_true"]["singleton_points"], ["1", "2"])

    def test_empty_answer_children_correct(self):
        parent = self.report["tree"][1]
        self.assertEqual(parent["children"][0]["status"], "correct")
        self.assertEqual(parent["children"][2]["status"], "correct")

    def test_other_denominator_endpoint(self):
        b3 = self.report["tree"][2]
        self.assertEqual(b3["status"], "extra")
        self.assertEqual([w["x"] for w in b3["denominator_violations"]], ["3"])

    def test_witness_details_are_exact(self):
        child = self.report["tree"][1]["children"][1]
        w1 = child["missing"]["witnesses"][0]
        self.assertEqual(w1["reason"], "true_solution_missing")
        self.assertIn("满足 ≥ 0", w1["detail"])


class CorrectExampleTests(unittest.TestCase):
    def test_all_branches_correct_and_coverage_clean(self):
        r = grade_payload(CORRECT_PAYLOAD)
        self.assertTrue(r["summary"]["all_ok"], msg=r["summary"])
        for node in r["tree"]:
            if node["kind"] == "leaf":
                self.assertEqual(node["status"], "correct", msg=node)
            else:
                for c in node["children"]:
                    self.assertEqual(c["status"], "correct", msg=c)
                self.assertEqual(node["coverage"]["uncovered_true"]["set"]["intervals"], [])
        self.assertEqual(r["root_coverage"]["uncovered_true"]["set"]["intervals"], [])
        self.assertEqual(r["root_coverage"]["condition_gaps"]["text"], "∅")


class ValidationTests(unittest.TestCase):
    def test_collects_all_location_errors(self):
        bad = {
            "problem": {"op": "??",
                         "numerator": ["x-1", "x^2"],
                         "denominator": [""]},
            "branches": [
                {"condition": "", "answer": ""},
                {"condition": "x>1", "answer": "[1,2"},
            ],
        }
        with self.assertRaises(ValidationError) as cm:
            grade_payload(bad)
        locs = {e["loc"] for e in cm.exception.errors}
        self.assertIn("problem.op", locs)
        self.assertIn("problem.numerator[1]", locs)
        self.assertIn("problem.denominator", locs)
        self.assertIn("branches[0].condition", locs)
        self.assertIn("branches[0].answer", locs)
        self.assertIn("branches[1].answer", locs)
        for e in cm.exception.errors:
            self.assertTrue(e["message"])

    def test_depth_limit_enforced(self):
        payload = {
            "problem": {"op": ">", "numerator": ["x"], "denominator": ["x+1"]},
            "branches": [{
                "condition": "x>0",
                "children": [{"condition": "x>1", "children": [{"condition": "x>2", "answer": "x>2"}]}],
            }],
        }
        with self.assertRaises(ValidationError) as cm:
            grade_payload(payload)
        self.assertTrue(any("最多两层" in e["message"] for e in cm.exception.errors))


class EdgeCaseTests(unittest.TestCase):
    def test_crossing_answer_and_out_of_scope_witness(self):
        payload = {
            "problem": {"op": "<=",
                        "numerator": ["2x-2", "-x+3"],
                        "denominator": ["x", "x-2"]},
            "branches": [
                {"condition": "1/2 ≤ x ≤ 5/2", "answer": "[-1, 4]"},
                {"condition": "x=2", "answer": "{2}"},
            ],
        }
        r = grade_payload(payload)
        self.assertEqual(r["truth"]["text"],
                         "(-∞, 0) ∪ [1, 2) ∪ [3, +∞)")
        b1 = r["tree"][0]
        self.assertEqual(b1["expected"]["text"], "[1, 2)")
        self.assertEqual(b1["extra"]["set"]["text"], "[-1, 1) ∪ [2, 4]")
        self.assertEqual([w["x"] for w in b1["denominator_violations"]], ["0", "2"])
        reasons = {w["reason"] for w in b1["extra"]["witnesses"]}
        self.assertIn("outside_scope", reasons)  # 回归：interval_text 导入缺失曾在此崩溃
        b2 = r["tree"][1]
        self.assertEqual(b2["status"], "extra")
        self.assertEqual([w["x"] for w in b2["denominator_violations"]], ["2"])
        self.assertEqual(r["root_coverage"]["uncovered_true"]["set"]["text"],
                         "(-∞, -1) ∪ (4, +∞)")


class FlaskApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from app.server import create_app
        except ImportError:
            raise unittest.SkipTest("Flask 未安装，跳过 API 测试")
        cls.app = create_app()
        cls.client = cls.app.test_client()

    def test_index_and_health(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("批阅台".encode("utf-8"), resp.data)
        h = self.client.get("/healthz")
        self.assertEqual(h.status_code, 200)
        self.assertTrue(h.get_json()["ok"])

    def test_grade_api_success(self):
        resp = self.client.post("/api/grade", json=DEMO_PAYLOAD)
        self.assertEqual(resp.status_code, 200, msg=resp.data)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["truth"]["text"], "(-∞, -1) ∪ [1, 2] ∪ (3, +∞)")

    def test_grade_api_validation_422_keeps_shape(self):
        resp = self.client.post("/api/grade", json={"problem": {}, "branches": []})
        self.assertEqual(resp.status_code, 422)
        data = resp.get_json()
        self.assertFalse(data["ok"])
        self.assertTrue(data["errors"])
        self.assertTrue(all("loc" in e and "message" in e for e in data["errors"]))

    def test_grade_api_bad_json(self):
        resp = self.client.post("/api/grade", data="not json",
                                content_type="application/json")
        self.assertEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
