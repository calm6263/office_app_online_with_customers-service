"""Regression guards for problem classes met in earlier projects (race on registration, template syntax
leaking into pages, a background worker that dies unnoticed)."""
import os
import unittest
from datetime import datetime, timedelta
from unittest import mock

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online import app as app_module
from office_app_online.app import (
    Customer, CustomerMessage, ServiceRequest, User, WorkerHeartbeat, app, db, record_worker_heartbeat,
)


class HardeningLessonsTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            db.session.add(User(username="chief", role="admin", password=generate_password_hash("pw-123456")))
            db.session.commit()
        self.client = app.test_client()
        self.alive_file = os.path.join(os.path.dirname(__file__), ".worker-alive-test")
        os.environ["OFFICE_WORKER_ALIVE_FILE"] = self.alive_file

    def tearDown(self):
        os.environ.pop("OFFICE_WORKER_ALIVE_FILE", None)
        if os.path.exists(self.alive_file):
            os.remove(self.alive_file)
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def test_simultaneous_registration_with_same_number_is_not_a_500(self):
        with app.app_context():
            db.session.add(Customer(name="First", phone="+7 (900) 444-55-66", password="x"))
            db.session.commit()
        # the duplicate check runs before the other request committed: simulate it by hiding the row
        hidden = mock.MagicMock()
        hidden.filter_by.return_value.first.return_value = None
        with app.app_context(), mock.patch.object(app_module.Customer, "query", hidden):
            response = self.client.post("/customer_register", data={
                "name": "Second", "phone": "+7 900 444 55 66", "email": "second@example.com",
                "password": "long-password-1", "consent": "on",
            })
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertEqual(Customer.query.filter_by(phone="+7 (900) 444-55-66").count(), 1)

    def test_no_template_syntax_leaks_into_pages(self):
        public = ["/", "/services", "/prices", "/about", "/business", "/faq", "/contacts", "/privacy", "/login",
                  "/customer_register", "/forgot-password", "/news", "/payment-delivery"]
        with self.client.session_transaction() as session:
            session["user"] = "chief"
            session["user_session_version"] = 1
        staff = ["/employee/requests", "/staff/board", "/staff/tasks", "/manage_users", "/security", "/admin/"]
        for path in public + staff:
            response = self.client.get(path)
            if response.status_code != 200:
                continue
            html = response.get_data(as_text=True)
            for marker in ("{{", "{%", "{#", "%}", "#}"):
                self.assertNotIn(marker, html, f"{marker} leaked on {path}")

    def test_worker_probe_reports_dead_or_stuck_worker(self):
        self.assertEqual(self.client.get("/healthz/worker").status_code, 503)   # never ran
        with app.app_context():
            record_worker_heartbeat()
        self.assertTrue(os.path.exists(self.alive_file))
        self.assertEqual(self.client.get("/healthz/worker").status_code, 200)
        with app.app_context():
            db.session.get(WorkerHeartbeat, "notifications").beat_at = datetime.utcnow() - timedelta(minutes=10)
            db.session.commit()
        self.assertEqual(self.client.get("/healthz/worker").status_code, 503)   # heartbeat too old

    def test_worker_probe_reports_stuck_outbox(self):
        with app.app_context():
            customer = Customer(name="Client", phone="+7 (900) 777-88-99")
            order = ServiceRequest(customer=customer, service_type="ترجمة مستندات")
            db.session.add(order)
            db.session.flush()
            old = datetime.utcnow() - timedelta(minutes=30)
            db.session.add(CustomerMessage(request_id=order.id, channel="email", kind="ready", address="c@example.com",
                                           status="pending", created_at=old, next_attempt_at=old))
            db.session.commit()
            record_worker_heartbeat()
        response = self.client.get("/healthz/worker")
        self.assertEqual(response.status_code, 503)
        self.assertGreater(response.json["backlog_age"], 15 * 60)

    def test_worker_probe_is_internal_only(self):
        response = self.client.get("/healthz/worker", headers={"X-Forwarded-For": "203.0.113.5"})
        self.assertEqual(response.status_code, 404)

    def test_sitemap_lists_public_pages_only_and_robots_points_to_it(self):
        with mock.patch.dict(os.environ, {"OFFICE_PUBLIC_URL": "https://glagol.example"}):
            sitemap = self.client.get("/sitemap.xml", headers={"Host": "evil.example"})
            robots = self.client.get("/robots.txt").get_data(as_text=True)
        xml = sitemap.get_data(as_text=True)
        self.assertEqual(sitemap.mimetype, "application/xml")
        self.assertIn("<loc>https://glagol.example/services</loc>", xml)
        self.assertIn("https://glagol.example/cities/moscow", xml)
        self.assertNotIn("evil.example", xml)
        for private in ("/admin", "/staff", "/security", "/api/", "/customer_dashboard", "/login"):
            self.assertNotIn("glagol.example" + private, xml)
            self.assertIn("Disallow: " + private, robots)
        self.assertIn("Sitemap: https://glagol.example/sitemap.xml", robots)

    def sms_messages(self, count, status="pending", sent=False):
        with app.app_context():
            customer = Customer(name="Client", phone="+7 (900) 777-00-0%d" % count)
            now = datetime.utcnow()
            for i in range(count):
                order = ServiceRequest(customer=customer, service_type="ترجمة مستندات")
                db.session.add(order)
                db.session.flush()   # one message of a kind per order (unique outbox key)
                db.session.add(CustomerMessage(request_id=order.id, channel="sms", kind="ready",
                                               address=f"+7900111{i:04d}", status="sent" if sent else status,
                                               sent_at=now if sent else None, next_attempt_at=now))
            db.session.commit()

    def test_sms_daily_cap_stops_paid_messages(self):
        from office_app_online import notify
        self.sms_messages(3, sent=True)
        self.sms_messages(2)
        with mock.patch.dict(os.environ, {"OFFICE_SMS_DAILY_LIMIT": "3"}), mock.patch.object(notify, "send_sms") as sender:
            with app.app_context():
                notify.process_outbox(db, CustomerMessage, ServiceRequest)
                skipped = CustomerMessage.query.filter_by(error="daily cap").count()
        sender.assert_not_called()
        self.assertEqual(skipped, 2)

    def test_spend_probe_warns_at_80_percent(self):
        self.sms_messages(4, sent=True)
        with mock.patch.dict(os.environ, {"OFFICE_SMS_DAILY_LIMIT": "10"}):
            self.assertEqual(self.client.get("/healthz/spend").status_code, 200)
        with mock.patch.dict(os.environ, {"OFFICE_SMS_DAILY_LIMIT": "5"}):
            response = self.client.get("/healthz/spend")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json["status"], "near_limit")
        self.assertEqual(self.client.get("/healthz/spend", headers={"X-Forwarded-For": "1.2.3.4"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
