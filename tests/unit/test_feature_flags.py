import os
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from unittest.mock import call
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "../..")))

from pc_common.model import feature_flags


class _FakeResponse:
    def __init__(self, payload: bytes, status: int = 200):
        self._payload = payload
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self._payload


class TestFeatureFlags(unittest.TestCase):
    def test_initialize_uses_config_default_before_remote_refresh(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value=None),
            patch.object(feature_flags, "is_mobile_folder_feature_enabled", return_value=True),
            patch.object(store, "refresh_async") as refresh_async_mock,
        ):
            store.initialize()
            self.assertTrue(store.is_mobile_folder_enabled())

        refresh_async_mock.assert_called_once()

    def test_refresh_worker_updates_mobile_folder_flag_from_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_fetch_feature_flags_payload", return_value={"mobile_folder": {"enabled": True}}),
            patch.object(feature_flags, "_save_cached_feature_flags_payload"),
        ):
            store._refresh_worker()

        self.assertTrue(store.is_mobile_folder_enabled())

    def test_refresh_worker_keeps_existing_value_when_remote_payload_missing_flag(self):
        store = feature_flags._FeatureFlagStore()
        with patch.object(feature_flags, "is_mobile_folder_feature_enabled", return_value=True), patch.object(
            store, "refresh_async"
        ):
            store.initialize()
            self.assertTrue(store.is_mobile_folder_enabled())

        with patch.object(feature_flags, "_fetch_feature_flags_payload", return_value={"other_feature": {"enabled": False}}):
            store._refresh_worker()

        self.assertTrue(store.is_mobile_folder_enabled())

    def test_is_mobile_folder_enabled_prefers_cached_remote_payload_over_config(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value={"mobile_folder": {"enabled": False}}),
            patch.object(feature_flags, "is_mobile_folder_feature_enabled", return_value=True) as config_mock,
        ):
            self.assertFalse(store.is_mobile_folder_enabled())

        config_mock.assert_not_called()

    def test_is_mobile_folder_enabled_falls_back_to_config_when_cached_payload_missing_flag(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value={"other_feature": {"enabled": False}}),
            patch.object(feature_flags, "is_mobile_folder_feature_enabled", return_value=True) as config_mock,
        ):
            self.assertTrue(store.is_mobile_folder_enabled())

        config_mock.assert_called_once()

    def test_refresh_worker_saves_remote_payload_cache(self):
        payload = {"mobile_folder": {"enabled": True}, "other_feature": {"enabled": False}}
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_fetch_feature_flags_payload", return_value=payload),
            patch.object(feature_flags, "_save_cached_feature_flags_payload") as save_payload_mock,
        ):
            store._refresh_worker()

        save_payload_mock.assert_called_once_with(payload)

    def test_refresh_worker_logs_fallback_message_when_remote_refresh_fails(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_fetch_feature_flags_payload", side_effect=RuntimeError("network unavailable")),
            patch.object(feature_flags, "_log_feature_flags") as log_mock,
        ):
            store._refresh_worker()

        log_mock.assert_called_once()
        self.assertEqual(log_mock.call_args.args[0], "warning")
        self.assertIn("Continuing with cached remote flags when available; otherwise local defaults.", log_mock.call_args.args[1])

    def test_refresh_worker_clears_refresh_thread_after_failure(self):
        store = feature_flags._FeatureFlagStore()
        store.refresh_thread = object()
        with (
            patch.object(feature_flags, "_fetch_feature_flags_payload", side_effect=RuntimeError("request failed")),
            patch.object(feature_flags, "_log_feature_flags"),
        ):
            store._refresh_worker()

        self.assertIsNone(store.refresh_thread)

    def test_cached_payload_roundtrip_uses_json_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "feature_flags_remote_cache.json"
            payload = {"mobile_folder": {"enabled": True}}
            with patch.object(feature_flags, "_feature_flags_cache_path", return_value=cache_path):
                feature_flags._save_cached_feature_flags_payload(payload)
                loaded_payload = feature_flags._load_cached_feature_flags_payload()

        self.assertEqual(loaded_payload, payload)

    def test_load_cached_payload_returns_none_for_invalid_json(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            cache_path = Path(temp_dir) / "feature_flags_remote_cache.json"
            cache_path.write_text("{invalid json", encoding="utf-8")
            with patch.object(feature_flags, "_feature_flags_cache_path", return_value=cache_path):
                loaded_payload = feature_flags._load_cached_feature_flags_payload()

        self.assertIsNone(loaded_payload)

    def test_extract_mobile_folder_enabled_supports_bool_and_string_values(self):
        self.assertTrue(feature_flags._extract_mobile_folder_enabled({"mobile_folder": {"enabled": True}}))
        self.assertTrue(feature_flags._extract_mobile_folder_enabled({"mobile_folder": {"enabled": "true"}}))
        self.assertFalse(feature_flags._extract_mobile_folder_enabled({"mobile_folder": {"enabled": "false"}}))

    def test_extract_encryption_enabled_supports_bool_and_string_values(self):
        self.assertTrue(feature_flags._extract_encryption_enabled({"encryption": {"enabled": True}}))
        self.assertTrue(feature_flags._extract_encryption_enabled({"encryption": {"enabled": "true"}}))
        self.assertFalse(feature_flags._extract_encryption_enabled({"encryption": {"enabled": "false"}}))
        self.assertIsNone(feature_flags._extract_encryption_enabled({"other_flag": {"enabled": True}}))

    def test_extract_strict_security_enabled_supports_bool_and_string_values(self):
        self.assertTrue(feature_flags._extract_strict_security_enabled({"strict_security": {"enabled": True}}))
        self.assertTrue(feature_flags._extract_strict_security_enabled({"strict_security": {"enabled": "true"}}))
        self.assertFalse(feature_flags._extract_strict_security_enabled({"strict_security": {"enabled": "false"}}))
        self.assertIsNone(feature_flags._extract_strict_security_enabled({"other_flag": {"enabled": True}}))

    def test_extract_instant_share_enabled_supports_bool_and_string_values(self):
        self.assertTrue(feature_flags._extract_instant_share_enabled({"instant_share": {"enabled": True}}))
        self.assertTrue(feature_flags._extract_instant_share_enabled({"instant_share": {"enabled": "true"}}))
        self.assertFalse(feature_flags._extract_instant_share_enabled({"instant_share": {"enabled": "false"}}))
        self.assertIsNone(feature_flags._extract_instant_share_enabled({"other_flag": {"enabled": True}}))

    def test_is_encryption_enabled_falls_back_to_config_when_no_cache(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value=None),
            patch.object(feature_flags, "is_encryption_feature_enabled", return_value=True),
        ):
            self.assertTrue(store.is_encryption_enabled())

    def test_is_encryption_enabled_prefers_cached_remote_payload_over_config(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value={"encryption": {"enabled": False}}),
            patch.object(feature_flags, "is_encryption_feature_enabled", return_value=True) as config_mock,
        ):
            self.assertFalse(store.is_encryption_enabled())

        config_mock.assert_not_called()

    def test_refresh_worker_updates_encryption_flag_from_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(
                feature_flags,
                "_fetch_feature_flags_payload",
                return_value={"mobile_folder": {"enabled": True}, "encryption": {"enabled": False}},
            ),
            patch.object(feature_flags, "_save_cached_feature_flags_payload"),
        ):
            store._refresh_worker()

        self.assertFalse(store.is_encryption_enabled())
        payload = {"desktop": {"telemetry": {"root_trace_sample_rate": 0.25}}}
        self.assertEqual(feature_flags._extract_desktop_root_trace_sample_rate(payload), 0.25)
        self.assertIsNone(feature_flags._extract_desktop_root_trace_sample_rate({"desktop": {"root_trace_sample_rate": 0.25}}))
        self.assertIsNone(feature_flags._extract_desktop_root_trace_sample_rate({"desktop_root_trace_sample_rate": 0.25}))

    def test_is_strict_security_enabled_falls_back_to_config_when_no_cache(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value=None),
            patch.object(feature_flags, "is_strict_security_feature_enabled", return_value=True),
        ):
            self.assertTrue(store.is_strict_security_enabled())

    def test_is_strict_security_enabled_prefers_cached_remote_payload_over_config(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value={"strict_security": {"enabled": True}}),
            patch.object(feature_flags, "is_strict_security_feature_enabled", return_value=False) as config_mock,
        ):
            self.assertTrue(store.is_strict_security_enabled())

        config_mock.assert_not_called()

    def test_refresh_worker_updates_strict_security_flag_from_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(
                feature_flags,
                "_fetch_feature_flags_payload",
                return_value={"mobile_folder": {"enabled": True}, "strict_security": {"enabled": True}},
            ),
            patch.object(feature_flags, "_save_cached_feature_flags_payload"),
        ):
            store._refresh_worker()

        self.assertTrue(store.is_strict_security_enabled())

    def test_refresh_worker_updates_strict_security_without_mobile_folder_flag(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(
                feature_flags,
                "_fetch_feature_flags_payload",
                return_value={"strict_security": {"enabled": True}},
            ),
            patch.object(feature_flags, "_save_cached_feature_flags_payload"),
        ):
            store._refresh_worker()

        self.assertTrue(store.is_strict_security_enabled())

    def test_is_instant_share_enabled_defaults_to_disabled(self):
        store = feature_flags._FeatureFlagStore()
        with patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value=None), patch.object(
            feature_flags, "is_instant_share_feature_enabled", return_value=False
        ):
            self.assertFalse(store.is_instant_share_enabled())

    def test_is_instant_share_enabled_prefers_cached_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value={"instant_share": {"enabled": True}}),
            patch.object(feature_flags, "is_instant_share_feature_enabled", return_value=False) as config_mock,
        ):
            self.assertTrue(store.is_instant_share_enabled())

        config_mock.assert_not_called()

    def test_refresh_worker_updates_instant_share_flag_from_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        with (
            patch.object(
                feature_flags,
                "_fetch_feature_flags_payload",
                return_value={"instant_share": {"enabled": True}},
            ),
            patch.object(feature_flags, "_save_cached_feature_flags_payload"),
        ):
            store._refresh_worker()

        self.assertTrue(store.is_instant_share_enabled())

    def test_extract_desktop_root_trace_sample_rate_clamps_values(self):
        self.assertEqual(
            feature_flags._extract_desktop_root_trace_sample_rate(
                {"desktop": {"telemetry": {"root_trace_sample_rate": 1.5}}}
            ),
            1.0,
        )
        self.assertEqual(
            feature_flags._extract_desktop_root_trace_sample_rate(
                {"desktop": {"telemetry": {"root_trace_sample_rate": -0.5}}}
            ),
            0.0,
        )

    def test_desktop_root_trace_sample_rate_defaults_to_ten_percent(self):
        store = feature_flags._FeatureFlagStore()
        with patch.object(feature_flags, "_load_cached_feature_flags_payload", return_value=None):
            self.assertEqual(store.desktop_root_trace_sample_rate(), 0.1)

    def test_extract_version_flag_supports_expected_format(self):
        payload = {"version": {"min": "2.3.4", "required": True}}
        self.assertEqual(
            feature_flags._extract_version_flag(payload),
            feature_flags.DesktopVersionFlag(min_version="2.3.4", required=True),
        )

    def test_extract_version_flag_returns_none_for_invalid_payload(self):
        self.assertIsNone(feature_flags._extract_version_flag({"version": {"min": "beta", "required": True}}))
        self.assertIsNone(feature_flags._extract_version_flag({"version": {"min": "2.3.4"}}))
        self.assertIsNone(feature_flags._extract_version_flag({"other_feature": {"enabled": True}}))

    def test_version_update_requirement_returns_none_when_current_version_meets_minimum(self):
        with patch.object(
            feature_flags,
            "get_version_feature_flag",
            return_value=feature_flags.DesktopVersionFlag(min_version="2.3.4", required=True),
        ):
            self.assertIsNone(feature_flags.get_version_update_requirement("2.3.4"))
            self.assertIsNone(feature_flags.get_version_update_requirement("2.4"))

    def test_version_update_requirement_returns_flag_when_current_version_is_older(self):
        version_flag = feature_flags.DesktopVersionFlag(min_version="2.3.4", required=False)
        with patch.object(feature_flags, "get_version_feature_flag", return_value=version_flag):
            self.assertEqual(feature_flags.get_version_update_requirement("2.3"), version_flag)

    def test_version_flag_prefers_cached_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        with patch.object(
            feature_flags,
            "_load_cached_feature_flags_payload",
            return_value={"version": {"min": "2.3.4", "required": False}},
        ):
            self.assertEqual(
                store.version_flag(),
                feature_flags.DesktopVersionFlag(min_version="2.3.4", required=False),
            )

    def test_refresh_worker_updates_version_flag_from_remote_payload(self):
        store = feature_flags._FeatureFlagStore()
        payload = {
            "mobile_folder": {"enabled": True},
            "version": {"min": "2.3.4", "required": True},
        }
        with (
            patch.object(feature_flags, "_fetch_feature_flags_payload", return_value=payload),
            patch.object(feature_flags, "_save_cached_feature_flags_payload"),
        ):
            store._refresh_worker()

        self.assertEqual(
            store.version_flag(),
            feature_flags.DesktopVersionFlag(min_version="2.3.4", required=True),
        )

    def test_fetch_feature_flags_uses_a_verified_default_context(self):
        success_response = _FakeResponse(b'{"mobile_folder": {"enabled": true}}')
        with patch.object(feature_flags, "urlopen", return_value=success_response) as urlopen_mock:
            feature_flags._fetch_feature_flags_payload()

        ssl_context = urlopen_mock.call_args.kwargs["context"]
        self.assertTrue(ssl_context.check_hostname)
        self.assertEqual(ssl_context.verify_mode, ssl.CERT_REQUIRED)

    def test_fetch_feature_flags_reports_an_invalid_ca_bundle(self):
        with patch.object(feature_flags.ssl, "create_default_context", side_effect=OSError("invalid CA bundle")):
            with self.assertRaisesRegex(RuntimeError, "Feature flag TLS setup failed"):
                feature_flags._fetch_feature_flags_payload()

    def test_fetch_feature_flags_retries_temporary_url_errors(self):
        success_response = _FakeResponse(b'{"mobile_folder": {"enabled": true}}')
        with (
            patch.object(
                feature_flags,
                "urlopen",
                side_effect=[URLError("timed out"), URLError("timed out"), success_response],
            ) as urlopen_mock,
            patch.object(feature_flags, "_sleep_before_retry") as sleep_before_retry_mock,
        ):
            payload = feature_flags._fetch_feature_flags_payload()

        self.assertEqual(payload, {"mobile_folder": {"enabled": True}})
        self.assertEqual(urlopen_mock.call_count, 3)
        self.assertEqual(sleep_before_retry_mock.call_count, 2)

    def test_fetch_feature_flags_retries_file_not_found_url_errors(self):
        success_response = _FakeResponse(b'{"mobile_folder": {"enabled": true}}')
        with (
            patch.object(
                feature_flags,
                "urlopen",
                side_effect=[URLError(FileNotFoundError(2, "No such file or directory")), success_response],
            ) as urlopen_mock,
            patch.object(feature_flags, "_sleep_before_retry") as sleep_before_retry_mock,
        ):
            payload = feature_flags._fetch_feature_flags_payload()

        self.assertEqual(payload, {"mobile_folder": {"enabled": True}})
        self.assertEqual(urlopen_mock.call_count, 2)
        self.assertEqual(sleep_before_retry_mock.call_count, 1)

    def test_fetch_feature_flags_does_not_retry_non_temporary_url_errors(self):
        with (
            patch.object(feature_flags, "urlopen", side_effect=URLError("certificate verify failed")) as urlopen_mock,
            patch.object(feature_flags, "_sleep_before_retry") as sleep_before_retry_mock,
        ):
            with self.assertRaises(RuntimeError):
                feature_flags._fetch_feature_flags_payload()

        self.assertEqual(urlopen_mock.call_count, 1)
        sleep_before_retry_mock.assert_not_called()

    def test_fetch_feature_flags_does_not_retry_http_errors(self):
        with (
            patch.object(
                feature_flags,
                "urlopen",
                side_effect=[
                    HTTPError(feature_flags._FEATURE_FLAGS_ENDPOINT, 503, "service unavailable", None, None),
                    _FakeResponse(b'{"mobile_folder": {"enabled": false}}'),
                ],
            ) as urlopen_mock,
            patch.object(feature_flags, "_sleep_before_retry") as sleep_before_retry_mock,
        ):
            with self.assertRaises(RuntimeError):
                feature_flags._fetch_feature_flags_payload()

        self.assertEqual(urlopen_mock.call_count, 1)
        sleep_before_retry_mock.assert_not_called()

    def test_fetch_feature_flags_retries_up_to_three_times_for_temporary_network_errors(self):
        with (
            patch.object(
                feature_flags,
                "urlopen",
                side_effect=[URLError("timed out"), URLError("timed out"), URLError("timed out"), URLError("timed out")],
            ) as urlopen_mock,
            patch.object(feature_flags, "_sleep_before_retry") as sleep_before_retry_mock,
        ):
            with self.assertRaises(RuntimeError):
                feature_flags._fetch_feature_flags_payload()

        self.assertEqual(urlopen_mock.call_count, 4)
        self.assertEqual(sleep_before_retry_mock.call_count, 3)
        sleep_before_retry_mock.assert_has_calls(
            [
                call(retry_attempt=1, reason="network_timed out"),
                call(retry_attempt=2, reason="network_timed out"),
                call(retry_attempt=3, reason="network_timed out"),
            ]
        )


if __name__ == "__main__":
    unittest.main()
