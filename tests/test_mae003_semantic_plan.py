import unittest
from maestro_gateway.hybrid_calculation import detect_problem, Problem
from maestro_gateway.semantic_plan import (
    compile_expression, evaluate_semantic_plan, semantic_instruction,
    completion_status, PlanRejected,
)

FACTORY = "Une usine produit 168 pièces par jour pendant 15 jours. Elle répartit toute sa production équitablement entre 9 magasins. Chaque magasin vend ensuite 37 pièces et double son stock restant. Combien de pièces possède finalement chaque magasin ? Explique ton calcul."
WAREHOUSE = "Une entreprise fabrique 157 produits par jour pendant 23 jours. Elle répartit sa production équitablement entre 7 entrepôts, puis ajoute 142 produits à chaque entrepôt. Si chaque entrepôt triple ensuite son stock, combien de produits possède-t-il finalement ? Explique ton calcul."


class SemanticPlanTests(unittest.TestCase):
    def problem(self, prompt=FACTORY, lang="fr"):
        return detect_problem(prompt, lang, ordinary_scope=True, caller_limit=512)

    def evaluate(self, raw, problem=None, **changes):
        kwargs = dict(done=True, reason="stop", early=False)
        kwargs.update(changes)
        return evaluate_semantic_plan(problem or self.problem(), raw, **kwargs)

    def test_compiles_named_and_numeric_expressions(self):
        expected = [["*", 1, 2], ["/", -1, 3], ["-", -2, 4], ["*", -3, 5]]
        for raw in ("((A*B)/C-D)*E", "(168*15/9-37)*2", "(a×b÷c−d)×e", "(A*15/9-D)*2"):
            self.assertEqual(compile_expression(self.problem(), raw)[0], expected)
            out, status, count = self.evaluate(raw)
            self.assertEqual((status, count), ("computed", 4))
            self.assertIn("486.", out)

    def test_exact_complete_wrappers(self):
        for raw in ("Expression: (A*B/C-D)*E", "```math\n(A*B/C-D)*E\n```", "Formule : (168*15/9-37)*2"):
            self.assertEqual(self.evaluate(raw)[1], "computed")
        self.assertEqual(self.evaluate("Voici : (A*B/C-D)*E")[1], "expression_syntax")
        self.assertEqual(self.evaluate("(A*B/C-D)*E=486")[1], "expression_syntax")
        self.assertEqual(self.evaluate("```math\n(A*B/C-D)*E")[1], "expression_syntax")

    def test_fraction_warning(self):
        out, status, count = self.evaluate("(A*B/C+D)*E", self.problem(WAREHOUSE))
        self.assertEqual((status, count), ("computed", 4))
        self.assertIn("13815/7", out)
        self.assertIn("unités indivisibles", out)

    def test_distinct_english_problem(self):
        p = self.problem("A library has 48 shelves with 17 books each. It gives away 36 books. How many books remain? Show your work.", "en")
        self.assertIn("780.", self.evaluate("48*17-36", p)[0])
        self.assertIn("ONE arithmetic expression", semantic_instruction(p, "data"))

    def test_no_invented_or_omitted_or_repeated_sources(self):
        for raw, reason in (("(A*B/C-D)*F", "unknown_source"), ("(A*B/C-D)*99", "unknown_or_repeated_value"), ("A*B", "source_coverage"), ("(A*B/C-D)*A", "source_coverage"), ("A*B/C-D+E+A", "source_coverage")):
            self.assertEqual(self.evaluate(raw), (None, reason, 0))

    def test_duplicate_values_need_labels(self):
        p = Problem("fr", (("4", 4), ("4", 4), ("2", 2)))
        self.assertEqual(self.evaluate("4*4+2", p)[1], "ambiguous_value")
        self.assertIn("18.", self.evaluate("A*B+C", p)[0])
        self.assertIn("18.", self.evaluate("A*4+2", p)[0])

    def test_no_executable_or_unsupported_forms(self):
        for raw in ("A**B+C-D+E", "A//B+C-D+E", "A(B)+C-D+E", "A.__class__", "__import__('os')", "1e2+B+C+D+E", "A*B/C-D+E;A", "A*B/C-D+E # comment", "-A+B+C+D+E"):
            self.assertIsNone(self.evaluate(raw)[0], raw)

    def test_completion_and_abstention_codes(self):
        self.assertEqual(self.evaluate("NULL")[1], "planner_abstained")
        self.assertEqual(self.evaluate("(A*B/C-D)*E", reason="length")[1], "token_limit")
        self.assertEqual(self.evaluate("(A*B/C-D)*E", early=True)[1], "early_completion")
        self.assertEqual(self.evaluate("(A*B/C-D)*E", done=None)[1], "completion_unconfirmed")
        self.assertEqual(self.evaluate("(A*B/C-D)*E", reason=None)[1], "completion_unconfirmed")
        self.assertEqual(completion_status(done=True, reason="stop", early=False), "complete")

    def test_undefined_and_numeric_bounds(self):
        p = Problem("en", (("12", 12), ("0", 0)))
        self.assertEqual(self.evaluate("A/B", p)[1], "arithmetic_undefined_or_bound")
        p = Problem("en", (("999999999", 999999999), ("999999998", 999999998)))
        self.assertEqual(self.evaluate("A*B", p)[1], "arithmetic_undefined_or_bound")

    def test_not_semantic_certification(self):
        # A structurally valid but wrong interpretation remains explicitly proposed.
        out, status, _ = self.evaluate("(A*B/C+D)*E")
        self.assertEqual(status, "computed")
        self.assertIn("Interprétation proposée", out)
        self.assertIn("634.", out)


if __name__ == "__main__":
    unittest.main()
