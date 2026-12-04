"""R6 scoped contracts. No real model, network or host mutation."""
import unittest
from unittest.mock import patch
from maestro_gateway import hardware_context as h


class HardwareContextTests(unittest.TestCase):
    def test_owner_question_matches(self):
        self.assertTrue(h.relevant("combien de temps pour developper un modele AI de haute raisonning que avec notre macOS ?"))
        self.assertTrue(h.relevant("Can my computer train an AI model?"))

    def test_unrelated_or_generic_questions_are_not_enriched(self):
        for prompt in ("Bonjour", "Explain the history of AI", "Compare Mac and Windows",
                       "What is GPU memory?", "Qui es-tu et comment peux-tu m'aider ?"):
            self.assertFalse(h.relevant(prompt))
        with patch.object(h, "snapshot", side_effect=AssertionError):
            self.assertEqual(h.instruction_for("Bonjour"), "")

    def test_intel_facts_and_unknown_gpu(self):
        with patch.object(h.platform, "system", return_value="Darwin"), \
             patch.object(h.platform, "machine", return_value="x86_64"), \
             patch.object(h.platform, "mac_ver", return_value=("14.5", ("", "", ""), "x86_64")), \
             patch.object(h, "_sysctl_int", side_effect=[6, 12, 16 * 2**30]):
            facts = h.collect_static()
        text = h.render(facts)
        self.assertIn("architecture=x86_64", text)
        self.assertIn("physical CPU cores=6", text)
        self.assertIn("logical CPUs=12", text)
        self.assertIn("installed RAM=16.00 GiB", text)
        self.assertIn("provider-reported VRAM allocation=unknown", text)
        self.assertIn("not proof of GPU training support", text)

    def test_zero_vram_distinct_from_unknown(self):
        self.assertIn("VRAM allocation=0.00 GiB", h.render({"resident_vram_bytes": 0}))
        self.assertIn("VRAM allocation=unknown", h.render({}))

    def test_recent_snapshot_reused_and_refreshed(self):
        with patch.object(h, "_STATIC", None), patch.object(h, "_VOLATILE", None), \
             patch.object(h, "_SAMPLED", 0.0), \
             patch.object(h, "collect_static", return_value={"os": "Darwin"}) as static, \
             patch.object(h, "collect_volatile", side_effect=[{"disk_free_bytes": 1}, {"disk_free_bytes": 2}]) as volatile, \
             patch.object(h.time, "monotonic", return_value=100.0) as clock:
            h.prepare_hardware_context()
            self.assertEqual(h.snapshot()["disk_free_bytes"], 1)
            clock.return_value = 131.0
            self.assertEqual(h.snapshot()["disk_free_bytes"], 2)
            static.assert_called_once()
            self.assertEqual(volatile.call_count, 2)

    def test_observation_failure_is_not_fabricated(self):
        with patch.object(h, "snapshot", side_effect=OSError):
            text = h.instruction_for("Can my computer train an AI model?")
        self.assertIn("unavailable", text)
        self.assertNotIn("VERIFIED LOCAL HOST FACTS", text)

    def test_private_values_not_rendered(self):
        text = h.render({"model": "PRIVATE-ID", "host": "PRIVATE-HOST", "path": "/private/path",
                         "architecture": "PRIVATE-ARCH", "macos_version": "PRIVATE-VERSION"})
        for value in ("PRIVATE-ID", "PRIVATE-HOST", "/private/path", "PRIVATE-ARCH", "PRIVATE-VERSION"):
            self.assertNotIn(value, text)


if __name__ == "__main__":
    unittest.main()
