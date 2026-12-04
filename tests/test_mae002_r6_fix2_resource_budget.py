"""R6 FIX2: existing mission envelope, explicit limits and no model calls."""
import unittest
from unittest.mock import patch
from maestro_gateway.ollama_gateway_client import (
    _effective_generation_timeout, GatewayOllamaClient,
)


class ResourceBudgetTests(unittest.TestCase):
    def budget(self, **overrides):
        params = dict(configured=150.0, remaining=209.0, foreground=True,
                      hardware_reasoning=True, explicit_timeout=False)
        params.update(overrides)
        return _effective_generation_timeout(**params)

    def test_existing_mission_budget_used(self):
        self.assertEqual(self.budget(), 204.0)

    def test_normal_unrelated_unchanged(self):
        self.assertEqual(self.budget(hardware_reasoning=False), 150.0)

    def test_background_unchanged(self):
        self.assertEqual(self.budget(foreground=False), 150.0)

    def test_explicit_limit_preserved(self):
        self.assertEqual(self.budget(configured=80, explicit_timeout=True), 80)

    def test_explicit_limit_cannot_exceed_mission(self):
        self.assertEqual(self.budget(configured=240, explicit_timeout=True), 209)

    def test_absolute_ceiling(self):
        self.assertEqual(self.budget(remaining=300), 240.0)

    def test_queue_consumes_budget(self):
        self.assertEqual(self.budget(remaining=50), 45.0)

    def test_acceptance_reserve(self):
        self.assertEqual(self.budget(remaining=4), 0.0)

    def test_default_and_operator_timeout_distinguished(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertFalse(GatewayOllamaClient()._explicit_timeout)
            self.assertTrue(GatewayOllamaClient(timeout=150)._explicit_timeout)
        with patch.dict("os.environ", {"MAESTRO_OLLAMA_REQUEST_TIMEOUT": "150"}):
            self.assertTrue(GatewayOllamaClient()._explicit_timeout)


if __name__ == "__main__":
    unittest.main()
