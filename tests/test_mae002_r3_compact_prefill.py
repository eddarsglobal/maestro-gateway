"""MAE-002 R3: scoped prompt compaction and honest native timing."""
import json
import unittest
from unittest.mock import patch

from maestro_gateway.mission import (
    _compact_fr_identity_instruction, _maestro_identity_instruction,
)
from maestro_gateway.ollama_gateway_client import (
    GatewayOllamaClient, MISSION_FOREGROUND, MISSION_STREAM_POLICY,
    _provider_duration_ms, current_stream_metrics, reset_stream_metrics,
)


class R3Tests(unittest.TestCase):
    def test_instruction_preserves_request_and_contract(self):
        prompt = "Bonjour, qui es-tu et comment peux-tu m'aider à développer une application ?"
        text = _compact_fr_identity_instruction(prompt, "French")
        self.assertTrue(text.endswith(prompt))
        self.assertEqual(text.count(prompt), 1)
        self.assertIn("MAESTRO", text)
        self.assertIn("explicitement autorisées", text)
        self.assertIn("N'invente ni actions", text)
        self.assertIn("SYSTEM IDENTITY CONTRACT", _maestro_identity_instruction(text))

    def test_provider_duration_units_and_missing(self):
        self.assertEqual(_provider_duration_ms(15_000_000_000), 15000.0)
        self.assertEqual(_provider_duration_ms(0), 0.0)
        for value in (None, True, -1, "123", 1.5, 10**30):
            self.assertIsNone(_provider_duration_ms(value))

    def test_foreground_unobserved_residency_and_budget(self):
        class Capture(GatewayOllamaClient):
            def _bounded_generate_request(self, path, payload):
                self.captured = payload
                return {"done": True, "response": "ok"}
        client = Capture()
        fg = MISSION_FOREGROUND.set(True)
        reset_stream_metrics()
        try:
            with patch.object(client, "_provider_model_resident", side_effect=AssertionError):
                client._request("/api/generate", {
                    "model": "neutral", "prompt": "hello", "options": {"num_predict": 512}
                })
            m = current_stream_metrics()
            self.assertIsNone(m["provider_resident_before_request"])
            self.assertEqual(m["provider_residency_observation"], "not_checked")
            self.assertEqual(client.captured["options"]["num_predict"], 512)
        finally:
            MISSION_FOREGROUND.reset(fg)
            reset_stream_metrics()

    def test_native_terminal_durations(self):
        rows = [
            {"response": "Bonjour.", "done": False},
            {"done": True, "prompt_eval_duration": 12_500_000_000,
             "eval_duration": 25_000_000_000},
        ]
        class Reply:
            status = 200
            def readline(self, limit):
                return (json.dumps(rows.pop(0)) + "\n").encode() if rows else b""
        class Connection:
            sock = None
            def __init__(self, *args, **kwargs): pass
            def request(self, *args, **kwargs): pass
            def getresponse(self): return Reply()
            def close(self): pass
        sp = MISSION_STREAM_POLICY.set({"mode": "disabled"})
        reset_stream_metrics()
        try:
            with patch("maestro_gateway.ollama_gateway_client.http.client.HTTPConnection", Connection):
                GatewayOllamaClient(timeout=5)._bounded_generate_request(
                    "/api/generate", {"model": "neutral", "prompt": "x"})
            metrics = current_stream_metrics()
            self.assertEqual(metrics["provider_prompt_eval_ms"], 12500.0)
            self.assertEqual(metrics["provider_decode_eval_ms"], 25000.0)
        finally:
            MISSION_STREAM_POLICY.reset(sp)
            reset_stream_metrics()


if __name__ == "__main__":
    unittest.main()
