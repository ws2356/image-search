"""Protect staged content, publication, and temporary clipboard file lifetimes.

Author: Codex (GPT-5)
Created: 2026-12-23
"""
import io
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from instant_sharing.qr_trigger_handler import QRTriggerHandler
from instant_sharing.share_source import ShareSourceService
from pc_common.clipboard_reader import ClipboardContent
from pc_common.telemetry.telemetry_client import init_telemetry


class TestShareSourceService(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        init_telemetry(
            device_id="test", session_id="test", revision="", log_level=50,
            root_trace_sample_rate=0, service_name="snapget-home-tests", log_handlers=[],
        )

    def setUp(self):
        self.content = ClipboardContent("text/plain", text="original")
        self.service = ShareSourceService(clipboard_reader=lambda: self.content)
        self.created = []
        self.handler = QRTriggerHandler(on_stash_created=self.created.append)
        self.addCleanup(self.service.close)
        self.addCleanup(lambda: [self.handler.cancel_stash(stash.stash_id) for stash in self.created])

    def test_clipboard_is_snapshotted_before_confirmation(self):
        self.service.prepare_clipboard()
        self.content = ClipboardContent("text/plain", text="changed")
        self.assertEqual(self.created, [])
        self.assertEqual(self.service.snapshot()["text_preview"], "original")
        result = self.service.confirm(self.handler.handle_trigger)
        stash = self.handler.get_stash(result["stash_id"])
        self.assertEqual(stash.content, "original")
        self.assertIsNone(self.service.snapshot())

    def test_rich_text_is_preserved_but_preview_is_plain_text(self):
        self.content = ClipboardContent("text/html", text="<p>Hello <b>phone</b></p>")
        self.service.prepare_clipboard()
        self.assertEqual(self.service.snapshot()["label"], "Rich text")
        self.assertNotIn("<", self.service.snapshot()["text_preview"])
        result = self.service.confirm(self.handler.handle_trigger)
        stash = self.handler.get_stash(result["stash_id"])
        self.assertEqual(stash.content_type, "text/html")
        self.assertEqual(stash.content, self.content.text)

    def test_image_remains_available_until_share_is_released(self):
        output = io.BytesIO()
        Image.new("RGB", (2, 2), "red").save(output, format="PNG")
        self.content = ClipboardContent("image/png", image_bytes=output.getvalue())
        self.service.prepare_clipboard()
        result = self.service.confirm(self.handler.handle_trigger)
        stash = self.handler.get_stash(result["stash_id"])
        path = Path(stash.files[0].file_path)
        self.assertTrue(path.is_file())
        self.assertNotIn(str(path.parent), str(self.service.snapshot()))
        self.service.release(stash.stash_id)
        self.assertFalse(path.exists())

    def test_invalid_image_keeps_previous_selection(self):
        self.service.prepare_clipboard()
        self.content = ClipboardContent("image/png", image_bytes=b"not an image")
        with self.assertRaises(OSError):
            self.service.prepare_clipboard()
        self.assertEqual(self.service.snapshot()["text_preview"], "original")

    def test_file_selection_supports_mixed_files_and_hides_paths(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = [Path(temp) / name for name in ("photo.jpg", "notes.txt")]
            for path in paths:
                path.write_bytes(b"example")
            self.service.prepare_files([str(path) for path in paths])
            summary = self.service.snapshot()
            self.assertEqual(summary["filenames"], ["photo.jpg", "notes.txt"])
            self.assertNotIn(temp, str(summary))
            result = self.service.confirm(self.handler.handle_trigger)
            self.assertEqual(len(self.handler.get_stash(result["stash_id"]).files), 2)
            self.service.close()
            self.assertTrue(all(path.exists() for path in paths))

    def test_rejected_share_keeps_selection_for_correction(self):
        self.service.prepare_clipboard()
        with self.assertRaisesRegex(ValueError, "Unavailable"):
            self.service.confirm(lambda body: {"status": "error", "error": "Unavailable"})
        self.assertEqual(self.service.snapshot()["text_preview"], "original")

    def test_empty_clipboard_does_not_publish_anything(self):
        self.content = ClipboardContent("application/octet-stream")
        with self.assertRaises(ValueError):
            self.service.prepare_clipboard()
        self.assertIsNone(self.service.snapshot())
        self.assertEqual(self.created, [])

    def test_discarded_selection_cannot_be_published(self):
        self.service.prepare_clipboard()
        self.service.discard()
        with self.assertRaises(ValueError):
            self.service.confirm(self.handler.handle_trigger)
        self.assertEqual(self.created, [])


if __name__ == "__main__":
    unittest.main()
