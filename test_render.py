import os
import unittest
from pathlib import Path
from unittest.mock import MagicMock

TEST_DB = Path(__file__).with_name("test_blog.db")

os.environ.setdefault("DATABASE_PATH", str(TEST_DB))
os.environ.setdefault("SECRET_KEY", "test-secret")

from app.templating import compact_number, render_template


def fake_url_for(name, **kwargs):
    if name == "static":
        return f"/static/{kwargs.get('path', '')}"

    routes = {
        "home": "/",
        "index": "/blogs",
        "about": "/about",
        "contact": "/contact",
        "dashboard": "/dashboard",
        "create_post": "/create",
        "login": "/auth/login",
        "register": "/auth/register",
        "sitemap": "/sitemap.xml",
    }
    return routes.get(name, f"/{name}")


class TemplateHelperTests(unittest.TestCase):
    def test_compact_number(self):
        self.assertEqual(compact_number(999), "999")
        self.assertEqual(compact_number(1200), "1.2K")
        self.assertEqual(compact_number(2_000_000), "2M")

    def test_render_template_supports_string_urls_in_mocks(self):
        request = MagicMock()
        request.session = {}
        request.query_params = {}
        request.url.path = "/about"
        request.url_for = MagicMock(side_effect=fake_url_for)
        request.app.routes = []

        response = render_template(request, "about.html")
        body = response.body.decode("utf-8")

        self.assertEqual(response.status_code, 200)
        self.assertIn("/static/style.css?v=20260601", body)
        self.assertIn("About Ink & Signal", body)


if __name__ == "__main__":
    unittest.main()
