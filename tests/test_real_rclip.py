"""Optional integration test against your REAL Rclip AppImage. Skipped unless both
environment variables are set:

    RCLIP_BIN=/path/to/rclip.AppImage \
    RCLIP_TEST_DIR=/path/to/test-photo-collection \
    python3 -m unittest tests.test_real_rclip -v

It only reads: Rclip indexes RCLIP_TEST_DIR as it normally would, nothing is modified by this app.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from rclip_control.core import discovery, runner  # noqa: E402

BIN = os.environ.get("RCLIP_BIN")
DIR = os.environ.get("RCLIP_TEST_DIR")


@unittest.skipUnless(BIN and DIR, "set RCLIP_BIN and RCLIP_TEST_DIR to run")
class RealRclip(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inst = discovery.inspect_appimage(Path(BIN))

    def req(self, query, **kw):
        return runner.SearchRequest(self.inst.path, self.inst.caps, Path(DIR), query, **kw)

    def test_detected(self):
        self.assertTrue(self.inst.valid, self.inst.problem)
        self.assertEqual(self.inst.caps.machine_format(), "json")
        print("\nversion:", self.inst.version)

    def test_search(self):
        res = self.runner_search("bird", top=3)
        self.assertIsNone(res.error, res.error)
        for hit in res.hits:
            self.assertTrue(Path(hit.path).is_absolute() and Path(hit.path).exists(), hit.path)
            self.assertIsInstance(hit.score, float)
        print("\nbird:", len(res.hits), "hits, exit", res.returncode, "stderr lines:", len(res.stderr_lines))

    def test_unusual_queries_are_observed(self):
        for q in ("-bird", "+bird", "- bird", "2:bird", "nonsense qwertzuiop"):
            res = self.runner_search(q, top=2, no_indexing=True)
            print(f"\nquery {q!r}: exit={res.returncode} hits={len(res.hits)} error={res.error!r}")

    def test_raw_flag_accepted(self):
        res = self.runner_search("bird", top=3, raw=True)
        self.assertIsNone(res.error, res.error)
        print("\nbird with RAW:", len(res.hits), "hits:", [Path(h.path).name for h in res.hits])

    def runner_search(self, q, **kw):
        return runner.search(self.req(q, **kw))


if __name__ == "__main__":
    unittest.main()
