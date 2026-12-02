"""Testes de persistência e máscara da URL RTSP."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.camera import store


class CameraStoreTests(unittest.TestCase):
    def test_mask_rtsp_url_hides_password(self) -> None:
        raw = (
            "rtsp://admin:Secr%40123@192.168.0.10:554/cam/realmonitor?channel=1&subtype=1"
        )
        masked = store.mask_rtsp_url(raw)
        self.assertNotIn("Secr", masked)
        self.assertIn("admin:***", masked)
        self.assertTrue(masked.startswith("rtsp://"))

    def test_mask_rtsp_url_empty(self) -> None:
        self.assertEqual(store.mask_rtsp_url(""), "")
        self.assertEqual(store.mask_rtsp_url("   "), "")

    def test_save_and_load_camera_url(self) -> None:
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "camera.json"
            original = store.CAMERA_PATH
            try:
                store.CAMERA_PATH = path
                url = "rtsp://user:pass@10.0.0.5:554/stream"
                store.save_camera_url(url)
                self.assertTrue(path.is_file())
                data = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(data["rtsp_url"], url)
                self.assertIn("updated_at", data)
                self.assertEqual(store.load_camera_url(), url)
                self.assertTrue(store.camera_exists())
            finally:
                store.CAMERA_PATH = original


if __name__ == "__main__":
    unittest.main()