import os
import sqlite3
import unittest
import warnings
from pathlib import Path

TEST_DB = Path(__file__).with_name("test_blog.db")

os.environ.setdefault("DATABASE_PATH", str(TEST_DB))
os.environ.setdefault("SECRET_KEY", "test-secret")

warnings.filterwarnings("ignore", message="Using `httpx` with `starlette.testclient` is deprecated.*")

from fastapi.testclient import TestClient

import app.config as config_module
import app.db as db_module
import app.templating as templating_module
from app import app


class BlogSmokeTests(unittest.TestCase):
    def setUp(self):
        self.db_path = Path(__file__).with_name(f"test_blog_{self._testMethodName}.db")
        database_path = str(self.db_path)
        os.environ["DATABASE_PATH"] = database_path
        config_module.DATABASE_PATH = database_path
        db_module.DATABASE_PATH = database_path
        templating_module.DATABASE_PATH = database_path
        if self.db_path.exists():
            self.db_path.unlink()
        self.client = TestClient(app)
        self.client.__enter__()

    def tearDown(self):
        self.client.__exit__(None, None, None)
        if self.db_path.exists():
            self.db_path.unlink()

    def _post_id_for_title(self, title: str) -> int:
        db = sqlite3.connect(self.db_path)
        try:
            row = db.execute("SELECT id FROM posts WHERE title = ?", (title,)).fetchone()
        finally:
            db.close()
        self.assertIsNotNone(row)
        return int(row[0])

    def test_public_pages_render(self):
        for path in ("/", "/blogs", "/about", "/contact", "/robots.txt", "/sitemap.xml"):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)

    def test_register_create_post_and_comment_flow(self):
        response = self.client.post(
            "/auth/register",
            data={
                "email": "writer@example.com",
                "password": "StrongPass1!",
                "confirm_password": "StrongPass1!",
                "next": "/create",
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/create")

        response = self.client.post(
            "/create",
            data={
                "title": "A polished smoke test",
                "subtitle": "A post created by the integration test",
                "category": "Testing",
                "cover_image": "",
                "body": "This verifies registration, sessions, publishing, and detail rendering.",
            },
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/dashboard")

        post_id = self._post_id_for_title("A polished smoke test")
        detail = self.client.get(f"/posts/{post_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("A polished smoke test", detail.text)

        response = self.client.post(
            f"/posts/{post_id}/comments",
            data={"body": "This is a useful reader note."},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], f"/posts/{post_id}#comments")

    def test_auth_next_url_rejects_external_redirects(self):
        response = self.client.post(
            "/auth/login",
            data={"email": "not-an-email", "password": "", "next": "//example.com"},
            follow_redirects=False,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/?login=1&auth=login")


if __name__ == "__main__":
    unittest.main()
