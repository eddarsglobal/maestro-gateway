"""R6 FIX3: bounded host evidence and training-planning known-defect screen."""
import unittest
from datetime import date
from unittest.mock import patch
from maestro_gateway import hardware_context as h


class TrainingGroundingTests(unittest.TestCase):
    prompt = ("Combien de temps nous faut-il pour développer un modèle IA "
              "avec de hautes capacités de raisonnement, exclusivement avec notre Mac ?")

    def test_owner_topic(self):
        self.assertTrue(h.training_planning_requested(self.prompt))
        self.assertTrue(h.training_planning_requested("Can my computer train an AI model?"))
        self.assertFalse(h.training_planning_requested("Bonjour"))
        self.assertFalse(h.training_planning_requested("What is GPU memory?"))

    def test_inventory_and_allocation_separated(self):
        text = h.render_training_plan({"os": "Darwin", "architecture": "x86_64",
                                       "ram_bytes": 32 * 2**30, "resident_vram_bytes": 0},
                                      today=date(2026, 12, 4))
        for required in ("2026-12-04", "installed RAM=32.00 GiB",
                         "inference VRAM allocation=0.00 GiB", "UNKNOWN: physical GPU",
                         "Zero inference VRAM does not imply no GPU",
                         "measured training throughput"):
            self.assertIn(required, text)

    def test_unknown_not_zero(self):
        text = h.render_training_plan({})
        self.assertIn("inference VRAM allocation=unknown", text)
        self.assertIn("installed RAM=unknown", text)

    def test_workload_and_three_approaches(self):
        text = h.render_training_plan({})
        for required in ("without training", "fine-tuning", "training from scratch",
                         "No unconditional duration", "training tokens / measured training tokens per second"):
            self.assertIn(required, text)

    def test_scope_and_single_snapshot(self):
        with patch.object(h, "snapshot", return_value={}) as sample:
            self.assertIn("LOCAL EVIDENCE", h.instruction_for(self.prompt))
            self.assertEqual(h.instruction_for("Bonjour"), "")
            sample.assert_called_once()

    def test_observed_false_gpu_claim(self):
        self.assertEqual(h.training_known_defect(
            "Même si votre Mac est puissant en x86_64, il n'a pas de mémoire vidéo dédiée."),
            "hardware_gpu_inventory_unverified")

    def test_unified_memory_claim(self):
        self.assertEqual(h.training_known_defect(
            "Cela limite la bande passante de la RAM et le contrôleur de mémoire unifié."),
            "hardware_memory_architecture_unverified")

    def test_conditional_and_unknown_claims(self):
        for text in ("Si votre Mac n'a pas de GPU dédié, le calcul sera plus lent.",
                     "0 GiB ne signifie pas que votre Mac n'a pas de GPU.",
                     "Le GPU physique reste inconnu; son allocation actuelle est de 0 GiB.",
                     "Zero VRAM does not mean your computer has no GPU."):
            self.assertIsNone(h.training_known_defect(text), text)

    def test_no_claim_to_certify_answer(self):
        self.assertIsNone(h.training_known_defect("Un modèle local est envisageable."))


if __name__ == "__main__":
    unittest.main()
