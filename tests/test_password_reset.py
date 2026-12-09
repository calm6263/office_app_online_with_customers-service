import os
import re
import unittest
from datetime import datetime, timedelta
from unittest import mock

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from cryptography.fernet import Fernet

os.environ.setdefault("OFFICE_TOTP_KEYS", Fernet.generate_key().decode())

from werkzeug.security import check_password_hash, generate_password_hash

from office_app_online.app import Customer, MfaCredential, PasswordResetToken, SecurityEvent, app, db

PHONE = "+7 (900) 222-33-44"


class PasswordResetTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True)
        self.mails = []
        patcher = mock.patch("office_app_online.notify.send_email", side_effect=self.capture)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.env = mock.patch.dict(os.environ, {"OFFICE_PUBLIC_URL": "https://glagol.example"})
        self.env.start()
        self.addCleanup(self.env.stop)
        with app.app_context():
            db.create_all()
            db.session.add(Customer(name="Client", phone=PHONE, email="client@example.com",
                                    password=generate_password_hash("old-password-1")))
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        app.config.pop("RECOVERY_UNAVAILABLE_IN_TESTS", None)
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def capture(self, address, text, subject=None):
        self.mails.append((address, text))
        return "sent"

    def request_link(self, identifier=PHONE, client=None, **kwargs):
        before = len(self.mails)
        response = (client or self.client).post("/forgot-password", data={"identifier": identifier}, **kwargs)
        links = [re.search(r"(https?://\S+/reset-password/\S+)", text).group(1) for _a, text in self.mails[before:]
                 if "reset-password" in text]
        return response, (links[0] if links else None)

    def open_link(self, link, client=None):
        return (client or self.client).get(link.split("glagol.example", 1)[1])

    def set_password(self, password="new-password-2", confirm=None, client=None):
        return (client or self.client).post("/reset-password", data={
            "password": password, "password_confirm": confirm if confirm is not None else password})

    def stored_password(self):
        with app.app_context():
            return Customer.query.filter_by(phone=PHONE).one().password

    def test_same_answer_for_unknown_accounts(self):
        known, link = self.request_link()
        unknown, none = self.request_link("+7 900 000 00 00")
        self.assertIsNotNone(link)
        self.assertIsNone(none)
        self.assertEqual(known.status_code, unknown.status_code)
        self.assertEqual(known.headers["Location"], unknown.headers["Location"])

    def test_full_reset_ends_sessions_and_never_logs_in(self):
        other = app.test_client()
        other.post("/login", data={"identifier": PHONE, "password": "old-password-1"})
        self.assertEqual(other.get("/customer_dashboard").status_code, 200)
        _, link = self.request_link()
        self.assertTrue(link.startswith("https://glagol.example/reset-password/"))
        opened = self.open_link(link)
        self.assertTrue(opened.headers["Location"].endswith("/reset-password"))   # token leaves the URL
        self.assertEqual(self.client.get("/reset-password").headers["Cache-Control"], "no-store")
        response = self.set_password()
        self.assertTrue(response.headers["Location"].endswith("/login"))
        self.assertTrue(check_password_hash(self.stored_password(), "new-password-2"))
        self.assertEqual(other.get("/customer_dashboard").status_code, 302)
        with self.client.session_transaction() as session:
            self.assertNotIn("customer_id", session)
        with app.app_context():
            self.assertEqual(SecurityEvent.query.filter_by(event="password_reset").count(), 1)
        self.assertIn("пароль вашего аккаунта изменён", self.mails[-1][1])

    def test_link_works_once(self):
        _, link = self.request_link()
        self.open_link(link)
        self.set_password()
        self.open_link(link)
        response = self.set_password("third-password-3")
        self.assertTrue(response.headers["Location"].endswith("/forgot-password"))
        self.assertTrue(check_password_hash(self.stored_password(), "new-password-2"))

    def test_expired_link_is_refused(self):
        _, link = self.request_link()
        with app.app_context():
            PasswordResetToken.query.one().expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.session.commit()
        self.open_link(link)
        self.assertTrue(self.set_password().headers["Location"].endswith("/forgot-password"))
        self.assertTrue(check_password_hash(self.stored_password(), "old-password-1"))

    def test_new_request_cancels_old_link(self):
        _, first = self.request_link()
        _, second = self.request_link()
        self.open_link(first)
        self.assertTrue(self.set_password().headers["Location"].endswith("/forgot-password"))
        self.open_link(second)
        self.assertTrue(self.set_password().headers["Location"].endswith("/login"))

    def test_link_dies_when_password_changed_meanwhile(self):
        _, link = self.request_link()
        with app.app_context():
            Customer.query.filter_by(phone=PHONE).one().password = generate_password_hash("changed-elsewhere")
            db.session.commit()
        self.open_link(link)
        self.assertTrue(self.set_password().headers["Location"].endswith("/forgot-password"))

    def test_weak_or_mismatched_password_refused(self):
        _, link = self.request_link()
        self.open_link(link)
        self.set_password("short")
        self.set_password("long-enough-1", "different-22")
        self.assertTrue(check_password_hash(self.stored_password(), "old-password-1"))
        self.assertTrue(self.set_password().headers["Location"].endswith("/login"))

    def test_host_header_cannot_poison_the_link(self):
        _, link = self.request_link(headers={"Host": "evil.example"})
        self.assertTrue(link.startswith("https://glagol.example/"))

    def test_shared_email_is_not_guessed(self):
        with app.app_context():
            db.session.add(Customer(name="Twin", phone="+7 (900) 555-66-77", email="CLIENT@example.com",
                                    password=generate_password_hash("x-password-1")))
            db.session.commit()
        _, link = self.request_link("client@example.com")
        self.assertIsNone(link)
        _, link = self.request_link(PHONE)
        self.assertIsNotNone(link)

    def test_reset_does_not_bypass_two_step_login(self):
        with app.app_context():
            customer = Customer.query.filter_by(phone=PHONE).one()
            db.session.add(MfaCredential(customer_id=customer.id, method="email", confirmed_at=datetime.utcnow()))
            db.session.commit()
        _, link = self.request_link()
        self.open_link(link)
        self.set_password()
        response = self.client.post("/login", data={"identifier": PHONE, "password": "new-password-2"})
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))

    def test_without_mail_server_the_office_is_suggested(self):
        app.config["RECOVERY_UNAVAILABLE_IN_TESTS"] = True
        page = self.client.get("/forgot-password").get_data(as_text=True)
        self.assertNotIn('name="identifier"', page)
        _, link = self.request_link()
        self.assertIsNone(link)

    def test_login_page_links_to_recovery(self):
        self.assertIn("/forgot-password", self.client.get("/login").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
