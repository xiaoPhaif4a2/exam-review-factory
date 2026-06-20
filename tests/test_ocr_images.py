from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path


SCRIPT_PATH = Path(__file__).resolve().parents[1] / "exam-review-factory" / "scripts" / "ocr_images.py"
SPEC = importlib.util.spec_from_file_location("ocr_images", SCRIPT_PATH)
ocr_images = importlib.util.module_from_spec(SPEC)
sys.modules["ocr_images"] = ocr_images
assert SPEC.loader is not None
SPEC.loader.exec_module(ocr_images)


class FakeEngine:
    calls: list[str] = []
    failures: set[str] = set()
    delay_seconds = 0.0

    def __call__(self, image: str):
        if self.delay_seconds:
            time.sleep(self.delay_seconds)
        name = Path(image).name
        self.calls.append(name)
        if name in self.failures:
            raise RuntimeError(f"boom: {name}")
        return [
            [[[0, 0], [1, 0], [1, 1], [0, 1]], f"text for {name}", 0.95],
            [[[0, 0], [1, 0], [1, 1], [0, 1]], "\u951b bad ocr", 0.40],
        ]


def fake_engine_factory():
    return FakeEngine()


class OcrPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        FakeEngine.calls = []
        FakeEngine.failures = set()
        FakeEngine.delay_seconds = 0.0
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.images = self.root / "images"
        self.images.mkdir()
        for name in ["001.png", "002.png", "003.png", "004.png"]:
            (self.images / name).write_bytes(b"fake image bytes")

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_pipeline(self, **overrides):
        args = {
            "image_dir": self.images,
            "output_path": self.root / "image-notes.md",
            "cache_dir": self.root / "cache",
            "workers": "1",
            "engine_factory": fake_engine_factory,
        }
        args.update(overrides)
        return ocr_images.run_ocr_pipeline(**args)

    def read_manifest(self):
        return json.loads((self.root / "cache" / "manifest.json").read_text(encoding="utf-8"))

    def test_legacy_command_shape_writes_markdown_cache_and_manifest(self):
        result = self.run_pipeline()

        self.assertEqual(result["selected_count"], 4)
        self.assertTrue((self.root / "image-notes.md").exists())
        self.assertEqual(len(list((self.root / "cache").glob("*.json"))) - 1, 4)
        manifest = self.read_manifest()
        self.assertEqual(manifest["summary"]["completed_pages"], 4)
        self.assertEqual(manifest["summary"]["flagged_segments"], 4)
        markdown = (self.root / "image-notes.md").read_text(encoding="utf-8")
        self.assertIn("LOW_CONFIDENCE SUSPICIOUS_TEXT", markdown)
        self.assertIn("Batch Summary", markdown)

    def test_range_filters_and_limit_select_expected_images(self):
        self.run_pipeline(start_index=2, end_index=4, limit=2)

        manifest = self.read_manifest()
        page_names = [page["image_name"] for page in manifest["pages"]]
        self.assertEqual(page_names, ["002.png", "003.png"])
        self.assertEqual(manifest["selected_image_count"], 2)

    def test_resume_skips_cached_pages(self):
        self.run_pipeline(limit=2)
        first_call_count = len(FakeEngine.calls)

        self.run_pipeline(limit=2)

        manifest = self.read_manifest()
        self.assertEqual(first_call_count, 2)
        self.assertEqual(len(FakeEngine.calls), 2)
        self.assertEqual(manifest["skipped_cached_count"], 2)

    def test_no_resume_reprocesses_cached_pages(self):
        self.run_pipeline(limit=2)

        self.run_pipeline(limit=2, resume=False)

        self.assertEqual(len(FakeEngine.calls), 4)
        manifest = self.read_manifest()
        self.assertEqual(manifest["skipped_cached_count"], 0)

    def test_single_page_failure_is_recorded_without_stopping_batch(self):
        FakeEngine.failures = {"002.png"}

        self.run_pipeline(limit=3)

        manifest = self.read_manifest()
        self.assertEqual(manifest["summary"]["completed_pages"], 2)
        self.assertEqual(manifest["summary"]["failed_pages"], 1)
        markdown = (self.root / "image-notes.md").read_text(encoding="utf-8")
        self.assertIn("boom: 002.png", markdown)
        self.assertIn("003.png", markdown)

    def test_threaded_fake_workers_generate_same_ordered_markdown(self):
        self.run_pipeline(workers="1")
        sequential = (self.root / "image-notes.md").read_text(encoding="utf-8")

        FakeEngine.calls = []
        self.run_pipeline(output_path=self.root / "threaded.md", cache_dir=self.root / "threaded-cache", workers="2")
        threaded = (self.root / "threaded.md").read_text(encoding="utf-8")

        self.assertEqual(
            [line for line in sequential.splitlines() if line.startswith("## ")],
            [line for line in threaded.splitlines() if line.startswith("## ")],
        )

    def test_auto_workers_records_benchmark_and_completes(self):
        self.run_pipeline(workers="auto", benchmark_pages=1, limit=3)

        manifest = self.read_manifest()
        self.assertEqual(manifest["workers_requested"], "auto")
        self.assertGreaterEqual(len(manifest["benchmark"]), 1)
        self.assertEqual(manifest["processed_or_cached_count"], 3)

    def test_benchmark_winner_ignores_failed_configurations(self):
        outcomes = [
            ocr_images.BenchmarkOutcome(worker_count=1, elapsed_seconds=5.0, completed_count=2, failed_count=0),
            ocr_images.BenchmarkOutcome(worker_count=2, elapsed_seconds=1.0, completed_count=1, failed_count=1),
            ocr_images.BenchmarkOutcome(worker_count=4, elapsed_seconds=2.0, completed_count=2, failed_count=0),
        ]

        self.assertEqual(ocr_images.choose_benchmark_winner(outcomes), 4)

    def test_benchmark_winner_falls_back_to_one_when_all_fail(self):
        outcomes = [
            ocr_images.BenchmarkOutcome(worker_count=2, elapsed_seconds=1.0, completed_count=0, failed_count=2),
            ocr_images.BenchmarkOutcome(worker_count=4, elapsed_seconds=2.0, completed_count=0, failed_count=2),
        ]

        self.assertEqual(ocr_images.choose_benchmark_winner(outcomes), 1)


if __name__ == "__main__":
    unittest.main()
