import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from agent_manager_v2.context_optimizer import (
    CORE_SYSTEM_PROMPT, LocalDocumentCache, bounded_text, compact_history,
)
from agent_manager_v2.usage import (
    UsageBudgetError, UsageTracker, deepseek_cost_usd, is_peak_utc,
)


class ContextOptimizationTests(unittest.TestCase):
    def test_bounded_text_preserves_start_and_end(self):
        value = "START " + ("middle " * 100) + " END"
        compact = bounded_text(value, 120)
        self.assertTrue(compact.startswith("START"))
        self.assertTrue(compact.endswith("END"))
        self.assertLessEqual(len(compact), 120)

    def test_hash_cache_reuses_excerpt_and_invalidates_changed_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = LocalDocumentCache(Path(tmp))
            source = "# Policy\n\n" + ("A long policy sentence. " * 100)
            first = cache.compact_document("org/policy.md", source, 300)
            second = cache.compact_document("org/policy.md", source, 300)
            self.assertEqual(first, second)
            changed = cache.compact_document("org/policy.md", source + "\nMUST approve.", 300)
            self.assertNotEqual(first, changed)
            self.assertTrue((Path(tmp) / "agent_manager_data/context_cache/document_excerpts.json").is_file())

    def test_history_keeps_recent_messages_verbatim(self):
        history = [{"role": "user", "content": f"old-{index}"} for index in range(10)]
        compacted = compact_history(history, keep_last=3, max_summary_chars=500)
        self.assertEqual(compacted[-3:], history[-3:])
        self.assertEqual(compacted[0]["role"], "system")
        self.assertIn("old-0", compacted[0]["content"])
        self.assertIn("one distinct employee", CORE_SYSTEM_PROMPT)


class UsageTrackingTests(unittest.TestCase):
    def test_peak_hours_are_utc_weekday_windows(self):
        self.assertTrue(is_peak_utc(datetime(2026, 12, 28, 2, 0, tzinfo=timezone.utc)))
        self.assertTrue(is_peak_utc(datetime(2026, 12, 28, 7, 0, tzinfo=timezone.utc)))
        self.assertFalse(is_peak_utc(datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)))
        self.assertFalse(is_peak_utc(datetime(2026, 12, 26, 2, 0, tzinfo=timezone.utc)))
        self.assertFalse(is_peak_utc(datetime(2026, 12, 28, 4, 0, tzinfo=timezone.utc)))
        self.assertTrue(is_peak_utc(datetime(2026, 12, 28, 3, 59, tzinfo=timezone.utc)))
        self.assertFalse(is_peak_utc(datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)))

    def test_flash_off_peak_cost_estimate(self):
        cost = deepseek_cost_usd(
            "deepseek-flash", 0, 50_000, 1_800,
            datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc),
        )
        self.assertAlmostEqual(cost, 0.00858, places=8)

    def test_cache_hit_cost_estimate(self):
        cost = deepseek_cost_usd(
            "deepseek-flash", 40_000, 10_000, 1_800,
            datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc),
        )
        self.assertAlmostEqual(cost, 0.0027, places=8)

    def test_usage_summary_records_cache_and_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            tracker = UsageTracker(Path(tmp))
            tracker.record(
                "deepseek", "deepseek-flash", "AGENT-001",
                {"prompt_tokens": 50_000, "completion_tokens": 1_800,
                 "prompt_cache_hit_tokens": 40_000, "prompt_cache_miss_tokens": 10_000},
                [{"role": "user", "content": "task"}],
                datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc),
            )
            summary = tracker.summary()
            self.assertEqual(summary["totals"]["calls"], 1)
            self.assertEqual(summary["totals"]["cache_hit_tokens"], 40_000)
            self.assertEqual(summary["totals"]["cache_miss_tokens"], 10_000)
            self.assertAlmostEqual(summary["totals"]["estimated_cost_usd"], 0.0027, places=7)

    def test_daily_budget_guard_blocks_projected_overspend(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(
            "os.environ",
            {"AI_DAILY_BUDGET_USD": "0.0001", "AI_MONTHLY_BUDGET_USD": "0"},
            clear=False,
        ):
            tracker = UsageTracker(Path(tmp))
            with self.assertRaises(UsageBudgetError):
                tracker.check_budget("deepseek", "deepseek-flash", [
                    {"role": "system", "content": "A" * 1000}
                ], 1800)


if __name__ == "__main__":
    unittest.main()
