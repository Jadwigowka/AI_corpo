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



    def test_retrieval_selects_relevant_passages_instead_of_sending_full_document(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = LocalDocumentCache(Path(tmp))
            source = (
                "# Budget policy\n"
                "Daily DeepSeek spending limit is configured in USD. Set a conservative amount. "
                "Check projected input and output cost before a model request.\n\n"
                "# Office facilities\n"
                "The office has three meeting rooms, a kitchen and a bicycle storage area. "
                "Employees can book rooms for internal meetings. " * 7
            )
            result = cache.retrieve_relevant_documents(
                [("organizations/AI-CORPO-000/Regulations.md", source)],
                "DeepSeek daily spending budget input output cost",
                max_chars=500,
                max_chunks=2,
                chunk_chars=180,
            )
            self.assertIn("DeepSeek", result)
            self.assertIn("spending", result)
            self.assertNotIn("bicycle storage", result)
            self.assertLess(len(result), len(source))

    def test_identical_passages_are_deduplicated_across_documents(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = LocalDocumentCache(Path(tmp))
            shared = "# Shared rule\nAll external writes require owner approval."
            result = cache.retrieve_relevant_documents(
                [("org/Rules.md", shared), ("org/Procedures.md", shared)],
                "external writes owner approval",
                max_chars=1000,
                max_chunks=4,
                chunk_chars=200,
            )
            self.assertEqual(result.count("All external writes require owner approval."), 1)

    def test_document_hash_invalidates_cached_passages(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = LocalDocumentCache(root)
            first = cache.retrieve_relevant_documents(
                [("org/Policy.md", "# Finance\nDo not issue currency without approval.")],
                "finance currency approval",
                chunk_chars=200,
            )
            self.assertIn("Do not issue currency", first)
            second = cache.retrieve_relevant_documents(
                [("org/Policy.md", "# Finance\nAll routine expenses require a receipt.")],
                "finance expenses receipt",
                chunk_chars=200,
            )
            self.assertIn("routine expenses", second)
            self.assertNotIn("Do not issue currency", second)

    def test_retrieval_query_is_not_persisted_in_shared_document_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cache = LocalDocumentCache(root)
            private_query = "unique-private-query-fragment-93841"
            cache.retrieve_relevant_documents(
                [("org/Policy.md", "# Policy\nThe organization requires written approval.")],
                private_query,
                chunk_chars=200,
            )
            cache_text = cache.path.read_text(encoding="utf-8")
            self.assertNotIn(private_query, cache_text)

    def test_shared_source_loader_never_reads_personal_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            organization = root / "organizations/corporations/AI-CORPO-000"
            personal = root / "personal_memory/AGENT-001"
            organization.mkdir(parents=True)
            personal.mkdir(parents=True)
            (organization / "Regulations.md").write_text("# Public rule\nShared text.", encoding="utf-8")
            (organization / "provider.key").write_text("PRIVATE PROVIDER KEY", encoding="utf-8")
            (personal / "pamiec.md").write_text("PRIVATE AGENT MEMORY", encoding="utf-8")
            from agent_manager_v2.context_optimizer import load_shared_document_sources
            loaded = load_shared_document_sources(root, "personal_memory/AGENT-001/pamiec.md")
            secret_path = load_shared_document_sources(
                root, "organizations/corporations/AI-CORPO-000/provider.key"
            )
            self.assertTrue(any("Shared text" in content for _path, content in loaded))
            self.assertFalse(any("PRIVATE AGENT MEMORY" in content for _path, content in loaded))
            self.assertFalse(any("PRIVATE PROVIDER KEY" in content for _path, content in secret_path))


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
