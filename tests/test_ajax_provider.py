from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_manager_v2.providers import ChatCompletionClient, ModelAssignments, ProviderError, PROVIDERS


class AjaxProviderTests(unittest.TestCase):
    def test_ajax_is_available_for_model_assignments_without_api_key(self):
        with tempfile.TemporaryDirectory() as directory:
            assignments = ModelAssignments(Path(directory))
            assignments.assign_default("ajax", "ajax-local")
            self.assertEqual(assignments.resolve(), {"provider": "ajax", "model": "ajax-local"})
            self.assertEqual(PROVIDERS["ajax"]["default_model"], "ajax")

    def test_ajax_uses_configured_local_endpoint_and_optional_key(self):
        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps({
                    "model": "ajax-local",
                    "choices": [{"message": {"content": "ready"}}],
                    "usage": {"prompt_tokens": 2, "completion_tokens": 1},
                }).encode("utf-8")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assignments = ModelAssignments(root)
            assignments.assign_default("ajax", "ajax-local")
            client = ChatCompletionClient(root, assignments)
            with patch.dict(os.environ, {"AJAX_BASE_URL": "http://127.0.0.1:9876/v1/chat/completions"}, clear=False):
                with patch.object(client.usage, "check_budget"), patch.object(client.usage, "record"):
                    with patch("agent_manager_v2.providers.urllib.request.urlopen", return_value=Response()) as urlopen:
                        answer, label = client.complete([{"role": "user", "content": "test"}])
            self.assertEqual(answer, "ready")
            self.assertIn("Ajax (local)", label)
            self.assertEqual(urlopen.call_args.args[0].full_url, "http://127.0.0.1:9876/v1/chat/completions")

    def test_ajax_rejects_non_http_endpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            assignments = ModelAssignments(root)
            assignments.assign_default("ajax", "ajax-local")
            client = ChatCompletionClient(root, assignments)
            with patch.dict(os.environ, {"AJAX_BASE_URL": "file:///tmp/model"}, clear=False):
                with patch.object(client.usage, "check_budget"):
                    with self.assertRaisesRegex(ProviderError, r"HTTP\(S\) URL"):
                        client.complete([{"role": "user", "content": "test"}])


if __name__ == "__main__":
    unittest.main()
