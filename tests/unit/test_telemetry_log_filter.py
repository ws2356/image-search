"""Prevent failed telemetry exports from feeding their own upload queue.

Author: Codex (GPT-6)
Created: 2026-11-28
"""
import logging
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from opentelemetry.context import (
    _SUPPRESS_INSTRUMENTATION_KEY,
    attach,
    detach,
    set_value,
)
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from requests.exceptions import SSLError

from pc_common.telemetry import telemetry_client


class TestOtelLogFilter(unittest.TestCase):
    def setUp(self):
        self.log_filter = telemetry_client.OtelLogFilter()

    def test_sdk_diagnostics_are_excluded_outside_exports(self):
        for logger_name in (
            "opentelemetry",
            "opentelemetry.sdk._shared_internal",
            "opentelemetry.exporter.otlp.proto.http._log_exporter",
            "opentelemetry.sdk.metrics._internal.export",
        ):
            with self.subTest(logger_name=logger_name):
                record = logging.makeLogRecord({"name": logger_name})
                self.assertFalse(self.log_filter.filter(record))

    def test_business_and_transport_logs_are_kept_outside_exports(self):
        for logger_name in ("imagesearch_server", "urllib3.connectionpool", "opentelemetry_app"):
            with self.subTest(logger_name=logger_name):
                record = logging.makeLogRecord({"name": logger_name})
                self.assertTrue(self.log_filter.filter(record))

    def test_export_context_excludes_transport_logs_and_resets(self):
        record = logging.makeLogRecord({"name": "urllib3.connectionpool"})
        token = attach(set_value(_SUPPRESS_INSTRUMENTATION_KEY, True))
        try:
            self.assertFalse(self.log_filter.filter(record))
        finally:
            detach(token)
        self.assertTrue(self.log_filter.filter(record))


class TestFailedLogExport(unittest.TestCase):
    def test_flush_and_shutdown_keep_diagnostics_local_without_reexporting(self):
        for operation in ("force_flush", "shutdown"):
            with self.subTest(operation=operation):
                self._check_failed_export(operation)

    def _check_failed_export(self, operation):
        requests_sent = []

        def fail_request(**kwargs):
            requests_sent.append(kwargs)
            logging.getLogger("telemetry_transport").warning("Transport certificate failure")
            if len(requests_sent) <= 6:
                raise SSLError("certificate verify failed")
            return SimpleNamespace(ok=True)

        provider = LoggerProvider(shutdown_on_exit=False)
        exporter = OTLPLogExporter(endpoint="https://telemetry.invalid/v1/logs")
        provider.add_log_record_processor(BatchLogRecordProcessor(
            exporter,
            schedule_delay_millis=60_000,
            max_export_batch_size=128 * 1024,
            max_queue_size=1024 * 1024,
        ))
        root = logging.getLogger()
        with tempfile.TemporaryDirectory() as directory:
            log_path = Path(directory) / "app.log"
            local_handler = logging.FileHandler(log_path, encoding="utf-8")
            with (
                patch.object(root, "handlers", []),
                patch.object(root, "level", logging.INFO),
                patch.object(telemetry_client, "_initialized", True),
                patch.object(telemetry_client, "_logger", None),
                patch.object(telemetry_client, "_logger_provider", provider, create=True),
                patch.object(telemetry_client, "_log_handlers", [local_handler]),
                patch.object(telemetry_client, "_log_level", logging.INFO),
                patch.object(telemetry_client, "_service_name", "test_failed_export"),
                patch.dict(os.environ, {"IS_TESTING": "false"}),
                patch.object(exporter._session, "post", side_effect=fail_request),
            ):
                try:
                    telemetry_client.log("info", message="One business event")
                    getattr(provider, operation)()
                finally:
                    provider.shutdown()
                    local_handler.close()
            local_logs = log_path.read_text(encoding="utf-8")

        self.assertEqual(len(requests_sent), 2)
        self.assertIn("One business event", local_logs)
        self.assertEqual(local_logs.count("Exception while exporting Log."), 1)
        self.assertEqual(local_logs.count("Transport certificate failure"), 2)


if __name__ == "__main__":
    unittest.main()
