"""Regression: equivalent explanation requests must enter the same arithmetic lane."""
import unittest
from maestro_gateway.hybrid_calculation import detect_problem, evaluate_plan

LIBRARY = "Une bibliothèque reçoit 24 cartons contenant chacun 35 livres. Elle donne 120 livres à une école, puis répartit équitablement les livres restants entre 8 salles. Chaque salle reçoit ensuite 15 livres supplémentaires. Combien de livres possède finalement chaque salle ? Explique ton raisonnement."
FR = LIBRARY.split("?")[0] + "?"
EN = "A library has 48 shelves with 17 books each. It gives away 36 books. How many books remain?"


class SemanticAdmissionTests(unittest.TestCase):
    def detect(self, text, lang="fr", **overrides):
        opts = dict(ordinary_scope=True, caller_limit=512)
        opts.update(overrides)
        return detect_problem(text, lang, **opts)

    def test_exact_owner_prompt(self):
        p = self.detect(LIBRARY)
        self.assertIsNotNone(p)
        self.assertEqual(p.quantities, tuple((str(v), v) for v in (24, 35, 120, 8, 15)))

    def test_equivalent_french_explanations(self):
        expected = self.detect(FR)
        self.assertIsNotNone(expected)
        for suffix in (" Explique ton calcul.", " Explique ton raisonnement.", " Explique brièvement ton raisonnement.", " Détaille tes calculs.", " Justifie ta réponse.", "\nExpliquez votre raisonnement."):
            with self.subTest(suffix=suffix):
                self.assertEqual(self.detect(FR + suffix), expected)

    def test_equivalent_english_explanations(self):
        expected = self.detect(EN, "en")
        self.assertIsNotNone(expected)
        for suffix in (" Show your work.", " Explain your reasoning.", " Explain briefly your answer.", " Justify your answer."):
            self.assertEqual(self.detect(EN + suffix, "en"), expected)

    def test_compound_and_unrelated_suffixes_stay_out(self):
        for suffix in (" Explique ton raisonnement. Puis traduis en arabe.", " Explique ton raisonnement et écris un poème.", " Explique ton raisonnement. Donne aussi 3 exemples.", " Détaille tes calculs et modifie le programme.", " Explique ton raisonnement ?"):
            self.assertIsNone(self.detect(FR + suffix))

    def test_existing_scope_and_number_restrictions_preserved(self):
        self.assertIsNone(self.detect(LIBRARY, ordinary_scope=False))
        self.assertIsNone(self.detect(LIBRARY, caller_limit=128))
        self.assertIsNone(self.detect(LIBRARY, "ar"))
        for p in ("Il y a 1,5 et 7. Combien ? Explique ton raisonnement.", "Il y a 4 et 20 %. Combien ? Explique ton raisonnement.", "Combien de livres ? Explique ton raisonnement."):
            self.assertIsNone(self.detect(p))

    def test_admitted_problem_reuses_exact_arithmetic(self):
        p = self.detect(LIBRARY)
        out, status, count = evaluate_plan(p, '[["*",1,2],["-",-1,3],["/",-2,4],["+",-3,5]]', completed=True)
        self.assertEqual((status, count), ("computed", 4))
        self.assertIn("Résultat de ce plan : 105.", out)


if __name__ == "__main__":
    unittest.main()
