"""MAE-002/003: generic complex foreground budget alignment."""
import unittest
from maestro_gateway.response_effort import (
    complex_conversation_budget, complex_reply_guidance, stream_completion_policy,
)
from maestro_gateway.ollama_gateway_client import _effective_generation_timeout


class ComplexConversationBudgetTests(unittest.TestCase):
    def eligible(self, **overrides):
        args = dict(task="complex", workspace_active=False,
                    specialized_delivery=False, stream_mode="disabled")
        args.update(overrides)
        return complex_conversation_budget(**args)

    def effective(self, **overrides):
        args = dict(configured=150.0, remaining=209.0, foreground=True,
                    hardware_reasoning=False, explicit_timeout=False,
                    complex_conversation=True)
        args.update(overrides)
        return _effective_generation_timeout(**args)

    def test_generic_complex_lane(self):
        self.assertTrue(self.eligible())
        for task in ("quick", "normal", "code"):
            self.assertFalse(self.eligible(task=task))

    def test_excluded_lanes(self):
        self.assertFalse(self.eligible(workspace_active=True))
        self.assertFalse(self.eligible(specialized_delivery=True))
        self.assertFalse(self.eligible(stream_mode="one_sentence"))

    def test_budget_alignment(self):
        self.assertEqual(self.effective(), 204.0)
        self.assertEqual(self.effective(remaining=300), 240.0)
        self.assertEqual(self.effective(remaining=50), 45.0)
        self.assertEqual(self.effective(remaining=4), 0.0)

    def test_explicit_and_background_limits(self):
        self.assertEqual(self.effective(explicit_timeout=True), 150.0)
        self.assertEqual(self.effective(explicit_timeout=True, configured=80), 80)
        self.assertEqual(self.effective(foreground=False), 150.0)
        self.assertEqual(self.effective(complex_conversation=False), 150.0)

    def test_no_early_stream_completion(self):
        self.assertEqual(stream_completion_policy(
            "complex", "Propose un plan.", workspace_active=False, max_tokens=512),
            {"mode": "disabled"})

    def test_soft_guidance_respects_explicit_detail(self):
        self.assertIn("actionable priorities", complex_reply_guidance("Propose un plan.", 512))
        self.assertEqual(complex_reply_guidance("Explique en détail.", 512), "")
        self.assertEqual(complex_reply_guidance("Propose un plan.", 128), "")


if __name__ == "__main__":
    unittest.main()
