"""Scoped policy and capsule checks; no provider/model calls."""
import unittest
from maestro_gateway.latency_attribution import (
    phase_diagnostic_requested, native_diagnostic_mode, native_answer_budget,
    diagnostic_advisory_status, render_phase_diagnostic, summarize_phases,
)


class NativeDiagnosticTests(unittest.TestCase):
    def test_owner_case_and_other_measurement_request(self):
        self.assertTrue(phase_diagnostic_requested(
            "À partir de tes mesures locales, explique comment se répartit ta latence d'inférence entre le chargement du modèle, l'évaluation du contexte, le décodage et le temps non attribué. Identifie le poste majoritaire si les preuves suffisent, puis propose deux optimisations concrètes sans changer de modèle."))
        self.assertTrue(phase_diagnostic_requested("Use your metrics to compare model loading and decode time."))
        self.assertFalse(phase_diagnostic_requested("How can we improve reasoning speed?"))
        self.assertFalse(phase_diagnostic_requested("Use external benchmark metrics for loading and decoding."))

    def test_scope_and_explicit_review_preserved(self):
        args = dict(self_knowledge=True, ordinary_scope=True,
                    performance_or_no_domain=True, prompt="Use your metrics: loading and decode.")
        self.assertTrue(native_diagnostic_mode(**args))
        for key in ("self_knowledge", "ordinary_scope", "performance_or_no_domain"):
            self.assertFalse(native_diagnostic_mode(**{**args, key: False}))
        self.assertFalse(native_diagnostic_mode(**{**args, "prompt":
            "Use your metrics for loading and decode; request an independent review."}))

    def test_normal_main_answer_budget(self):
        args = dict(task="normal", self_knowledge=True, ordinary_scope=True, stream_mode="disabled")
        self.assertTrue(native_answer_budget(**args))
        self.assertTrue(native_answer_budget(**{**args, "task": "complex"}))
        for task in ("quick", "code"):
            self.assertFalse(native_answer_budget(**{**args, "task": task}))
        self.assertFalse(native_answer_budget(**{**args, "ordinary_scope": False}))
        self.assertFalse(native_answer_budget(**{**args, "self_knowledge": False}))
        self.assertFalse(native_answer_budget(**{**args, "stream_mode": "one_sentence"}))

    def test_optional_advisory_uses_explicit_unknown_not_second_inference(self):
        args = dict(performance_domain=True, diagnostic=True, previously_allowed=False)
        self.assertEqual(diagnostic_advisory_status(**args), "native_phase_diagnostic_limited_evidence")
        self.assertEqual(diagnostic_advisory_status(**{**args, "previously_allowed": True}), "native_phase_evidence_used")
        self.assertIsNone(diagnostic_advisory_status(**{**args, "diagnostic": False}))
        self.assertIsNone(diagnostic_advisory_status(**{**args, "performance_domain": False}))
        self.assertIsNone(diagnostic_advisory_status(**{**args, "previously_allowed": True,
                                                     "prompt": "Request an independent review."}))

    def test_missing_and_mixed_evidence_capsule(self):
        self.assertIn("bottleneck unknown", render_phase_diagnostic({"samples": 0}))
        self.assertNotIn("%", render_phase_diagnostic({"samples": 0}))
        summary = {"samples": 2, "scope": "mixed_conversation_routes",
                   **summarize_phases([(100, 5, 15, 70, 10)] * 2)}
        text = render_phase_diagnostic(summary)
        self.assertIn("mixed routes, not matched", text)
        self.assertIn("decode 70.0%", text)
        self.assertIn("not measured network/storage", text)

    def test_no_majority_claim_from_single_observation(self):
        summary = {"samples": 1, "scope": "same_route_language",
                   **summarize_phases([(100, 5, 15, 70, 10)])}
        self.assertIn("No established majority phase", render_phase_diagnostic(summary))


if __name__ == "__main__":
    unittest.main()
