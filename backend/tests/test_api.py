"""Smoke test API tanpa database. Dilewati bila httpx tidak terpasang."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from fastapi.testclient import TestClient

    from app.main import app
except ImportError:  # pragma: no cover - hanya saat dependensi dev tidak ada
    TestClient = None
    app = None


@unittest.skipIf(TestClient is None, "httpx belum terpasang")
class ApiSmokeTest(unittest.TestCase):
    def test_health(self) -> None:
        client = TestClient(app)
        response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_root_and_doc_aliases(self) -> None:
        client = TestClient(app)
        root_res = client.get("/")
        self.assertEqual(root_res.status_code, 200)
        self.assertEqual(root_res.json()["docs"], "/docs")

        for path in ("/document", "/documents"):
            res = client.get(path, follow_redirects=False)
            self.assertEqual(res.status_code, 307)
            self.assertEqual(res.headers["location"], "/docs")


if __name__ == "__main__":
    unittest.main()
