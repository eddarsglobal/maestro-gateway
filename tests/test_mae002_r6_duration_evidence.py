"""Evidence admission for standalone local model development estimates."""
import unittest
from maestro_gateway.hardware_context import (
    unmeasured_estimate_scope, unmeasured_duration_defect,
    UNKNOWN_ESTIMATE_INSTRUCTION,
)


class DurationEvidenceTests(unittest.TestCase):
    question = ("Combien de temps nous faut-il pour développer un modèle IA "
                "avec de hautes capacités de raisonnement, exclusivement avec notre Mac ?")

    def test_owner_scope(self):
        self.assertTrue(unmeasured_estimate_scope(self.question))
        self.assertTrue(unmeasured_estimate_scope("How long to train an AI model on my computer?"))

    def test_observed_false_estimate(self):
        self.assertEqual(unmeasured_duration_defect(
            "Développer un modèle prend environ 24 à 48 heures de calcul, soit 1 à 2 jours."),
            "hardware_duration_evidence_missing")

    def test_range_variants(self):
        for text in ("plusieurs années", "2–3 weeks", "einige Monate",
                     "quarante heures", "24h", "**48 heures**", "1,5 jours"):
            self.assertEqual(unmeasured_duration_defect(text),
                             "hardware_duration_evidence_missing", text)

    def test_unknown_and_hardware_numbers(self):
        self.assertIsNone(unmeasured_duration_defect(
            "32 Gio de RAM; le temps reste inconnu sans mesurer le débit d'entraînement."))
        self.assertIsNone(unmeasured_duration_defect(
            "Il faut mesurer les tokens par seconde et définir le corpus."))

    def test_numerical_scenario_excluded(self):
        self.assertFalse(unmeasured_estimate_scope(self.question, "USER: 100000 tokens à 10 tokens/s"))
        self.assertFalse(unmeasured_estimate_scope(
            "How long to train an AI model on my computer if throughput is known?"))

    def test_unrelated_excluded(self):
        self.assertFalse(unmeasured_estimate_scope("Bonjour"))
        self.assertFalse(unmeasured_estimate_scope("How long to train an AI model on my computer in detail?"))

    def test_explicit_unknown_instruction(self):
        for part in ("DURATION EVIDENCE: UNKNOWN", "No training workload",
                     "three approaches", "measured training"):
            self.assertIn(part, UNKNOWN_ESTIMATE_INSTRUCTION.replace("Explain the three approaches", "three approaches"))


if __name__ == "__main__":
    unittest.main()
