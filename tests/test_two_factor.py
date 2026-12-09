import os
import re
import unittest
from datetime import datetime, timedelta
from unittest import mock

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from cryptography.fernet import Fernet

os.environ.setdefault("OFFICE_TOTP_KEYS", Fernet.generate_key().decode())

import pyotp
from werkzeug.security import generate_password_hash

from office_app_online import twofactor
from office_app_online.app import (
    Customer, MfaCredential, MfaEmailCode, MfaRecoveryCode, SecurityEvent, User, UserSecurity, app, db,
)

START = 1_900_000_000


class Clock:
    """Controls time.time() inside the two-step module so codes from the next 30-second window can be used."""

    def __init__(self):
        self.now = START

    def time(self):
        return self.now


class TwoFactorTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, MFA_IN_TESTS=True)
        self.clock = Clock()
        patcher = mock.patch.object(twofactor, "time", self.clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.mails = []
        mail = mock.patch("office_app_online.notify.send_email", side_effect=self.capture_mail)
        mail.start()
        self.addCleanup(mail.stop)
        with app.app_context():
            db.create_all()
            password = generate_password_hash("staff-pass-1")
            db.session.add_all([
                User(username="chief", role="admin", password=password),
                User(username="clerk", role="user", password=password),
                Customer(name="Client", phone="+7 (900) 111-22-33", email="client@example.com",
                         password=generate_password_hash("client-pass-1")),
            ])
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        app.config["MFA_IN_TESTS"] = False
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    # ---------------------------------------------------------------- helpers
    def capture_mail(self, address, text, subject=None):
        self.mails.append((address, text))
        return "sent"

    def last_mail_code(self):
        for _address, text in reversed(self.mails):
            found = re.search(r"\b(\d{6})\b", text)
            if found:
                return found.group(1)
        raise AssertionError("no code e-mail was sent")

    def code_at(self, secret, offset_steps=0):
        return pyotp.TOTP(secret).at((self.clock.now // 30 + offset_steps) * 30)

    def tick(self, seconds=30):
        self.clock.now += seconds

    def login(self, identifier, password, client=None):
        return (client or self.client).post("/login", data={"identifier": identifier, "password": password})

    def credential(self, **owner):
        with app.app_context():
            return MfaCredential.query.filter_by(**owner).first()

    def staff_id(self, username):
        with app.app_context():
            return User.query.filter_by(username=username).one().id

    def pending_secret(self, **owner):
        return twofactor.decrypt_secret(self.credential(**owner).pending_secret_enc)

    def enrol_staff(self, username, client=None):
        client = client or self.client
        response = self.login(username, "staff-pass-1", client)
        self.assertTrue(response.headers["Location"].endswith("/security/setup"))
        client.get("/security/setup")
        secret = self.pending_secret(user_id=self.staff_id(username))
        response = client.post("/security/setup", data={"code": self.code_at(secret)})
        self.assertEqual(response.status_code, 200)
        codes = re.findall(r"<code>([a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4})</code>", response.get_data(as_text=True))
        return secret, codes

    def events(self, event):
        with app.app_context():
            return SecurityEvent.query.filter_by(event=event).count()

    # ---------------------------------------------------------------- staff
    def test_staff_password_alone_never_logs_in(self):
        response = self.login("clerk", "staff-pass-1")
        self.assertTrue(response.headers["Location"].endswith("/security/setup"))
        with self.client.session_transaction() as session:
            self.assertNotIn("user", session)
        self.assertEqual(self.client.get("/staff/board").status_code, 302)
        self.assertEqual(self.client.get("/employee/requests").status_code, 302)

    def test_forced_enrolment_stores_encrypted_secret_and_shows_codes_once(self):
        response = self.login("clerk", "staff-pass-1")
        page = self.client.get("/security/setup")
        self.assertIn(b"data:image/svg+xml", page.data)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        secret = self.pending_secret(user_id=self.staff_id("clerk"))
        self.assertNotIn(secret, self.credential(user_id=self.staff_id("clerk")).pending_secret_enc)
        bad = self.client.post("/security/setup", data={"code": "000000"})
        self.assertEqual(bad.status_code, 302)
        response = self.client.post("/security/setup", data={"code": self.code_at(secret)})
        codes = re.findall(r"<code>([a-z0-9-]{14})</code>", response.get_data(as_text=True))
        self.assertEqual(len(codes), 10)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        credential = self.credential(user_id=self.staff_id("clerk"))
        self.assertIsNotNone(credential.confirmed_at)
        self.assertNotIn(secret, credential.secret_enc)
        with app.app_context():
            stored = [row.code_hash for row in MfaRecoveryCode.query.all()]
        self.assertFalse(any(code.replace("-", "") in stored for code in codes))
        with self.client.session_transaction() as session:
            self.assertEqual(session["user"], "clerk")
            self.assertTrue(session["user_mfa"])
        self.assertEqual(self.client.get("/staff/board").status_code, 200)
        self.assertEqual(self.events("enabled"), 1)

    def test_code_is_required_and_cannot_be_replayed(self):
        secret, _ = self.enrol_staff("clerk")
        self.client.post("/logout")
        response = self.login("clerk", "staff-pass-1")
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))
        code = self.code_at(secret, 1)
        response = self.client.post("/security/verify", data={"code": code})
        self.assertTrue(response.headers["Location"].endswith("/employee/requests"))
        other = app.test_client()
        self.login("clerk", "staff-pass-1", other)
        response = other.post("/security/verify", data={"code": code})
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))
        with other.session_transaction() as session:
            self.assertNotIn("user", session)

    def test_recovery_code_works_once(self):
        _, codes = self.enrol_staff("clerk")
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        response = self.client.post("/security/verify", data={"code": codes[0].upper()})
        self.assertTrue(response.headers["Location"].endswith("/employee/requests"))
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        response = self.client.post("/security/verify", data={"code": codes[0]})
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))
        self.assertEqual(self.events("login_recovery"), 1)

    def test_wrong_codes_lock_the_second_step(self):
        secret, _ = self.enrol_staff("clerk")
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        for _ in range(twofactor.MAX_FAILURES):
            self.client.post("/security/verify", data={"code": "123456"})
        response = self.client.post("/security/verify", data={"code": self.code_at(secret, 1)})
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))
        self.assertEqual(self.events("locked"), 1)
        # the counter lives in the database: a fresh cookie does not reset it
        fresh = app.test_client()
        self.login("clerk", "staff-pass-1", fresh)
        fresh.post("/security/verify", data={"code": self.code_at(secret, 1)})
        with fresh.session_transaction() as session:
            self.assertNotIn("user", session)

    def test_pending_step_expires(self):
        secret, _ = self.enrol_staff("clerk")
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        self.tick(twofactor.PENDING_SECONDS + 1)
        response = self.client.post("/security/verify", data={"code": self.code_at(secret)})
        self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_password_change_cancels_pending_step(self):
        secret, _ = self.enrol_staff("clerk")
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        with app.app_context():
            User.query.filter_by(username="clerk").one().password = generate_password_hash("new-pass-22")
            db.session.commit()
        response = self.client.post("/security/verify", data={"code": self.code_at(secret, 1)})
        self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_disabled_staff_cannot_finish_second_step(self):
        secret, _ = self.enrol_staff("clerk")
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        with app.app_context():
            db.session.get(UserSecurity, self.staff_id("clerk")).is_active = False
            db.session.commit()
        response = self.client.post("/security/verify", data={"code": self.code_at(secret, 1)})
        self.assertTrue(response.headers["Location"].endswith("/login"))

    def test_old_staff_session_without_second_step_is_ended(self):
        with self.client.session_transaction() as session:
            session["user"] = "clerk"
            session["user_session_version"] = 1
        self.assertEqual(self.client.get("/staff/board").status_code, 302)
        with self.client.session_transaction() as session:
            self.assertNotIn("user", session)

    def test_staff_cannot_turn_it_off(self):
        secret, _ = self.enrol_staff("clerk")
        response = self.client.post("/security/confirm", data={
            "action": "disable", "password": "staff-pass-1", "code": self.code_at(secret, 1)})
        self.assertEqual(response.status_code, 302)
        self.assertIsNotNone(self.credential(user_id=self.staff_id("clerk")))

    def test_missing_key_fails_closed(self):
        self.enrol_staff("clerk")
        self.client.post("/logout")
        self.login("clerk", "staff-pass-1")
        with mock.patch.dict(os.environ, {"OFFICE_TOTP_KEYS": ""}):
            response = self.client.post("/security/verify", data={"code": "123456"})
        self.assertEqual(response.status_code, 503)
        with self.client.session_transaction() as session:
            self.assertNotIn("user", session)

    def test_pages_need_a_pending_login(self):
        self.assertTrue(self.client.get("/security/verify").headers["Location"].endswith("/login"))
        self.assertTrue(self.client.get("/security/setup").headers["Location"].endswith("/login"))
        self.assertTrue(self.client.get("/security").headers["Location"].endswith("/login"))

    # ---------------------------------------------------------------- admin
    def test_admin_resets_staff_and_sessions_end(self):
        clerk_client = app.test_client()
        self.enrol_staff("clerk", clerk_client)
        self.tick()
        self.enrol_staff("chief")
        response = self.client.post(f"/security/admin/reset/{self.staff_id('clerk')}")
        self.assertEqual(response.status_code, 302)
        self.assertIsNone(self.credential(user_id=self.staff_id("clerk")))
        self.assertEqual(clerk_client.get("/staff/board").status_code, 302)
        self.assertEqual(self.events("reset_by_admin"), 1)
        # cannot reset own account from the admin action
        self.client.post(f"/security/admin/reset/{self.staff_id('chief')}")
        self.assertIsNotNone(self.credential(user_id=self.staff_id("chief")))

    def test_only_admin_can_reset(self):
        self.enrol_staff("clerk")
        response = self.client.post(f"/security/admin/reset/{self.staff_id('chief')}")
        self.assertEqual(response.status_code, 403)

    def test_cli_reset(self):
        self.enrol_staff("chief")
        result = app.test_cli_runner().invoke(args=["reset-2fa"], input="chief\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIsNone(self.credential(user_id=self.staff_id("chief")))

    # ---------------------------------------------------------------- customers
    def customer_id(self):
        with app.app_context():
            return Customer.query.filter_by(phone="+7 (900) 111-22-33").one().id

    def test_customer_without_second_step_logs_in_directly(self):
        response = self.login("+7 900 111 22 33", "client-pass-1")
        self.assertTrue(response.headers["Location"].endswith("/customer_dashboard"))

    def enable_customer_totp(self):
        self.login("+7 900 111 22 33", "client-pass-1")
        refused = self.client.post("/security/confirm", data={"action": "enable", "password": "wrong", "method": "totp"})
        self.assertTrue(refused.headers["Location"].endswith("/security"))
        self.assertTrue(self.client.get("/security/setup").headers["Location"].endswith("/security"))
        self.client.post("/security/confirm", data={"action": "enable", "password": "client-pass-1", "method": "totp"})
        self.client.get("/security/setup?method=totp")
        secret = self.pending_secret(customer_id=self.customer_id())
        self.client.post("/security/setup?method=totp", data={"code": self.code_at(secret)})
        return secret

    def test_customer_enables_app_and_other_sessions_end(self):
        other = app.test_client()
        self.login("+7 900 111 22 33", "client-pass-1", other)
        self.assertEqual(other.get("/customer_dashboard").status_code, 200)
        secret = self.enable_customer_totp()
        self.assertEqual(self.client.get("/customer_dashboard").status_code, 200)
        self.assertEqual(other.get("/customer_dashboard").status_code, 302)
        self.client.post("/customer_logout")
        response = self.login("+7 900 111 22 33", "client-pass-1")
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))
        response = self.client.post("/security/verify", data={"code": self.code_at(secret, 1)})
        self.assertTrue(response.headers["Location"].endswith("/customer_dashboard"))
        self.assertTrue(self.mails)  # security notice sent to the customer

    def test_customer_disable_needs_password_and_code(self):
        secret = self.enable_customer_totp()
        self.client.post("/security/confirm", data={"action": "disable", "password": "client-pass-1", "code": "000000"})
        self.assertIsNotNone(self.credential(customer_id=self.customer_id()))
        self.client.post("/security/confirm", data={
            "action": "disable", "password": "client-pass-1", "code": self.code_at(secret, 1)})
        self.assertIsNone(self.credential(customer_id=self.customer_id()))
        self.assertEqual(self.events("disabled"), 1)
        self.assertEqual(self.client.get("/customer_dashboard").status_code, 200)

    def test_customer_email_codes(self):
        self.login("+7 900 111 22 33", "client-pass-1")
        self.client.post("/security/confirm", data={"action": "enable", "password": "client-pass-1", "method": "email"})
        self.client.get("/security/setup?method=email")
        enrol_code = self.last_mail_code()
        self.client.post("/security/setup?method=email", data={"code": enrol_code})
        self.assertEqual(self.credential(customer_id=self.customer_id()).method, "email")
        self.client.post("/customer_logout")
        self.login("+7 900 111 22 33", "client-pass-1")
        login_code = self.last_mail_code()
        with app.app_context():
            stored = [row.code_hash for row in MfaEmailCode.query.all()]
        self.assertNotIn(login_code, " ".join(stored))
        # resend inside the cool-down does not send another e-mail
        sent = len(self.mails)
        self.client.post("/security/verify", data={"action": "resend"})
        self.assertEqual(len(self.mails), sent)
        response = self.client.post("/security/verify", data={"code": login_code})
        self.assertTrue(response.headers["Location"].endswith("/customer_dashboard"))
        # the same e-mail code cannot be used twice; signing in again at once still gets a fresh code
        self.client.post("/customer_logout")
        sent = len(self.mails)
        self.login("+7 900 111 22 33", "client-pass-1")
        self.assertEqual(len(self.mails), sent + 1)
        response = self.client.post("/security/verify", data={"code": login_code})
        self.assertTrue(response.headers["Location"].endswith("/security/verify"))
        response = self.client.post("/security/verify", data={"code": self.last_mail_code()})
        self.assertTrue(response.headers["Location"].endswith("/customer_dashboard"))

    def test_expired_email_code_is_refused(self):
        self.login("+7 900 111 22 33", "client-pass-1")
        self.client.post("/security/confirm", data={"action": "enable", "password": "client-pass-1", "method": "email"})
        self.client.get("/security/setup?method=email")
        code = self.last_mail_code()
        with app.app_context():
            for row in MfaEmailCode.query.all():
                row.expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.session.commit()
        self.client.post("/security/setup?method=email", data={"code": code})
        self.assertIsNone(self.credential(customer_id=self.customer_id()).confirmed_at)

    def test_admin_resets_customer_by_phone(self):
        self.enable_customer_totp()
        self.client.post("/customer_logout")
        self.tick()
        self.enrol_staff("chief")
        self.client.post("/security/admin/reset-customer", data={"phone": "8 900 111-22-33"})
        self.assertIsNone(self.credential(customer_id=self.customer_id()))
        self.assertEqual(self.events("reset_by_admin"), 1)

    def test_admin_sees_status_and_security_log(self):
        self.enrol_staff("chief")
        page = self.client.get("/manage_users").get_data(as_text=True)
        self.assertIn("security/admin/reset-customer", page)
        self.assertIn("chief", page)


if __name__ == "__main__":
    unittest.main()
