"""
Purpose: Verify read-only feature discovery against the desktop HTTP application.
Author: GPT-6 (Codex)
Created: 2026-12-06
"""
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from fastapi.testclient import TestClient

from instant_sharing.contracts import FEATURES_PATH, FEATURE_MOBILE_TO_PC_FILE_UPLOAD
from instant_sharing.delivery import InstantShareDeliveryService
from instant_sharing.https_bootstrap import _Deps, _build_app
from instant_sharing.orchestrator import InstantShareReceiverOrchestrator
from instant_sharing.session import InstantShareSessionRegistry
from instant_sharing.transfer_server import TransferHandler
from instant_sharing.trust_server import TrustSessionRegistry


class TestInstantShareFeatures(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.sessions = InstantShareSessionRegistry()
        self.trusts = TrustSessionRegistry()
        delivery = InstantShareDeliveryService(downloads_dir=Path(self.directory.name))
        self.pin_requests = []
        self.deps = _Deps(
            session_registry=self.sessions,
            trust_session_registry=self.trusts,
            transfer_handler=TransferHandler(session_registry=self.sessions, delivery_service=delivery),
            orchestrator=InstantShareReceiverOrchestrator(
                session_registry=self.sessions, delivery_service=delivery, trust_session_registry=self.trusts
            ),
            transfer_available=lambda: True,
            pin_display_callback=lambda *args: self.pin_requests.append(args),
        )
        self.client = TestClient(_build_app(self.deps))
        self.addCleanup(self.client.close)

    def query(self, *features):
        return self.client.get(FEATURES_PATH, params=[("feature", name) for name in features])

    def test_known_feature_is_strict_true_without_authentication(self):
        response = self.query(FEATURE_MOBILE_TO_PC_FILE_UPLOAD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"features": {FEATURE_MOBILE_TO_PC_FILE_UPLOAD: True}})
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_unknown_feature_is_strict_false(self):
        self.assertEqual(self.query("future.feature").json(), {"features": {"future.feature": False}})

    def test_multiple_and_duplicate_features(self):
        self.assertEqual(
            self.query(FEATURE_MOBILE_TO_PC_FILE_UPLOAD, "future.feature", FEATURE_MOBILE_TO_PC_FILE_UPLOAD).json(),
            {"features": {FEATURE_MOBILE_TO_PC_FILE_UPLOAD: True, "future.feature": False}},
        )

    def test_empty_query_returns_empty_map(self):
        self.assertEqual(self.query().json(), {"features": {}})

    def test_missing_transfer_dependencies_do_not_advertise_support(self):
        for dependency in ("transfer_handler", "session_registry", "trust_session_registry", "orchestrator",
                           "transfer_available"):
            with self.subTest(dependency=dependency):
                original = getattr(self.deps, dependency)
                setattr(self.deps, dependency, None)
                self.assertIs(self.query(FEATURE_MOBILE_TO_PC_FILE_UPLOAD).json()["features"]
                              [FEATURE_MOBILE_TO_PC_FILE_UPLOAD], False)
                setattr(self.deps, dependency, original)

    def test_stopped_transfer_server_does_not_advertise_support(self):
        self.deps.transfer_available = lambda: False
        self.assertIs(self.query(FEATURE_MOBILE_TO_PC_FILE_UPLOAD).json()["features"]
                      [FEATURE_MOBILE_TO_PC_FILE_UPLOAD], False)

    def test_feature_response_tracks_transfer_server_stop_and_restart(self):
        for available in (True, False, True):
            with self.subTest(available=available):
                self.deps.transfer_available = lambda: available
                response = self.query(FEATURE_MOBILE_TO_PC_FILE_UPLOAD)
                self.assertEqual(response.status_code, 200)
                self.assertIs(response.json()["features"][FEATURE_MOBILE_TO_PC_FILE_UPLOAD], available)
                self.assertEqual(response.headers["cache-control"], "no-store")

    def test_queries_do_not_create_trust_or_transfer_sessions_or_pin_requests(self):
        for _ in range(2):
            self.query(FEATURE_MOBILE_TO_PC_FILE_UPLOAD, "future.feature")
        self.assertEqual(self.sessions.get_active_sessions(), [])
        self.assertEqual(self.trusts._sessions, {})
        self.assertEqual(self.pin_requests, [])
        self.assertEqual(list(Path(self.directory.name).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
