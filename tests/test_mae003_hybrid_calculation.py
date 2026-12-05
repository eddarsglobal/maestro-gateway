import unittest

from maestro_gateway.hybrid_calculation import detect_problem, planner_instruction, evaluate_plan


FR = "Une entreprise fabrique 157 produits par jour pendant 23 jours. Elle répartit sa production équitablement entre 7 entrepôts, puis ajoute 142 produits à chaque entrepôt. Si chaque entrepôt triple ensuite son stock, combien de produits possède-t-il finalement ? Explique ton calcul."


class HybridCalculationTests(unittest.TestCase):
    def detect(self, text=FR, language="fr", **overrides):
        args = dict(ordinary_scope=True, caller_limit=512)
        args.update(overrides)
        return detect_problem(text, language, **args)

    def test_owner_case_extracts_grounded_quantities(self):
        p = self.detect()
        self.assertEqual(p.quantities, (("157", 157), ("23", 23), ("7", 7), ("142", 142), ("triple", 3)))
        self.assertIn('[5, "triple", 3]', planner_instruction(p, FR))

    def test_fractional_units_and_exact_plan(self):
        out, status, count = evaluate_plan(self.detect(), '[["*",1,2],["/",-1,3],["+",-2,4],["*",-3,5]]', completed=True)
        self.assertEqual((status, count), ("computed", 4))
        self.assertIn("13815/7", out)
        self.assertIn("unités indivisibles", out)
        self.assertIn("3611", out)

    def test_different_problem_and_order(self):
        p = self.detect("A library has 48 shelves with 17 books each. It gives away 36 books. How many books remain? Show your work.", "en")
        out, status, count = evaluate_plan(p, '[["*",1,2],["-",-1,3]]', completed=True)
        self.assertEqual((status, count), ("computed", 2))
        self.assertIn("780.", out)
        self.assertNotIn("non-integer", out)

    def test_unknown_reference_forward_and_bool(self):
        p = self.detect("Il y a 12 paniers de 5 fruits. Combien de fruits au total ?")
        for raw in ('[["*",1,3]]', '[["*",-1,2]]', '[["*",true,2]]', '[["*",0,2]]'):
            self.assertIsNone(evaluate_plan(p, raw, completed=True)[0])

    def test_unused_input_or_step_rejected(self):
        p = self.detect("Il y a 12 paniers de 5 fruits et 6 fruits supplémentaires. Combien de fruits au total ?")
        for raw in ('[["*",1,2]]', '[["*",1,2],["+",2,3],["+",-1,3]]'):
            self.assertIsNone(evaluate_plan(p, raw, completed=True)[0])

    def test_abstention_unsafe_and_incomplete(self):
        p = self.detect()
        for raw in ('null', 'Here is the plan: []', '{"steps":[]}', '[["exec",1,2]]', '[["**",1,2]]'):
            self.assertIsNone(evaluate_plan(p, raw, completed=True)[0])
        self.assertEqual(evaluate_plan(p, '[]', completed=False)[1], "incomplete_plan")

    def test_undefined_operation(self):
        p = self.detect("Il y a 12 objets dans 0 groupes. Combien par groupe ?")
        self.assertIsNone(evaluate_plan(p, '[["/",1,2]]', completed=True)[0])

    def test_scope_and_unsupported_quantities(self):
        self.assertIsNone(self.detect(ordinary_scope=False))
        self.assertIsNone(self.detect(caller_limit=128))
        for s in ("Il y a 1,5 et 7. Combien ?", "Il y a 4 et 20 %. Combien ?", "Combien de fichiers entre 2 et 4 ?", FR + " Traduis en arabe.", "Combien de paniers de 4 ? Combien de 7 ?"):
            self.assertIsNone(self.detect(s))


if __name__ == "__main__":
    unittest.main()
