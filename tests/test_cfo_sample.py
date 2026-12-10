"""The one page CFO sample must match what the real pipeline produces."""

import re
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import build_cfo_sample  # noqa: E402


class CfoSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pack, cls.report = build_cfo_sample.build_pack()
        cls.page = build_cfo_sample.render(cls.pack, cls.report)

    def test_committed_page_regenerates_from_the_pipeline(self) -> None:
        committed = build_cfo_sample.OUTPUT.read_bytes().replace(b"\r\n", b"\n")
        self.assertEqual(self.page.encode("utf-8"), committed)

    def test_page_is_built_from_a_verified_attested_pack(self) -> None:
        self.assertTrue(self.report["overall_valid"])
        self.assertTrue(all(self.report["checks"].values()))
        self.assertEqual(
            {"match"}, set(self.report["original_inputs"].values())
        )
        self.assertEqual(1, len(self.pack["attestations"]))
        self.assertIn(self.pack["pack_digest"], self.page)
        self.assertIn(self.pack["run_id"], self.page)

    def test_page_is_labelled_synthetic_and_claims_no_money_or_cause(self) -> None:
        self.assertEqual(
            "synthetic", self.pack["evidence"]["structured_plan"]["data_classification"]
        )
        self.assertIn("Synthetic data", self.page)
        self.assertIn("Descriptive association only", self.page)
        self.assertIn("The pack reports no savings figure.", self.page)
        self.assertIn("Not used in any calculation or in the grade.", self.page)
        for limitation in self.pack["evidence"]["limitations"]:
            self.assertIn(limitation["text"].replace("'", "&#x27;"), self.page)

    def test_page_is_self_contained(self) -> None:
        self.assertIsNone(re.search(r"https?://", self.page))
        self.assertNotIn("<script", self.page)
        self.assertNotIn("<img", self.page)
        self.assertNotIn("<link", self.page)


if __name__ == "__main__":
    unittest.main()
