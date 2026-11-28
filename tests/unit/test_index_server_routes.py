# Unit tests for index server routes (folder/search/browse/reindex).
# Real SQLite temp-file DB; service functions patched at the routes module.
import os
import sys
import sqlite3
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

noop_decorator = lambda f: f

sys.modules['faiss'] = MagicMock()
sys.modules['open_clip'] = MagicMock()
sys.modules['torch'] = MagicMock()
sys.modules['torchvision'] = MagicMock()
sys.modules['torchvision.transforms'] = MagicMock()
sys.modules['hf_xet'] = MagicMock()
sys.modules['PySide6'] = MagicMock()
sys.modules['PySide6.QtCore'] = MagicMock()
sys.modules['PySide6.QtWidgets'] = MagicMock()
sys.modules['PySide6.QtGui'] = MagicMock()
sys.modules['requests'] = MagicMock()
sys.modules['psutil'] = MagicMock()
sys.modules['watchdog'] = MagicMock()
sys.modules['watchdog.observers'] = MagicMock()
sys.modules['watchdog.events'] = MagicMock()
sys.modules['opentelemetry'] = MagicMock()
sys.modules['opentelemetry.trace'] = MagicMock()
sys.modules['opentelemetry.sdk'] = MagicMock()
sys.modules['opentelemetry.sdk.trace'] = MagicMock()
sys.modules['opentelemetry.sdk.trace.export'] = MagicMock()
sys.modules['opentelemetry.exporter.otlp.proto.http.trace_exporter'] = MagicMock()
sys.modules['opentelemetry.sdk.resources'] = MagicMock()
sys.modules['opentelemetry.metrics'] = MagicMock()
sys.modules['opentelemetry.sdk.metrics'] = MagicMock()
sys.modules['opentelemetry.sdk.metrics.export'] = MagicMock()
sys.modules['opentelemetry.exporter.otlp.proto.http.metric_exporter'] = MagicMock()
sys.modules['opentelemetry._logs'] = MagicMock()
sys.modules['opentelemetry.sdk._logs'] = MagicMock()
sys.modules['opentelemetry.sdk._logs.export'] = MagicMock()
sys.modules['opentelemetry.exporter.otlp.proto.http._log_exporter'] = MagicMock()
sys.modules['opentelemetry.instrumentation'] = MagicMock()
sys.modules['opentelemetry.context'] = MagicMock()
sys.modules['opentelemetry.context.contextvars_context'] = MagicMock()
sys.modules['pc_common.telemetry.telemetry_client'] = MagicMock()
mock_perf = MagicMock()
mock_perf.perffunc = noop_decorator
sys.modules['dt_image_search.tools.dts_perf'] = mock_perf
sys.modules['pc_common.telemetry.telemetry_client'].with_trace = lambda _: noop_decorator

import unittest
from unittest.mock import MagicMock, patch
from importlib.resources import files

from fastapi.testclient import TestClient

from dt_image_search.index_server.app import create_app
from dt_image_search.model.dts_folder import Folder

ROUTES = 'dt_image_search.index_server.routes'
TOKEN = "tok"

HEADERS = {"X-Auth-Token": TOKEN}


class _SqliteFixture:
    def __init__(self):
        self._conn = None

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._db = os.path.join(self._tmp.name, "test.sqlite")
        conn = sqlite3.connect(self._db)
        conn.row_factory = sqlite3.Row
        conn.executescript(files("dt_image_search.model").joinpath("db_schema.sql").read_text())
        conn.commit()
        conn.close()
        return self

    def __exit__(self, *exc):
        self._tmp.cleanup()
        return False

    def connect(self):
        return sqlite3.connect(self._db, timeout=30)

    def client(self):
        conn_cm = MagicMock()
        conn_cm.return_value.__enter__ = lambda s: self.connect()
        conn_cm.return_value.__exit__ = lambda s, *a: False
        with (
            patch(f'{ROUTES}.create_db_conn', conn_cm),
            patch('dt_image_search.browse.directory_service.create_db_conn', conn_cm),
        ):
            app = create_app(ctx=MagicMock(), token=TOKEN)
            yield TestClient(app)


class TestFolderRoutes(unittest.TestCase):
    def test_list_folders_empty(self):
        with _SqliteFixture() as db:
            for client in db.client():
                resp = client.get("/folders", headers=HEADERS)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.json(), {"folders": []})

    def test_list_folders_serializes_id_as_string(self):
        db = _SqliteFixture()
        with db:
            conn = db.connect()
            conn.execute(
                "INSERT INTO folders (path, status, added_at, updated_at) "
                "VALUES ('/p/', 1, '2026-01-01T00:00:00', '2026-11-22 01:00:00')"
            )
            conn.commit()
            conn.close()
            for client in db.client():
                resp = client.get("/folders", headers=HEADERS)
                folder = resp.json()["folders"][0]
                self.assertEqual(folder["id"], str(folder["id"]))
                self.assertEqual(folder["path"], "/p/")
                self.assertEqual(folder["status"], 1)
                self.assertEqual(folder["added_at"], "2026-01-01T00:00:00")
                self.assertEqual(folder["updated_at"], "2026-11-22 01:00:00")

    def test_add_folder_new_is_201_and_watches(self):
        db = _SqliteFixture()
        with db:
            registered = Folder(id=5, path="/new/", status=0, added_at="2026-01-01T00:00:00")
            with patch(f'{ROUTES}.register_folder', return_value=(registered, True)) as mock_reg, \
                 patch(f'{ROUTES}.watch_and_index') as mock_watch, \
                 patch(f'{ROUTES}.Path.is_dir', return_value=True):
                for client in db.client():
                    resp = client.post("/folders", json={"path": "/new"}, headers=HEADERS)
                self.assertEqual(resp.status_code, 201)
                self.assertEqual(resp.json()["id"], "5")
                mock_reg.assert_called_once()
                mock_watch.assert_called_once()

    def test_add_folder_existing_is_200_no_rewatch(self):
        db = _SqliteFixture()
        with db:
            existing = Folder(id=5, path="/p/", status=2, added_at="2026-01-01T00:00:00")
            with patch(f'{ROUTES}.register_folder', return_value=(existing, False)), \
                 patch(f'{ROUTES}.watch_and_index') as mock_watch, \
                 patch(f'{ROUTES}.Path.is_dir', return_value=True):
                for client in db.client():
                    resp = client.post("/folders", json={"path": "/p"}, headers=HEADERS)
                self.assertEqual(resp.status_code, 200)
                mock_watch.assert_not_called()

    def test_add_folder_child_hits_parent_200(self):
        db = _SqliteFixture()
        with db:
            parent = Folder(id=5, path="/p/", status=2, added_at="2026-01-01T00:00:00")
            with patch(f'{ROUTES}.register_folder', return_value=(parent, False)), \
                 patch(f'{ROUTES}.watch_and_index') as mock_watch, \
                 patch(f'{ROUTES}.Path.is_dir', return_value=True):
                for client in db.client():
                    resp = client.post("/folders", json={"path": "/p/sub"}, headers=HEADERS)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json()["path"], "/p/")
                mock_watch.assert_not_called()

    def test_add_folder_not_a_directory_is_400(self):
        db = _SqliteFixture()
        with db:
            for client in db.client():
                resp = client.post("/folders", json={"path": "/definitely/not/here"}, headers=HEADERS)
            self.assertEqual(resp.status_code, 400)

    def test_delete_folder_missing_is_404(self):
        db = _SqliteFixture()
        with db:
            for client in db.client():
                resp = client.delete("/folders/123", headers=HEADERS)
            self.assertEqual(resp.status_code, 404)

    def test_delete_folder_calls_service(self):
        db = _SqliteFixture()
        with db:
            conn = db.connect()
            conn.execute("INSERT INTO folders (path, status) VALUES ('/p/', 0)")
            conn.commit()
            folder_id = conn.execute("SELECT id FROM folders WHERE path = '/p/'").fetchone()[0]
            conn.close()
            with patch(f'{ROUTES}.remove_folder') as mock_remove:
                for client in db.client():
                    resp = client.delete(f"/folders/{folder_id}", headers=HEADERS)
                self.assertEqual(resp.status_code, 204)
                self.assertEqual(mock_remove.call_count, 1)
                self.assertEqual(mock_remove.call_args.args[1], "/p/")

    def test_reindex_folder(self):
        db = _SqliteFixture()
        with db:
            conn = db.connect()
            conn.execute("INSERT INTO folders (path, status) VALUES ('/p/', 0)")
            conn.commit()
            folder_id = conn.execute("SELECT id FROM folders WHERE path = '/p/'").fetchone()[0]
            conn.close()
            with patch(f'{ROUTES}.reindex_folder') as mock_reindex:
                for client in db.client():
                    resp = client.post(f"/folders/{folder_id}/reindex", headers=HEADERS)
                self.assertEqual(resp.status_code, 202)
                self.assertEqual(mock_reindex.call_count, 1)

    def test_reindex_indexed_folder_is_200(self):
        db = _SqliteFixture()
        with db:
            conn = db.connect()
            conn.execute("INSERT INTO folders (path, status) VALUES ('/p/', 2)")
            conn.commit()
            folder_id = conn.execute("SELECT id FROM folders WHERE path = '/p/'").fetchone()[0]
            conn.close()
            with patch(f'{ROUTES}.reindex_folder') as mock_reindex:
                for client in db.client():
                    resp = client.post(f"/folders/{folder_id}/reindex", headers=HEADERS)
                self.assertEqual(resp.status_code, 200)
                mock_reindex.assert_not_called()

    def test_reindex_missing_is_404(self):
        db = _SqliteFixture()
        with db:
            for client in db.client():
                resp = client.post("/folders/999/reindex", headers=HEADERS)
            self.assertEqual(resp.status_code, 404)


class TestSearchRoute(unittest.TestCase):
    def test_search_resolves_core_paths_to_registered_files(self):
        from pathlib import Path
        from contextlib import contextmanager

        @contextmanager
        def connect():
            conn = db.connect()
            try:
                yield conn
            finally:
                conn.close()

        with _SqliteFixture() as db:
            folder_path = db._tmp.name + "/"
            image_path = folder_path + "cat.jpg"
            Path(folder_path, "1.faiss").touch()
            with db.connect() as conn:
                conn.execute("INSERT INTO folders (id, path, status) VALUES (1, ?, 2)", (folder_path,))
                conn.execute(
                    "INSERT INTO files (id, path, folder_id, clip_index, status) VALUES (11, ?, 1, 0, 1)",
                    (image_path,),
                )
            # Replace only model inference and storage boundaries. Exercise the real
            # core path lookup, search service and HTTP serialization together.
            with (
                patch("dt_image_search.search.search_service.create_db_conn", connect),
                patch("dt_image_search.index.dts_index.create_db_conn", connect),
                patch("dt_image_search.index.dts_index.get_app_data_path", return_value=Path(folder_path)),
                patch("dt_image_search.search.search_service.get_model_state", return_value="ready"),
                patch("dt_image_search.index.dts_index._query_internal", return_value=[[0, 0.87]]),
            ):
                for client in db.client():
                    response = client.get("/search?q=cat", headers=HEADERS)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["results"], [
                {"id": "11", "path": image_path, "folder_id": "1", "score": 0.87},
            ])

    def test_search_returns_merged_results(self):
        db = _SqliteFixture()
        with db:
            fake_file = MagicMock(id=11, path="photos/cat.jpg", folder_id=5)
            with patch(f'{ROUTES}.search_folders', return_value=[(fake_file, 0.87)]) as mock_search:
                for client in db.client():
                    resp = client.get("/search", params={"q": "cat"}, headers=HEADERS)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.json(), {"results": [{"id": "11", "path": "photos/cat.jpg", "folder_id": "5", "score": 0.87}]})
                mock_search.assert_called_once()

    def test_search_model_not_ready_is_503(self):
        from dt_image_search.search.search_service import ModelNotReadyError
        db = _SqliteFixture()
        with db:
            with patch(f'{ROUTES}.search_folders', side_effect=ModelNotReadyError('loading')):
                for client in db.client():
                    resp = client.get("/search", params={"q": "cat"}, headers=HEADERS)
                self.assertEqual(resp.status_code, 503)
                self.assertEqual(resp.json()["detail"]["model_state"], "loading")

    def test_search_empty_query_is_422(self):
        db = _SqliteFixture()
        with db:
            for client in db.client():
                resp = client.get("/search", params={"q": ""}, headers=HEADERS)
            self.assertEqual(resp.status_code, 422)


class TestStatusRoute(unittest.TestCase):
    def test_status_returns_model_state_and_folders(self):
        db = _SqliteFixture()
        with db:
            conn = db.connect()
            conn.execute("INSERT INTO folders (path, status) VALUES ('/p/', 1)")
            conn.commit()
            conn.close()
            with patch(f'{ROUTES}.get_model_state', return_value='ready'):
                for client in db.client():
                    resp = client.get("/status", headers=HEADERS)
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["model_state"], "ready")
            self.assertEqual(len(body["folders"]), 1)
            self.assertEqual(body["folders"][0]["path"], "/p/")

    def test_status_requires_token(self):
        db = _SqliteFixture()
        with db:
            for client in db.client():
                resp = client.get("/status")
            self.assertEqual(resp.status_code, 401)

    def test_status_restores_model_download_progress(self):
        progress = {"state": "downloading", "downloaded_bytes": 50, "total_bytes": 100}
        with (
            _SqliteFixture() as db,
            patch(f'{ROUTES}.get_model_state', return_value='loading'),
            patch(f'{ROUTES}.get_download_progress', return_value=progress),
        ):
            for client in db.client():
                resp = client.get("/status", headers=HEADERS)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json()["model_download"], progress)


class TestBrowseRoute(unittest.TestCase):
    def _seed(self, db):
        self.root = Path(db._tmp.name) / "photos"
        self.root.mkdir()
        (self.root / "sub" / "deep").mkdir(parents=True)
        (self.root / "empty").mkdir()
        self.root_path = self.root.as_posix() + "/"
        conn = db.connect()
        folder_id = conn.execute(
            "INSERT INTO folders (path, status) VALUES (?, 2)", (self.root_path,),
        ).lastrowid
        for path in ("a.jpg", "a.jpg/", "notes.txt", "sub/deep.jpg"):
            conn.execute(
                "INSERT INTO files (path, folder_id, status) VALUES (?, ?, 1)",
                (self.root_path + path, folder_id),
            )
        conn.commit()
        conn.close()
        return folder_id

    def test_browse_returns_subfolders_and_direct_image_files(self):
        db = _SqliteFixture()
        with db:
            folder_id = self._seed(db)
            for client in db.client():
                resp = client.get("/browse", params={"folder_id": folder_id}, headers=HEADERS)
            self.assertEqual(resp.status_code, 200)
            body = resp.json()
            self.assertEqual(body["folder"]["path"], self.root_path)
            self.assertEqual([f["path"] for f in body["subfolders"]], [
                self.root_path + "empty/", self.root_path + "sub/",
            ])
            self.assertTrue(all(f["id"] == str(folder_id) for f in body["subfolders"]))
            self.assertEqual([f["path"] for f in body["files"]], [self.root_path + "a.jpg"])
            with db.connect() as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM folders").fetchone()[0], 1)

    def test_browse_nested_directory_uses_registered_root_for_files(self):
        with _SqliteFixture() as db:
            folder_id = self._seed(db)
            for client in db.client():
                resp = client.get("/browse", params={
                    "folder_id": folder_id, "path": self.root_path + "sub/",
                }, headers=HEADERS)
            self.assertEqual(resp.status_code, 200)
            self.assertEqual([f["path"] for f in resp.json()["subfolders"]], [self.root_path + "sub/deep/"])
            self.assertEqual([f["path"] for f in resp.json()["files"]], [self.root_path + "sub/deep.jpg"])

    def test_browse_rejects_paths_outside_root(self):
        with _SqliteFixture() as db:
            folder_id = self._seed(db)
            sibling = self.root.with_name("photos-other")
            sibling.mkdir()
            for client in db.client():
                for path in (str(sibling), self.root_path + "../", self.root_path + "../photos-other/"):
                    with self.subTest(path=path):
                        resp = client.get("/browse", params={"folder_id": folder_id, "path": path}, headers=HEADERS)
                        self.assertEqual(resp.status_code, 400)

    @unittest.skipIf(sys.platform == "win32", "symlink creation requires extra Windows permissions")
    def test_browse_hides_and_rejects_symlinks_outside_root(self):
        with _SqliteFixture() as db:
            folder_id = self._seed(db)
            link = self.root / "outside"
            link.symlink_to(Path(db._tmp.name), target_is_directory=True)
            for client in db.client():
                resp = client.get("/browse", params={"folder_id": folder_id}, headers=HEADERS)
                self.assertNotIn(link.as_posix() + "/", [f["path"] for f in resp.json()["subfolders"]])
                resp = client.get("/browse", params={"folder_id": folder_id, "path": str(link)}, headers=HEADERS)
                self.assertEqual(resp.status_code, 400)

    def test_browse_missing_directory_is_404(self):
        with _SqliteFixture() as db:
            folder_id = self._seed(db)
            for client in db.client():
                resp = client.get("/browse", params={
                    "folder_id": folder_id, "path": self.root_path + "gone/",
                }, headers=HEADERS)
            self.assertEqual(resp.status_code, 404)

    def test_browse_missing_folder_is_404(self):
        db = _SqliteFixture()
        with db:
            for client in db.client():
                resp = client.get("/browse", params={"folder_id": 999}, headers=HEADERS)
            self.assertEqual(resp.status_code, 404)


if __name__ == "__main__":
    unittest.main()
