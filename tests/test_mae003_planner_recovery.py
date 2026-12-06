import unittest
from maestro_gateway.planner_recovery import retry_allowed, retry_instruction, PROMPT_REVISION


class PlannerRecoveryTests(unittest.TestCase):
    def allowed(self, reason="expression_syntax", **changes):
        opts = dict(resource_calls=1, quality_retries=0, retry_limit=1,
                    previous_wall_ms=42000, remaining_seconds=60)
        opts.update(changes)
        return retry_allowed(reason, **opts)

    def test_syntax_and_structural_failures(self):
        for reason in ("expression_syntax", "unknown_source", "source_coverage", "ambiguous_value"):
            self.assertTrue(self.allowed(reason))

    def test_no_retry_for_incomplete_or_undefined_plan(self):
        for reason in ("token_limit", "early_completion", "completion_unconfirmed", "planner_abstained",
                       "arithmetic_undefined_or_bound", "delivery_rejected", "computed"):
            self.assertFalse(self.allowed(reason))

    def test_existing_retry_limit(self):
        for changes in (dict(resource_calls=2), dict(quality_retries=1), dict(retry_limit=0)):
            self.assertFalse(self.allowed(**changes))

    def test_remaining_budget(self):
        self.assertFalse(self.allowed(remaining_seconds=51.999))
        self.assertTrue(self.allowed(remaining_seconds=52))
        self.assertFalse(self.allowed(previous_wall_ms=0))
        self.assertFalse(self.allowed(previous_wall_ms=float("nan")))
        self.assertFalse(self.allowed(remaining_seconds=float("inf")))
        self.assertFalse(self.allowed(previous_wall_ms=True))

    def test_retry_uses_original_and_no_rejected_output(self):
        base = "SOURCE: A=17 B=23"
        for language in ("fr", "en"):
            retry = retry_instruction(base, language)
            self.assertTrue(retry.startswith(base + "\n\n"))
            self.assertIn("NULL", retry)
            self.assertIn("lettres sources" if language == "fr" else "source letters", retry)
        self.assertEqual(PROMPT_REVISION, "qualified-source-expression-recovery-v1")


if __name__ == "__main__":
    unittest.main()
