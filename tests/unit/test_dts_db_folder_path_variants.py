import os
from pathlib import Path
import tempfile
import sqlite3
import unittest
import uuid
from unittest.mock import patch

from dt_image_search.bm_context import BMContext
from pc_common.model.dts_fs import get_app_private_name
from dt_image_search.model.dts_db import (
    create_db_conn,
    delete_folders,
    get_folder_by_path,
    get_subfolders,
    insert_folder,
    get_folder_by_id,
    get_all_folders,
    match_parent_folder,
    update_folder_status,
)
from dt_image_search.tools.dts_util import normalized_folder_path


class TestDtsDbFolderPathVariants(unittest.TestCase):
    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp_dir.cleanup)

        self._ctx = BMContext(
            version=1,
            subfolder=f"dts-db-path-variants-{uuid.uuid4().hex}",
            model_name="test-model",
            pretrained_model="test-pretrained",
            offline_mode=True,
            model_file_info_url="https://example.invalid/model.json",
        )
        self._data_path_key = f"BM_DATA_PATH_{get_app_private_name()}"
        os.environ[self._data_path_key] = self._temp_dir.name
        self.addCleanup(os.environ.pop, self._data_path_key, None)

    def test_folder_update_time_is_persisted_and_returned_by_all_lookup_paths(self):
        with create_db_conn() as conn:
            folder = insert_folder(conn, "/photos/")
            self.assertIsNotNone(folder.updated_at)
            conn.execute("UPDATE folders SET updated_at = '2000-01-01 00:00:00' WHERE id = ?", (folder.id,))
            conn.commit()
            update_folder_status(conn, folder.id, 2)
            updated = get_folder_by_id(conn, folder.id)
            self.assertGreater(updated.updated_at, "2000-01-01 00:00:00")
            for result in [
                get_folder_by_path(conn, "/photos/"),
                get_all_folders(conn)[0],
                get_subfolders(conn, "/")[0],
                get_subfolders(conn, "/photos/")[0],
                match_parent_folder(conn, "/photos/trip/"),
            ]:
                self.assertEqual(result.updated_at, updated.updated_at)
        with create_db_conn() as conn:
            self.assertEqual(get_folder_by_id(conn, folder.id).updated_at, updated.updated_at)

    def test_existing_database_preserves_folders_without_inventing_update_times(self):
        db_path = Path(self._temp_dir.name) / "app_data.sqlite"
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "CREATE TABLE folders (id INTEGER PRIMARY KEY, path TEXT UNIQUE, status INTEGER, added_at TEXT)"
            )
            conn.execute("INSERT INTO folders VALUES (1, '/old/', 2, '2020-01-01 00:00:00')")
        with patch('pc_common.model.dts_fs.get_app_data_path', return_value=Path(self._temp_dir.name)):
            with create_db_conn() as conn:
                folder = get_folder_by_id(conn, 1)
                self.assertEqual(folder.path, "/old/")
                self.assertIsNone(folder.updated_at)
                self.assertEqual(folder.added_at, "2020-01-01 00:00:00")
                self.assertIsNotNone(insert_folder(conn, "/new/").updated_at)
                update_folder_status(conn, 1, 2)
                self.assertIsNotNone(get_folder_by_id(conn, 1).updated_at)
            with create_db_conn() as conn:
                self.assertIsNotNone(get_folder_by_id(conn, 1).updated_at)

    def test_get_subfolders_includes_root_when_stored_without_trailing_slash(self):
        root_folder = (Path(self._temp_dir.name) / "Mobile Backup").resolve()
        child_folder = (root_folder / "nested").resolve()
        child_folder.mkdir(parents=True, exist_ok=True)

        with create_db_conn() as conn:
            insert_folder(conn, root_folder.as_posix())
            insert_folder(conn, child_folder.as_posix())

            folders = get_subfolders(conn, normalized_folder_path(root_folder.as_posix()))

        folder_paths = {folder.path for folder in folders}
        self.assertIn(root_folder.as_posix(), folder_paths)
        self.assertIn(child_folder.as_posix(), folder_paths)

    def test_delete_folders_removes_rows_with_and_without_trailing_slash(self):
        root_folder = (Path(self._temp_dir.name) / "Mobile Backup Delete").resolve()
        root_folder.mkdir(parents=True, exist_ok=True)

        with create_db_conn() as conn:
            insert_folder(conn, root_folder.as_posix())

            delete_folders(conn, [normalized_folder_path(root_folder.as_posix())])

            self.assertIsNone(get_folder_by_path(conn, root_folder.as_posix()))


if __name__ == "__main__":
    unittest.main()
