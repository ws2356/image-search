"""Tests for build-injected desktop app data paths."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pc_common.model.dts_fs as dts_fs
from pc_common.build_flavor import DesktopApp
from pc_common.model.dts_fs import get_app_data_path, get_app_private_name


class TestDtsFs(unittest.TestCase):
    def setUp(self) -> None:
        self._original_data_path_values = {
            key: os.environ.get(key)
            for key in ("BM_DATA_PATH_DTImageSearch", "BM_DATA_PATH_SnapGet")
        }
        for key in self._original_data_path_values:
            os.environ.pop(key, None)

    def tearDown(self) -> None:
        for key, value in self._original_data_path_values.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    def test_ausearch_preserves_legacy_private_name(self) -> None:
        with patch.object(dts_fs, "get_desktop_app", return_value=DesktopApp.AU_SEARCH), patch.object(
            dts_fs, "get_build_type", return_value="prod"
        ):
            self.assertEqual(get_app_private_name(), "DTImageSearch")

    def test_snapget_uses_isolated_private_name(self) -> None:
        with patch.object(dts_fs, "get_desktop_app", return_value=DesktopApp.SNAP_GET), patch.object(
            dts_fs, "get_build_type", return_value="dev"
        ):
            self.assertEqual(get_app_private_name(), "SnapGet-dev")

    def test_ausearch_uses_existing_data_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(dts_fs, "get_app_data_base_path", return_value=Path(temp_dir)):
                data_path = get_app_data_path()

        self.assertEqual(data_path, Path(temp_dir) / "DTImageSearch")

    def test_snapget_uses_isolated_data_directory(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            with patch.object(dts_fs, "get_desktop_app", return_value=DesktopApp.SNAP_GET), patch.object(
                dts_fs, "get_app_data_base_path", return_value=Path(temp_dir)
            ):
                data_path = get_app_data_path()

        self.assertEqual(data_path, Path(temp_dir) / "SnapGet")

    def test_env_cache_allows_child_process_sharing(self) -> None:
        os.environ["BM_DATA_PATH_DTImageSearch"] = "/cached/for/child"

        self.assertEqual(get_app_data_path(), Path("/cached/for/child"))


class TestLegacyDataPathCompatibility(unittest.TestCase):
    """Pin the existing platform paths without installing the retired toolkit."""

    def test_platform_bases_keep_existing_data_locations(self) -> None:
        home = Path.home()
        cases = [
            ("darwin", {}, home / "Library" / "Application Support"),
            ("win32", {"LOCALAPPDATA": "C:/Users/example/AppData/Local"}, Path("C:/Users/example/AppData/Local")),
            ("linux", {"XDG_DATA_HOME": "/tmp/custom-app-data"}, Path("/tmp/custom-app-data")),
            ("linux", {"XDG_DATA_HOME": ""}, home / ".local" / "share"),
        ]
        for platform, environment, expected in cases:
            with self.subTest(platform=platform, environment=environment), \
                 patch.object(dts_fs.sys, "platform", platform), patch.dict(os.environ, environment):
                self.assertEqual(dts_fs.get_app_data_os_base_path(), expected)

    def test_production_base_keeps_legacy_org_and_app_segments(self) -> None:
        with patch.object(dts_fs, "get_app_data_os_base_path", return_value=Path("/existing")), \
             patch.object(dts_fs, "get_build_type", return_value="prod"):
            self.assertEqual(dts_fs.get_app_data_base_path(), Path("/existing/net.boldman/imagesearch"))

    def test_dev_build_uses_dev_segments(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir, patch.object(
            dts_fs, "get_app_data_os_base_path", return_value=Path(temp_dir)
        ), patch.object(dts_fs, "get_build_type", return_value="dev"):
            self.assertEqual(get_app_data_path(), Path(temp_dir) / "net.boldman" / "imagesearch-dev" / "DTImageSearch-dev")


if __name__ == "__main__":
    unittest.main()
