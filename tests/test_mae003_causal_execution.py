import unittest
from maestro_gateway.latency_attribution import (
    phase_sample, summarize_phases, phase_guidance, native_advisory_allowed,
)


class CausalExecutionTests(unittest.TestCase):
    def sample(self, **changes):
        row = dict(transport_wall_ms=130000, load_ms=1000,
                   provider_prompt_eval_ms=30000, provider_decode_eval_ms=90000)
        row.update(changes)
        return phase_sample(row)

    def test_paired_residual(self):
        self.assertEqual(self.sample(), (130000, 1000, 30000, 90000, 9000))

    def test_invalid_missing_overlapping_and_boolean(self):
        for changes in ({"load_ms": None}, {"provider_prompt_eval_ms": True},
                        {"provider_decode_eval_ms": 0}, {"load_ms": 100000},
                        {"transport_wall_ms": float("inf")}, {"load_ms": -1}):
            self.assertIsNone(self.sample(**changes))

    def test_pooled_same_attempts_not_difference_of_medians(self):
        s = summarize_phases([self.sample(), self.sample(transport_wall_ms=260000,
            load_ms=1000, provider_prompt_eval_ms=100000, provider_decode_eval_ms=150000)])
        self.assertEqual(s["phase_samples"], 2)
        self.assertEqual(s["phase_shares_pct"]["decode"], 61.5)
        self.assertEqual(s["observed_majority_phase"], "decode")
        self.assertIn("not measured network/storage", phase_guidance(s))
        self.assertIn("avoiding redundant model passes", phase_guidance(s))

    def test_unknown_not_network_diagnosis(self):
        self.assertIn("bottleneck unknown", phase_guidance(summarize_phases([])))
        self.assertEqual(summarize_phases([self.sample()])["observed_majority_phase"], "unknown")
        row = self.sample(transport_wall_ms=300000)
        self.assertEqual(summarize_phases([row, row])["observed_majority_phase"], "unknown")

    def test_prefill_and_load_priorities(self):
        for key, row in (("prefill", self.sample(provider_prompt_eval_ms=100000, provider_decode_eval_ms=10000)),
                         ("load", self.sample(load_ms=100000, provider_prompt_eval_ms=10000, provider_decode_eval_ms=10000))):
            self.assertEqual(summarize_phases([row, row])["observed_majority_phase"], key)

    def test_advisory_only_matched_local_self_performance(self):
        s = dict(scope="same_route_language", phase_samples=2)
        self.assertTrue(native_advisory_allowed(performance_domain=True, self_knowledge=True, summary=s))
        self.assertFalse(native_advisory_allowed(performance_domain=False, self_knowledge=True, summary=s))
        self.assertFalse(native_advisory_allowed(performance_domain=True, self_knowledge=False, summary=s))
        for summary in ({"scope": "mixed_conversation_routes", "phase_samples": 2},
                        {"scope": "same_route_language", "phase_samples": 1}, {}):
            self.assertFalse(native_advisory_allowed(performance_domain=True, self_knowledge=True, summary=summary))


if __name__ == "__main__":
    unittest.main()
