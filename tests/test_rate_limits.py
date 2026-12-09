import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online.app import app, db, limiter


class RateLimitTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, RATE_LIMIT_IN_TESTS=True)
        limiter.reset()
        with app.app_context():
            db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        app.config["RATE_LIMIT_IN_TESTS"] = False
        limiter.reset()
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def test_login_is_limited_per_account_even_from_many_addresses(self):
        codes = [self.client.post("/login", data={"identifier": "victim", "password": "x"},
                                  environ_base={"REMOTE_ADDR": f"10.0.0.{n}"}).status_code for n in range(12)]
        self.assertEqual(codes[:10], [200] * 10)
        self.assertEqual(codes[10], 429)
        other = self.client.post("/login", data={"identifier": "someone-else", "password": "x"},
                                 environ_base={"REMOTE_ADDR": "10.0.1.1"})
        self.assertEqual(other.status_code, 200)

    def test_registration_is_limited_per_address(self):
        codes = [self.client.post("/customer_register", data={"name": "x"}).status_code for _ in range(6)]
        self.assertEqual(codes[-1], 429)
        self.assertIn("Слишком много попыток", self.client.post("/customer_register", data={}).text)

    def test_search_limit_does_not_block_other_pages(self):
        for _ in range(60):
            self.client.get("/search?q=ab")
        self.assertEqual(self.client.get("/search?q=ab").status_code, 429)
        self.assertEqual(self.client.get("/services").status_code, 200)


if __name__ == "__main__":
    unittest.main()
