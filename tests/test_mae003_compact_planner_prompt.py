"""Scope: actual planner input rendering, no model, no network."""
import json
import unittest
from maestro_gateway.compact_planner_prompt import compact_instruction, PROMPT_REVISION

FR = "Une bibliothèque reçoit 24 cartons contenant chacun 35 livres. Elle donne 120 livres à une école, puis répartit équitablement les livres restants entre 8 salles. Chaque salle reçoit ensuite 15 livres supplémentaires. Combien de livres possède finalement chaque salle ? Explique ton raisonnement."
Q = tuple((str(v), v) for v in (24,35,120,8,15))


def previous(language, quantities, prompt):
    facts = ", ".join(f"{'ABCDEFGH'[i]}={value} ({token})" for i, (token, value) in enumerate(quantities))
    if language == "fr":
        rule = ("Traduis le problème en UNE expression arithmétique, sans la calculer. "
                "Utilise chaque quantité source exactement une fois, par sa lettre ou sa valeur. "
                "Opérations + - * / et parenthèses. Aucun résultat, aucune prose. "
                "Si impossible, réponds NULL. Exemple: (A+B)*C.")
    else:
        rule = ("Translate the problem into ONE arithmetic expression, without evaluating it. "
                "Use each source quantity exactly once, by its letter or value. "
                "Operations + - * / and parentheses. No result or prose. "
                "If impossible, output NULL. Example: (A+B)*C.")
    return rule + "\nINPUTS: " + facts + "\nPROBLEM DATA: " + json.dumps(prompt, ensure_ascii=False)


class CompactPlannerPromptTests(unittest.TestCase):
    def test_exact_input_and_bindings(self):
        s = compact_instruction("fr", Q, FR)
        self.assertEqual(json.loads(s.split("\nPROBLEM DATA: ", 1)[1]), FR)
        self.assertEqual(s.splitlines()[1], "INPUTS: A=24 B=35 C=120 D=8 E=15")
        self.assertIn("UNE expression", s)
        self.assertIn("NULL", s)
        self.assertIn("+ - * /", s)

    def test_repeated_values_and_word_multipliers(self):
        q = (("4",4),("4",4),("double",2),("triple",3))
        s = compact_instruction("fr", q, "4 et 4, double puis triple ?")
        self.assertEqual(s.splitlines()[1], "INPUTS: A=4 B=4 C=2 D=3")
        self.assertIn("double puis triple", s)

    def test_english_and_escaping(self):
        prompt = 'A\nquestion: "quotes" and \\ slash?'
        s = compact_instruction("en", Q, prompt)
        self.assertIn("ONE arithmetic expression", s)
        self.assertEqual(json.loads(s.split("\nPROBLEM DATA: ",1)[1]), prompt)
        self.assertIn("Each source quantity once", s)

    def test_measurable_character_reduction_not_tokens(self):
        for lang in ("fr", "en"):
            for q in (Q, (("7",7),("double",2)), tuple((str(v),v) for v in range(1,9))):
                old, new = previous(lang,q,FR), compact_instruction(lang,q,FR)
                self.assertLess(len(new), len(old)-70)
        self.assertEqual(PROMPT_REVISION, "compact-source-expression-v1")


if __name__ == "__main__":
    unittest.main()
