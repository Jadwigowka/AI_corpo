import base64
import unittest

from agent_manager_v2.application_history import STATUS_HISTORY_FIELDS, STATUS_HISTORY_PATH
from agent_manager_v2.recruitment_history import RECRUITMENT_HISTORY_FIELDS, RECRUITMENT_HISTORY_PATH
from agent_manager_v2.github_snapshot import GitHubSnapshotReader, SNAPSHOT_PATHS


class FakeTransport:
    def __init__(self, files):
        self.files = files

    def request(self, method, path, body=None):
        if path.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "a" * 40}}
        if path.endswith("/git/commits/" + "a" * 40):
            return {"tree": {"sha": "b" * 40}}
        if path.endswith("/git/trees/" + "b" * 40 + "?recursive=1"):
            return {
                "tree": [
                    {"path": file_path, "type": "blob", "sha": str(index)}
                    for index, file_path in enumerate(self.files)
                ]
            }
        if "/git/blobs/" in path:
            sha = path.rsplit("/", 1)[-1]
            file_path = list(self.files)[int(sha)]
            return {
                "content": base64.b64encode(self.files[file_path].encode("utf-8")).decode("ascii")
            }
        raise AssertionError(f"Unexpected request: {method} {path}")


class GitHubSnapshotHistoryTests(unittest.TestCase):
    def test_missing_history_file_is_initialized_with_canonical_header(self):
        files = {
            path: ""
            for path in SNAPSHOT_PATHS
            if path not in {STATUS_HISTORY_PATH, RECRUITMENT_HISTORY_PATH} and not path.startswith("audit/")
        }
        files["organizations/REGISTRY.csv"] = "organization_id,type,name\n"
        snapshot = GitHubSnapshotReader(
            FakeTransport(files), "owner/repository", "main"
        ).read_snapshot()

        self.assertEqual(
            snapshot.files[STATUS_HISTORY_PATH],
            ",".join(STATUS_HISTORY_FIELDS) + "\n",
        )
        self.assertEqual(
            snapshot.files[RECRUITMENT_HISTORY_PATH],
            ",".join(RECRUITMENT_HISTORY_FIELDS) + "\n",
        )

    def test_existing_history_file_is_loaded_from_snapshot(self):
        history = ",".join(STATUS_HISTORY_FIELDS) + "\n"
        files = {
            path: ""
            for path in SNAPSHOT_PATHS
            if path != STATUS_HISTORY_PATH and not path.startswith("audit/")
        }
        files["organizations/REGISTRY.csv"] = "organization_id,type,name\n"
        files[STATUS_HISTORY_PATH] = history
        recruitment_history = ",".join(RECRUITMENT_HISTORY_FIELDS) + "\n"
        files[RECRUITMENT_HISTORY_PATH] = recruitment_history
        snapshot = GitHubSnapshotReader(
            FakeTransport(files), "owner/repository", "main"
        ).read_snapshot()

        self.assertEqual(snapshot.files[STATUS_HISTORY_PATH], history)
        self.assertEqual(snapshot.files[RECRUITMENT_HISTORY_PATH], recruitment_history)


if __name__ == "__main__":
    unittest.main()
