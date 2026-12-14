import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as app_main
from app.db.database import init_db
from app.db.models import User, _fmt_dt


class _MockIndex:
    def __init__(self):
        self.added = []
        self.deleted = []

    def add_chunks(self, chunks):
        self.added.extend(chunks)

    def delete_version(self, version_id: str):
        self.deleted.append(version_id)


class TestAdminRetention(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmpdir.name)
        self.db_path = self.tmp_path / "test_romi.db"
        self.orig_db_url = app_main.settings.database_url
        app_main.settings.database_url = f"sqlite:///{self.db_path}"
        init_db()

        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.user = User(id="u-admin", username="admin", password_hash="x", roles=["System administrator"])
        self.conn.execute(
            "INSERT INTO users (id, username, password_hash, roles, departments, is_active, failed_login_attempts, policy_version, created_at) VALUES (?, ?, ?, ?, ?, 1, 0, 1, ?)",
            (self.user.id, self.user.username, "x", '["System administrator"]', '["Manufacturing"]', _fmt_dt(datetime.now(timezone.utc))),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        app_main.settings.database_url = self.orig_db_url
        self.tmpdir.cleanup()

    def _insert_doc(self, doc_id: str, ver_id: str, filename: str = "sop.txt"):
        file_path = self.tmp_path / filename
        file_path.write_text("Standard Operating Procedure: Lockout Tagout steps for CNC machines. " * 2, encoding="utf-8")
        now = _fmt_dt(datetime.now(timezone.utc))
        self.conn.execute(
            "INSERT INTO documents (id, title, department, document_type, created_at) VALUES (?, ?, ?, 'SOP', ?)",
            (doc_id, "Test SOP", "Manufacturing", now),
        )
        self.conn.execute(
            """
            INSERT INTO document_versions (
                id, document_id, version_label, original_filename, storage_path, sha256_checksum,
                source_format, approval_status, uploaded_by, created_at
            ) VALUES (?, ?, '1.0', ?, ?, ?, 'txt', 'Approved', ?, ?)
            """,
            (ver_id, doc_id, filename, str(file_path), f"chk-{ver_id}", self.user.id, now),
        )
        self.conn.commit()
        return file_path

    def test_soft_delete_restore_purge_and_permanent_delete(self):
        mock_vec = _MockIndex()
        mock_bm25 = _MockIndex()
        with patch.object(app_main, "vector_store", mock_vec), patch.object(app_main, "bm25_index", mock_bm25):
            # 1. Soft-delete
            fp1 = self._insert_doc("doc-1", "ver-1", "sop1.txt")
            res_del = app_main.delete_document_version("ver-1", permanent=False, user=self.user, db=self.conn)
            self.assertEqual(res_del["approval_status"], "Pending deletion")
            self.assertTrue(fp1.exists())
            self.assertIn("ver-1", mock_vec.deleted)
            self.assertEqual(app_main.list_documents(user=self.user, db=self.conn)["documents"], [])
            self.assertEqual(len(app_main.admin_list_documents(user=self.user, db=self.conn)["documents"]), 1)

            # 2. Restore
            res_rest = app_main.restore_document_version("ver-1", user=self.user, db=self.conn)
            self.assertEqual(res_rest["approval_status"], "Approved")
            self.assertEqual(len(app_main.list_documents(user=self.user, db=self.conn)["documents"]), 1)
            self.assertGreater(len(mock_vec.added), 0)

            # 3. Purge expired (before expiry -> 0 purged; after expiry -> 1 purged)
            app_main.delete_document_version("ver-1", permanent=False, user=self.user, db=self.conn)
            res_purge_early = app_main.admin_purge_expired(user=self.user, db=self.conn)
            self.assertEqual(res_purge_early["count"], 0)

            past = _fmt_dt(datetime.now(timezone.utc) - timedelta(days=1))
            self.conn.execute("UPDATE document_versions SET purge_after = ? WHERE id = 'ver-1'", (past,))
            self.conn.commit()
            res_purge_late = app_main.admin_purge_expired(user=self.user, db=self.conn)
            self.assertEqual(res_purge_late["count"], 1)
            self.assertFalse(fp1.exists())
            self.assertIsNone(self.conn.execute("SELECT 1 FROM documents WHERE id = 'doc-1'").fetchone())

            # 4. Permanent delete
            fp2 = self._insert_doc("doc-2", "ver-2", "sop2.txt")
            res_perm = app_main.delete_document_version("ver-2", permanent=True, user=self.user, db=self.conn)
            self.assertTrue(res_perm["permanent"])
            self.assertFalse(fp2.exists())
            self.assertIsNone(self.conn.execute("SELECT 1 FROM document_versions WHERE id = 'ver-2'").fetchone())
            self.assertIsNone(self.conn.execute("SELECT 1 FROM documents WHERE id = 'doc-2'").fetchone())


if __name__ == "__main__":
    unittest.main()
