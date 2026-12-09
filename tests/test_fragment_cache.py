import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online import app as module
from office_app_online.app import app, db


class FakeRedis:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def setex(self, key, ttl, value):
        self.data[key] = value


class FragmentCacheTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.fake = FakeRedis()
        self.saved = dict(module._redis_state)
        module._redis_state.update(client=self.fake, down_until=0.0)
        os.environ["OFFICE_REDIS_URL"] = "redis://fake"
        with app.app_context():
            db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        module._redis_state.update(self.saved)
        os.environ.pop("OFFICE_REDIS_URL", None)
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def test_fragment_is_cached_and_signed(self):
        first = self.client.get("/services").text
        keys = [k for k in self.fake.data if k.startswith("glagol:frag:services-grid")]
        self.assertEqual(len(keys), 1)
        grid = lambda page: page[page.index('id="catalog"'):page.index('catalog-guide')]
        self.assertEqual(grid(first), grid(self.client.get("/services").text))

    def test_planted_unsigned_html_is_ignored(self):
        self.client.get("/services")
        key = next(k for k in self.fake.data if k.startswith("glagol:frag:services-grid"))
        self.fake.data[key] = b"forged\n<script>alert(1)</script>"
        page = self.client.get("/services").text
        self.assertNotIn("alert(1)", page)
        self.assertIn("service-card", page)


if __name__ == "__main__":
    unittest.main()
