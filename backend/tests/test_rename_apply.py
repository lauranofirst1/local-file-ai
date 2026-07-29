from __future__ import annotations

import tempfile
import unittest
import logging
import os
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import create_app
from app.api.routes import files
from app.db import sqlite as sqlite_repo


class RenameApplyTests(unittest.TestCase):
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)
        os.environ["LOCAL_FILE_AI_DISABLE_WATCHER"] = "1"
        self.tempdir = tempfile.TemporaryDirectory()
        self.root = Path(self.tempdir.name)
        self.db_path = self.root / "test.sqlite3"
        self.client = TestClient(create_app())
        files.ACTIVE_INDEX_ROOT = self.root

    def tearDown(self) -> None:
        files.ACTIVE_INDEX_ROOT = None
        os.environ.pop("LOCAL_FILE_AI_DISABLE_WATCHER", None)
        self.tempdir.cleanup()
        logging.disable(logging.NOTSET)

    def seed_document(self, name: str = "old.pdf", recommended_name: str = "recommended.pdf") -> dict:
        path = self.root / name
        path.write_text("first page text", encoding="utf-8")
        item = {
            "path": str(path),
            "name": name,
            "extension": path.suffix,
            "content": "first page text",
            "snippet": "first page text",
            "recommended_name": recommended_name,
            "recommended_folder": "Documents/추천",
            "summary": "summary",
            "confidence": 0.8,
            "tags": ["tag"],
        }
        sqlite_repo.upsert_document(item, db_path=self.db_path)
        return sqlite_repo.get_document(str(path), db_path=self.db_path)

    def patch_backend(self):
        def list_documents(limit: int = 100):
            return sqlite_repo.list_documents(limit=limit, db_path=self.db_path)

        def update_document_path(old_path: str, new_path: str, clear_recommended_name: bool = False):
            return sqlite_repo.update_document_path(
                old_path,
                new_path,
                db_path=self.db_path,
                clear_recommended_name=clear_recommended_name,
            )

        def update_analysis(path: str, analysis: dict):
            return sqlite_repo.update_analysis(path, analysis, db_path=self.db_path)

        return patch.multiple(
            files,
            list_documents=list_documents,
            update_document_path=update_document_path,
            update_analysis=update_analysis,
            update_document_path_metadata=lambda old_path, new_path: True,
        )

    def test_single_file_rename_updates_filesystem_and_sqlite(self):
        row = self.seed_document()
        with self.patch_backend():
            response = self.client.post(
                "/files/rename/apply",
                json={"ids": ["1"], "items": [{"id": "1", "name": "final.pdf"}]},
            )

        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["applied"], 1)
        self.assertFalse(Path(row["path"]).exists())
        target = self.root / "final.pdf"
        self.assertTrue(target.exists())
        updated = sqlite_repo.get_document(str(target), db_path=self.db_path)
        self.assertEqual(updated["name"], "final.pdf")
        self.assertEqual(updated["recommended_folder"], "Documents/추천")
        self.assertEqual(updated["summary"], "summary")
        self.assertEqual(updated["recommended_name"], "")

    def test_batch_rename_allows_multiple_files(self):
        self.seed_document("one.pdf", "one_new.pdf")
        self.seed_document("two.txt", "two_new.txt")
        with self.patch_backend():
            response = self.client.post("/files/rename/apply", json={"ids": ["1", "2"]})

        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["applied"], 2)
        self.assertTrue((self.root / "one_new.pdf").exists())
        self.assertTrue((self.root / "two_new.txt").exists())

    def test_invalid_filenames_fail_before_rename(self):
        bad_names = [
            ("", "empty_name"),
            ("   ", "empty_name"),
            ("../escape.pdf", "path_not_allowed"),
            ("/tmp/escape.pdf", "path_not_allowed"),
            ("folder/file.pdf", "path_not_allowed"),
            ("folder\\file.pdf", "path_not_allowed"),
            ("CON.pdf", "invalid_name"),
            ("bad:name.pdf", "path_not_allowed"),
        ]
        for bad_name, reason in bad_names:
            with self.subTest(bad_name=bad_name):
                self.assertEqual(files._build_safe_rename({"path": str(self.root / "old.pdf"), "ext": "PDF"}, bad_name)[1], reason)

    def test_target_exists_fails(self):
        self.seed_document()
        (self.root / "final.pdf").write_text("existing", encoding="utf-8")
        with self.patch_backend():
            response = self.client.post(
                "/files/rename/apply",
                json={"ids": ["1"], "items": [{"id": "1", "name": "final.pdf"}]},
            )

        payload = response.json()
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["results"][0]["reason"], "target_exists")
        self.assertTrue((self.root / "old.pdf").exists())

    def test_extension_is_preserved_when_missing_or_changed(self):
        row = {"path": str(self.root / "old.pdf"), "ext": "PDF"}
        self.assertEqual(files._build_safe_rename(row, "capstone")[0], "capstone.pdf")
        self.assertEqual(files._build_safe_rename(row, "capstone.docx")[0], "capstone.pdf")

    def test_numeric_ids_and_ids_only_are_supported(self):
        self.seed_document(recommended_name="from_db.pdf")
        with self.patch_backend():
            response = self.client.post("/files/rename/apply", json={"ids": [1]})

        payload = response.json()
        self.assertEqual(payload["status"], "ok")
        self.assertTrue((self.root / "from_db.pdf").exists())

    def test_unknown_id_fails(self):
        self.seed_document()
        with self.patch_backend():
            response = self.client.post("/files/rename/apply", json={"ids": ["2"]})

        payload = response.json()
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["results"][0]["reason"], "document_not_found")

    def test_empty_request_returns_failed_response(self):
        with self.patch_backend():
            response = self.client.post("/files/rename/apply", json={})

        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["results"][0]["reason"], "empty_request")

    def test_sqlite_failure_rolls_back_file_rename(self):
        row = self.seed_document()
        with patch.object(files, "list_documents", return_value=[row]), \
            patch.object(files, "update_document_path", side_effect=RuntimeError("db down")), \
            patch.object(files, "update_document_path_metadata", return_value=True):
            response = self.client.post(
                "/files/rename/apply",
                json={"ids": ["1"], "items": [{"id": "1", "name": "final.pdf"}]},
            )

        payload = response.json()
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["results"][0]["reason"], "database_error")
        self.assertTrue((self.root / "old.pdf").exists())
        self.assertFalse((self.root / "final.pdf").exists())

    def test_chroma_metadata_failure_rolls_back_file_and_sqlite(self):
        row = self.seed_document()

        def update_document_path(old_path: str, new_path: str, clear_recommended_name: bool = False):
            return sqlite_repo.update_document_path(
                old_path,
                new_path,
                db_path=self.db_path,
                clear_recommended_name=clear_recommended_name,
            )

        with patch.object(files, "list_documents", return_value=[row]), \
            patch.object(files, "update_document_path", side_effect=update_document_path), \
            patch.object(files, "update_analysis", side_effect=lambda path, analysis: sqlite_repo.update_analysis(path, analysis, db_path=self.db_path)), \
            patch.object(files, "update_document_path_metadata", side_effect=RuntimeError("chroma down")):
            response = self.client.post(
                "/files/rename/apply",
                json={"ids": ["1"], "items": [{"id": "1", "name": "final.pdf"}]},
            )

        payload = response.json()
        self.assertEqual(payload["status"], "failed")
        self.assertEqual(payload["results"][0]["reason"], "vector_database_error")
        self.assertTrue((self.root / "old.pdf").exists())
        self.assertFalse((self.root / "final.pdf").exists())
        restored = sqlite_repo.get_document(str(self.root / "old.pdf"), db_path=self.db_path)
        self.assertEqual(restored["recommended_name"], "recommended.pdf")

    def test_chroma_metadata_update_is_called(self):
        row = self.seed_document()
        calls = []

        def record_chroma_update(old_path: str, new_path: str):
            calls.append((old_path, new_path))
            return True

        with self.patch_backend(), patch.object(files, "update_document_path_metadata", side_effect=record_chroma_update):
            self.client.post(
                "/files/rename/apply",
                json={"ids": ["1"], "items": [{"id": "1", "name": "final.pdf"}]},
            )

        self.assertEqual(len(calls), 1)
        self.assertTrue(calls[0][0].endswith("old.pdf"))
        self.assertTrue(calls[0][1].endswith("final.pdf"))


if __name__ == "__main__":
    unittest.main()
