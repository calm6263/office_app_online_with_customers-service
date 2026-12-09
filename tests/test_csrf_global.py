import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import User, app, db


class GlobalCsrfTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, GLOBAL_CSRF_IN_TESTS=True)
        with app.app_context():
            db.create_all()
            db.session.add(User(username="chief", role="admin", password=generate_password_hash("pw")))
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        app.config["GLOBAL_CSRF_IN_TESTS"] = False
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def token(self, path="/login"):
        page = self.client.get(path).text
        return page.split('name="csrf-token" content="', 1)[1].split('"', 1)[0]

    def test_post_without_token_is_rejected_everywhere(self):
        for path in ("/login", "/customer_register", "/language", "/new_service_request", "/logout",
                     "/add_user", "/update_user/1", "/delete_user/1"):
            self.assertEqual(self.client.post(path, data={"x": "1"}).status_code, 400, path)

    def test_form_token_and_header_token_are_accepted(self):
        token = self.token()
        response = self.client.post("/login", data={"identifier": "chief", "password": "pw", "order_csrf": token})
        self.assertEqual(response.status_code, 302)
        stale = token
        token = self.token("/services")
        self.assertNotEqual(stale, token)  # rotated on login (session fixation)
        self.assertEqual(self.client.post("/update_user/1", data={"password": "x"}, headers={"X-CSRF-Token": stale}).status_code, 400)
        response = self.client.post("/update_user/1", data={"role": "admin", "password": "new-pass-123"},
                                    headers={"X-CSRF-Token": token})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["success"])

    def test_payment_webhook_is_exempt_from_session_token(self):
        response = self.client.post("/payments/yookassa/webhook", json={"event": "payment.succeeded"})
        self.assertNotEqual(response.status_code, 400)

    def test_logout_by_get_is_not_allowed(self):
        self.assertEqual(self.client.get("/logout").status_code, 405)


if __name__ == "__main__":
    unittest.main()
