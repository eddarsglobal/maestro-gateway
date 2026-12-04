"""R6 FIX1: scoped offline routing and timeout evidence contracts."""
import unittest
from unittest.mock import patch

from maestro_gateway.adaptive_router import classify_request
from maestro_gateway import hardware_context
from maestro_gateway.ollama_gateway_client import _timeout_observation


class HardwareInferenceBudgetTests(unittest.TestCase):
    def test_owner_question_not_quick_without_hardware_sampling(self):
        prompt = ("Combien de temps nous faut-il pour développer un modèle IA "
                  "avec de hautes capacités de raisonnement, exclusivement avec notre Mac ?")
        with patch.object(hardware_context, "snapshot", side_effect=AssertionError):
            self.assertTrue(hardware_context.relevant(prompt))
            self.assertEqual(classify_request(prompt, ui_language="fr"), "normal")

    def test_short_host_question_not_quick(self):
        self.assertEqual(classify_request("Can my computer train an AI model?"), "normal")

    def test_greeting_still_quick(self):
        self.assertEqual(classify_request("Bonjour", ui_language="fr"), "quick")

    def test_workspace_unchanged(self):
        self.assertEqual(classify_request("Can my computer train an AI model?",
                                          workspace_active=True), "complex")

    def observation(self, now, received=False, progress=0):
        return _timeout_observation(started=0, now=now, effective_timeout=150,
                                    received_chunk=received, progress_at=progress,
                                    first_progress_limit=120, progress_idle_limit=45)

    def test_absolute(self):
        self.assertEqual(self.observation(150, True, 149)["timeout_phase"], "absolute_budget")

    def test_first_progress(self):
        self.assertEqual(self.observation(120)["timeout_phase"], "first_progress")

    def test_stream_idle(self):
        self.assertEqual(self.observation(90, True, 45)["timeout_phase"], "stream_idle")

    def test_transport_timeout_content_free(self):
        info = self.observation(20)
        self.assertEqual(info, {"timeout_phase": "transport_timeout",
                                "timeout_wall_ms": 20000,
                                "effective_timeout_ms": 150000,
                                "provider_progress_observed": False})


if __name__ == "__main__":
    unittest.main()
