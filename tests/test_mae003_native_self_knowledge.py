import json
from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from maestro_gateway import native_performance as p


class NativePerformanceTests(unittest.TestCase):
    def setUp(self):
        with p._LOCK:
            p._ROWS.clear()
        self.now = 1800000000
        self.digest = "a" * 64
        self.rid = "ollama::private-test-model"

    def receipt(self, task_id="TASK-1", **attempt_changes):
        attempt = dict(resource_id=self.rid, model_fingerprint=self.digest,
                       outcome="quality_accepted", execution_profile_ref="gateway-v8.4-efficient-first",
                       early_completion=False, tokens_per_second=3.0, first_token_ms=18000,
                       transport_wall_ms=129400, generated_tokens=330)
        attempt.update(attempt_changes)
        return dict(ok=True, tx_committed=True, mode="M0_DIRECT", workspace_id=None,
                    resource_id=self.rid, task_id=task_id,
                    metrics=dict(response_origin="local_model", tool_calls=0,
                                 qualification_task="complex", routing_language="fr",
                                 model_attempt_metrics=[attempt]))

    def admit(self, receipt, **overrides):
        args = dict(observed_at=self.now, now=self.now, current_digest=self.digest)
        args.update(overrides)
        return p.record(receipt, **args)

    def summary(self, **overrides):
        args = dict(resource_id=self.rid, digest=self.digest, task="complex", language="fr", now=self.now)
        args.update(overrides)
        return p.summary_for(**args)

    def test_owner_request_and_generic_training_separation(self):
        self.assertTrue(p.operational_self_requested("Nous voulons améliorer tes capacités de raisonnement et ta rapidité, exclusivement avec notre Mac, sans changer ton modèle IA actuel."))
        self.assertTrue(p.operational_self_requested("How can we improve your reasoning speed?"))
        self.assertFalse(p.operational_self_requested("Combien de temps pour développer un modèle IA avec notre Mac ?"))
        self.assertFalse(p.operational_self_requested("Can we train your model to improve your speed?"))
        self.assertFalse(p.operational_self_requested("Bonjour MAESTRO"))

    def test_completed_long_turn_reused_without_duplicate(self):
        r = self.receipt()
        self.assertTrue(self.admit(r))
        self.assertFalse(self.admit(r, historical=True))
        s = self.summary()
        self.assertEqual(s["samples"], 1)
        self.assertEqual(s["median_transport_ms"], 129400)
        text = p.render_self_knowledge(s)
        self.assertIn("num_predict", text)
        self.assertIn("3.00 tokens/s", text)
        self.assertNotIn(self.rid, text)
        self.assertNotIn(self.digest, text)

    def test_digest_mismatch_and_expiry(self):
        self.assertFalse(self.admit(self.receipt(), current_digest="b"*64))
        self.assertTrue(self.admit(self.receipt(), historical=True, current_digest=None))
        self.assertEqual(self.summary(digest="b"*64)["samples"], 0)
        self.assertEqual(self.summary(digest=None)["samples"], 0)
        self.assertEqual(self.summary(now=self.now+8*86400)["samples"], 0)

    def test_reject_incomplete_or_untrusted_numeric_samples(self):
        for field, value in [("outcome", "timeout"), ("early_completion", True),
                             ("tokens_per_second", float("nan")), ("first_token_ms", True),
                             ("first_token_ms", 200000), ("generated_tokens", 0),
                             ("execution_profile_ref", "other")]:
            self.assertFalse(self.admit(self.receipt(**{field:value})))
        r = self.receipt(); r["tx_committed"] = False
        self.assertFalse(self.admit(r))
        r = self.receipt(); r["workspace_id"] = "WORKSPACE"
        self.assertFalse(self.admit(r))
        self.assertFalse(self.admit(self.receipt(), observed_at=self.now-8*86400))

    def test_mixed_history_is_not_adaptive_evidence(self):
        self.admit(self.receipt())
        self.assertEqual(self.summary(task="normal")["samples"], 0)
        s = self.summary(task="normal", allow_mixed=True)
        self.assertEqual(s["scope"], "mixed_conversation_routes")
        self.assertIsNone(p.soft_token_target(s, remaining_seconds=150, caller_limit=512))

    def test_adaptive_target_is_soft_conservative_and_requires_two_samples(self):
        self.admit(self.receipt())
        self.assertIsNone(p.soft_token_target(self.summary(), remaining_seconds=150, caller_limit=512))
        self.admit(self.receipt("TASK-2", tokens_per_second=2.5, first_token_ms=20000))
        s = self.summary()
        self.assertEqual(p.soft_token_target(s, remaining_seconds=150, caller_limit=512), 260)
        self.assertIsNone(p.soft_token_target(s, remaining_seconds=30, caller_limit=512))
        self.assertIsNone(p.soft_token_target(s, remaining_seconds=150, caller_limit=128))

    def test_startup_reuses_existing_conversation_metadata(self):
        from maestro_gateway import model_qualification as q
        q.reset_for_testing()
        try:
            stamp = datetime.now(timezone.utc).isoformat()
            with tempfile.TemporaryDirectory() as tmp:
                file = Path(tmp) / "CHAT-ABCDEF012345.json"
                file.write_text(json.dumps({"messages": [{"role": "assistant", "created_at": stamp,
                    "metadata": {"mission": self.receipt()}}]}), encoding="utf-8")
                q.warm_qualifications(Path(tmp))
                self.assertEqual(p.summary_for(self.rid, q.verified_version(self.rid), "complex", "fr")["samples"], 0)
                q.update_verified_versions({self.rid: self.digest})
                self.assertEqual(p.summary_for(self.rid, q.verified_version(self.rid), "complex", "fr")["samples"], 1)
                q.warm_qualifications(Path(tmp))
                self.assertEqual(p.summary_for(self.rid, q.verified_version(self.rid), "complex", "fr")["samples"], 1)
        finally:
            q.reset_for_testing()

    def test_bounded_memory_and_unknown(self):
        for i in range(150):
            self.admit(self.receipt("TASK-"+str(i)))
        self.assertEqual(len(p._ROWS), 128)
        self.assertEqual(self.summary()["samples"], 8)
        self.assertIn("unavailable", p.render_self_knowledge({"samples": 0}))


if __name__ == "__main__":
    unittest.main()
