"""R6 FIX4: compact estimate scope and measured same-model recovery."""
import unittest
from maestro_gateway.hardware_context import (
    compact_estimate_requested, compact_estimate_instruction, compact_retry_fits,
)


class CompactEstimateTests(unittest.TestCase):
    prompt = ("Combien de temps nous faut-il pour développer un modèle IA "
              "avec de hautes capacités de raisonnement, exclusivement avec notre Mac ?")

    def test_owner_estimate(self):
        self.assertTrue(compact_estimate_requested(self.prompt))

    def test_english_estimate(self):
        self.assertTrue(compact_estimate_requested("How long to train an AI model on my computer?"))

    def test_explicit_and_unrelated_untouched(self):
        for prompt in ("Bonjour", "How long to train an AI model on my computer in detail?",
                       "Combien de temps pour entraîner un modèle IA sur notre Mac, en deux phrases?",
                       "How long to train an AI model on my computer based on previous results?",
                       "Can my computer train an AI model?"):
            self.assertFalse(compact_estimate_requested(prompt), prompt)

    def test_complete_soft_target(self):
        text = compact_estimate_instruction(prompt=self.prompt, language="fr")
        for value in ("60-85", "fine-tuning", "from scratch", self.prompt, "Stop when"):
            self.assertIn(value, text)
        self.assertIn("45-65", compact_estimate_instruction(
            prompt=self.prompt, language="fr", retry=True))

    def test_measured_admission(self):
        self.assertTrue(compact_retry_fits(remaining=100, tokens_per_second=5,
                                          first_token_ms=5000, requested_tokens=512))
        self.assertFalse(compact_retry_fits(remaining=40, tokens_per_second=5,
                                           first_token_ms=5000, requested_tokens=512))

    def test_missing_or_invalid_evidence(self):
        for speed in (None, 0, -1, True, float("nan"), float("inf")):
            self.assertFalse(compact_retry_fits(remaining=100, tokens_per_second=speed,
                                               first_token_ms=5000, requested_tokens=512))
        self.assertFalse(compact_retry_fits(remaining=100, tokens_per_second=5,
                                           first_token_ms=None, requested_tokens=512))

    def test_small_caller_ceiling(self):
        self.assertFalse(compact_retry_fits(remaining=100, tokens_per_second=5,
                                           first_token_ms=5000, requested_tokens=128))


if __name__ == "__main__":
    unittest.main()
