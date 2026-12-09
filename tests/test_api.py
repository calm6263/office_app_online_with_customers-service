import io
import os
import time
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
    ApiLoginTicket, ApiToken, Customer, CustomerSecurity, MfaCredential, OrderSubmission, RequestWorkflow,
    ServiceRequest, Transaction, User, app, db,
)
from office_app_online.catalog import PUBLIC_SERVICES
from office_app_online.order_workflow import PAYMENT, QUOTE

PHONE, OTHER = "+7 (900) 100-20-30", "+7 (900) 400-50-60"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class ApiTest(unittest.TestCase):
    def setUp(self):
        app.config.update(TESTING=True, GLOBAL_CSRF_IN_TESTS=True)
        with app.app_context():
            db.create_all()
            password = generate_password_hash("client-pass-1")
            db.session.add_all([
                Customer(name="Client", phone=PHONE, email="client@example.com", password=password),
                Customer(name="Other", phone=OTHER, email="other@example.com", password=password),
                User(username="clerk", role="user", password=password),
            ])
            db.session.commit()
            self.service = next(slug for slug, s in PUBLIC_SERVICES.items() if not s.translation)
        self.client = app.test_client()

    def tearDown(self):
        app.config["GLOBAL_CSRF_IN_TESTS"] = False
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    # ---------------------------------------------------------------- helpers
    def login(self, phone=PHONE, password="client-pass-1"):
        return self.client.post("/api/v1/auth/login", json={"phone": phone, "password": password})

    def tokens(self, phone=PHONE):
        response = self.login(phone)
        self.assertEqual(response.status_code, 200, response.json)
        return response.json

    def auth(self, tokens):
        return {"Authorization": "Bearer " + tokens["access_token"]}

    def customer_id(self, phone=PHONE):
        with app.app_context():
            return Customer.query.filter_by(phone=phone).one().id

    def new_order(self, tokens, **extra):
        data = {"service": self.service, "consent": "on", "city": "moscow", **extra}
        return self.client.post("/api/v1/orders", data=data, headers=self.auth(tokens), content_type="multipart/form-data")

    def put_in_quote(self, order_id, total=1500.0):
        with app.app_context():
            order = db.session.get(ServiceRequest, order_id)
            order.transaction = Transaction(date="2024-01-10", time="10:00", user="clerk", client_name="Client",
                                            services="[]", total=total, remaining_amount=total, paid_amount=0.0,
                                            payment_status="لاحقاً", payment_method="كاش", is_pending=True)
            order.status = QUOTE
            db.session.commit()

    # ---------------------------------------------------------------- auth
    def test_wrong_unknown_and_staff_logins_look_the_same(self):
        for response in (self.login(password="wrong"), self.login("+7 900 000 00 00"), self.login("clerk")):
            self.assertEqual(response.status_code, 401)
            self.assertEqual(response.json["error"]["code"], "invalid_credentials")

    def test_login_issues_tokens_and_never_sets_cookies(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["token_type"], "Bearer")
        self.assertNotIn("Set-Cookie", response.headers)
        me = self.client.get("/api/v1/me", headers=self.auth(response.json))
        self.assertEqual(me.json["name"], "Client")
        with app.app_context():
            stored = ApiToken.query.one()
            self.assertNotEqual(stored.access_hash, response.json["access_token"])

    def test_missing_wrong_or_expired_token(self):
        self.assertEqual(self.client.get("/api/v1/me").status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me", headers={"Authorization": "Bearer nope"}).status_code, 401)
        tokens = self.tokens()
        with app.app_context():
            ApiToken.query.one().access_expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.session.commit()
        response = self.client.get("/api/v1/me", headers=self.auth(tokens))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json["error"]["code"], "unauthorized")

    def test_website_session_cookie_cannot_use_the_api(self):
        self.client.post("/login", data={"identifier": PHONE, "password": "client-pass-1"})
        self.assertEqual(self.client.get("/api/v1/orders").status_code, 401)

    def test_refresh_rotates_and_reuse_kills_the_chain(self):
        first = self.tokens()
        second = self.client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]}).json
        self.assertIn("access_token", second)
        self.assertEqual(self.client.get("/api/v1/me", headers=self.auth(first)).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me", headers=self.auth(second)).status_code, 200)
        # the old refresh token comes back (stolen copy): everything in the chain stops working
        reuse = self.client.post("/api/v1/auth/refresh", json={"refresh_token": first["refresh_token"]})
        self.assertEqual(reuse.status_code, 401)
        self.assertEqual(self.client.get("/api/v1/me", headers=self.auth(second)).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/refresh",
                                          json={"refresh_token": second["refresh_token"]}).status_code, 401)

    def test_logout_revokes(self):
        tokens = self.tokens()
        self.assertEqual(self.client.post("/api/v1/auth/logout", headers=self.auth(tokens)).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/me", headers=self.auth(tokens)).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/refresh",
                                          json={"refresh_token": tokens["refresh_token"]}).status_code, 401)

    def test_security_change_on_the_website_ends_app_sessions(self):
        tokens = self.tokens()
        with app.app_context():
            db.session.get(CustomerSecurity, self.customer_id()).session_version += 1   # e.g. password reset
            db.session.commit()
        self.assertEqual(self.client.get("/api/v1/me", headers=self.auth(tokens)).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/auth/refresh",
                                          json={"refresh_token": tokens["refresh_token"]}).status_code, 401)

    def enable_totp(self):
        secret = pyotp.random_base32()
        with app.app_context():
            db.session.add(MfaCredential(customer_id=self.customer_id(), method="totp",
                                         secret_enc=twofactor.encrypt_secret(secret), confirmed_at=datetime.utcnow()))
            db.session.commit()
        return secret

    def test_two_step_login_ticket_works_once(self):
        secret = self.enable_totp()
        step = self.login().json
        self.assertTrue(step["mfa_required"])
        self.assertEqual(step["method"], "totp")
        self.assertNotIn("access_token", step)
        bad = self.client.post("/api/v1/auth/2fa", json={"ticket": step["ticket"], "code": "000000"})
        self.assertEqual(bad.status_code, 401)
        good = self.client.post("/api/v1/auth/2fa", json={"ticket": step["ticket"], "code": pyotp.TOTP(secret).now()})
        self.assertEqual(good.status_code, 200)
        self.assertIn("access_token", good.json)
        future = pyotp.TOTP(secret).at(time.time() + 30)
        again = self.client.post("/api/v1/auth/2fa", json={"ticket": step["ticket"], "code": future})
        self.assertEqual(again.status_code, 401)
        self.assertEqual(again.json["error"]["code"], "ticket_expired")

    def test_expired_ticket(self):
        secret = self.enable_totp()
        step = self.login().json
        with app.app_context():
            ApiLoginTicket.query.one().expires_at = datetime.utcnow() - timedelta(seconds=1)
            db.session.commit()
        response = self.client.post("/api/v1/auth/2fa", json={"ticket": step["ticket"], "code": pyotp.TOTP(secret).now()})
        self.assertEqual(response.status_code, 401)

    # ---------------------------------------------------------------- catalogue and orders
    def test_catalog_is_public_and_localised(self):
        response = self.client.get("/api/v1/catalog", headers={"Accept-Language": "en"})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["groups"])
        self.assertTrue(response.json["languages"])
        self.assertEqual(self.client.get("/api/v1/openapi.json").status_code, 200)

    def test_order_needs_consent_and_is_idempotent(self):
        tokens = self.tokens()
        refused = self.client.post("/api/v1/orders", data={"service": self.service, "city": "moscow"},
                                   headers=self.auth(tokens), content_type="multipart/form-data")
        self.assertEqual(refused.status_code, 400)
        key = "a" * 32
        created = self.new_order(tokens, submission_key=key,
                                 document_files=(io.BytesIO(PNG), "passport.png"))
        self.assertEqual(created.status_code, 201, created.json)
        self.assertEqual(len(created.json["files"]), 1)
        repeat = self.new_order(tokens, submission_key=key)
        self.assertTrue(repeat.json["duplicate"])
        with app.app_context():
            self.assertEqual(ServiceRequest.query.count(), 1)
            self.assertEqual(OrderSubmission.query.count(), 1)

    def test_bad_upload_is_refused(self):
        response = self.new_order(self.tokens(), document_files=(io.BytesIO(b"<svg onload=alert(1)>"), "x.svg"))
        self.assertEqual(response.status_code, 400)

    def test_customer_sees_only_own_orders(self):
        mine = self.new_order(self.tokens()).json["id"]
        other = self.tokens(OTHER)
        self.assertEqual(self.client.get("/api/v1/orders", headers=self.auth(other)).json["orders"], [])
        for method, path in (("get", f"/api/v1/orders/{mine}"), ("post", f"/api/v1/orders/{mine}/quote/accept"),
                             ("post", f"/api/v1/orders/{mine}/quote/reject"), ("get", f"/api/v1/orders/{mine}/result")):
            response = getattr(self.client, method)(path, headers=self.auth(other))
            self.assertEqual(response.status_code, 404, path)
            self.assertIn("error", response.json)

    def test_quote_accept_then_pay(self):
        tokens = self.tokens()
        order_id = self.new_order(tokens).json["id"]
        self.assertEqual(self.client.post(f"/api/v1/orders/{order_id}/quote/accept", headers=self.auth(tokens)).status_code, 409)
        self.put_in_quote(order_id)
        detail = self.client.get(f"/api/v1/orders/{order_id}", headers=self.auth(tokens)).json
        self.assertTrue(detail["can_answer_quote"])
        for body in ({}, {"total": 900}, {"total": [1500]}):         # a price the customer has not seen
            refused = self.client.post(f"/api/v1/orders/{order_id}/quote/accept", headers=self.auth(tokens), json=body)
            self.assertEqual((refused.status_code, refused.json["error"]["code"]), (409, "price_changed"))
        accepted = self.client.post(f"/api/v1/orders/{order_id}/quote/accept", headers=self.auth(tokens), json={"total": detail["total"]})
        self.assertEqual(accepted.json["status"], "payment")
        gateway = mock.Mock(configured=True)

        def create(checkout, request_id):
            return {"id": "p-1", "status": "pending", "paid": False, "metadata": {"checkout": checkout.key},
                    "amount": {"value": checkout.amount, "currency": "RUB"},
                    "confirmation": {"confirmation_url": "https://payment.example.org/c"}}
        gateway.create.side_effect = create
        with mock.patch.dict(app.config, PAYMENT_GATEWAY=gateway):
            response = self.client.post(f"/api/v1/orders/{order_id}/payment", headers=self.auth(tokens))
        self.assertEqual(response.json["confirmation_url"], "https://payment.example.org/c")

    def test_quote_change_and_reject(self):
        tokens = self.tokens()
        order_id = self.new_order(tokens).json["id"]
        self.put_in_quote(order_id)
        short = self.client.post(f"/api/v1/orders/{order_id}/quote/change", json={"comment": "x"}, headers=self.auth(tokens))
        self.assertEqual(short.status_code, 400)
        changed = self.client.post(f"/api/v1/orders/{order_id}/quote/change", json={"comment": "Need it cheaper"},
                                   headers=self.auth(tokens))
        self.assertEqual(changed.json["status"], "change_requested")
        self.put_in_quote(order_id)
        rejected = self.client.post(f"/api/v1/orders/{order_id}/quote/reject", headers=self.auth(tokens))
        self.assertEqual(rejected.json["status"], "cancelled")

    def test_cors_only_for_configured_dev_origins(self):
        response = self.client.options("/api/v1/orders", headers={"Origin": "https://evil.example"})
        self.assertNotIn("Access-Control-Allow-Origin", response.headers)
        with mock.patch.dict(os.environ, {"OFFICE_API_DEV_ORIGINS": "http://localhost:8081"}):
            allowed = self.client.options("/api/v1/orders", headers={"Origin": "http://localhost:8081"})
            other = self.client.get("/api/v1/catalog", headers={"Origin": "https://evil.example"})
        self.assertEqual(allowed.headers["Access-Control-Allow-Origin"], "http://localhost:8081")
        self.assertNotIn("Access-Control-Allow-Credentials", allowed.headers)
        self.assertNotIn("Access-Control-Allow-Origin", other.headers)

    def test_every_api_message_is_translated(self):
        import json
        import re
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent / "office_app_online"
        source = (root / "api.py").read_text(encoding="utf-8")
        messages = set(re.findall(r'error\("[a-z_]+", "([^"]+)"', source)) | set(re.findall(r'translate\("([^"]+)"\)', source))
        messages |= set(re.findall(r'\d{3}: "([^"a-z_][^"]*)"', source))
        for language in ("ru", "en"):
            table = json.loads((root / f"{language}.json").read_text(encoding="utf-8"))
            self.assertEqual([m for m in sorted(messages) if m not in table], [], language)

    def test_payment_without_gateway_is_a_clear_503(self):
        tokens = self.tokens()
        order_id = self.new_order(tokens).json["id"]
        self.put_in_quote(order_id)
        self.client.post(f"/api/v1/orders/{order_id}/quote/accept", headers=self.auth(tokens), json={"total": 1500})
        response = self.client.post(f"/api/v1/orders/{order_id}/payment", headers=self.auth(tokens))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["error"]["code"], "payment_unavailable")

    def test_result_not_ready_is_404(self):
        tokens = self.tokens()
        order_id = self.new_order(tokens).json["id"]
        self.assertEqual(self.client.get(f"/api/v1/orders/{order_id}/result", headers=self.auth(tokens)).status_code, 404)


if __name__ == "__main__":
    unittest.main()
