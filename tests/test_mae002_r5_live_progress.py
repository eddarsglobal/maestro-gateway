"""R5: request-bound ephemeral progress, no provider or product inference."""
import tempfile
from pathlib import Path
import unittest
from maestro_gateway.mission_control import MissionControl, MISSION_PROGRESS, report_model_progress


class LiveProgressTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.control = MissionControl(Path(self.temp.name))
        self.ident = "a" * 32
        self.event = self.control.register(self.ident)
        self.control.start(self.ident)

    def test_ephemeral_counts_and_attempt_reset(self):
        c, i, e = self.control, self.ident, self.event
        c.publish_progress(i, e, "preparing")
        c.publish_progress(i, e, "generating", 2, 8)
        self.assertEqual(c.live_status(i)["live_progress"],
                         {"phase": "generating", "attempt": 1, "fragments": 2, "characters": 8})
        self.assertNotIn("live_progress", c.status(i))
        c.publish_progress(i, e, "preparing")
        self.assertEqual(c.live_status(i)["live_progress"]["attempt"], 2)
        self.assertEqual(c.live_status(i)["live_progress"]["characters"], 0)

    def test_invalid_or_foreign_progress_is_ignored(self):
        import threading
        c, i, e = self.control, self.ident, self.event
        c.publish_progress(i, e, "preparing")
        c.publish_progress(i, threading.Event(), "generating", 5, 6)
        c.publish_progress(i, e, "generating", 6, 5)
        c.publish_progress(i, e, "private text", 0, 0)
        self.assertEqual(c.live_status(i)["live_progress"]["phase"], "preparing")

    def test_cancel_removes_progress(self):
        c, i, e = self.control, self.ident, self.event
        c.cancel(i)
        c.publish_progress(i, e, "preparing")
        self.assertNotIn("live_progress", c.live_status(i))

    def test_finish_removes_progress(self):
        c, i, e = self.control, self.ident, self.event
        c.finish(i, success=True, durable_committed=True)
        c.publish_progress(i, e, "preparing")
        self.assertEqual(c.live_status(i)["state"], "completed")
        self.assertNotIn("live_progress", c.live_status(i))

    def test_context_callback_and_reset(self):
        c, i, e = self.control, self.ident, self.event
        token = MISSION_PROGRESS.set(lambda p, f, n: c.publish_progress(i, e, p, f, n))
        try:
            report_model_progress("preparing")
            report_model_progress("generating", 1, 4)
        finally:
            MISSION_PROGRESS.reset(token)
        report_model_progress("checking", 2, 8)
        self.assertEqual(c.live_status(i)["live_progress"]["phase"], "generating")


if __name__ == "__main__":
    unittest.main()
