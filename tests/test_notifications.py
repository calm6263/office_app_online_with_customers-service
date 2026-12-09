import os
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online import notify
from office_app_online.app import (
    Customer, CustomerMessage, RequestDetails, RequestWorkflow, ServiceRequest, Transaction, app, db,
)
from office_app_online.order_workflow import QUOTE, REVIEW, SHIPPED


class NotificationTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        os.environ.pop("OFFICE_SMTP_HOST", None)
        os.environ.pop("OFFICE_SMS_API_KEY", None)
        with app.app_context():
            db.create_all()
            order = ServiceRequest(customer=Customer(name="C", phone="guest:x"), service_type="ابوستيل", status=REVIEW)
            order.workflow = RequestWorkflow(contact_name="C", contact_email="c@example.org",
                                             contact_phone="8 900 000 00 21", delivery="mail")
            order.details = RequestDetails()
            order.transaction = Transaction(date="2026-11-30", time="10:00", user="s", client_name="C", services="[]",
                                            total=1500.0, paid_amount=0.0, remaining_amount=1500.0, is_pending=True)
            db.session.add(order)
            db.session.commit()
            self.order_id = order.id

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def move(self, status, tracking=None):
        with app.app_context():
            order = db.session.get(ServiceRequest, self.order_id)
            if tracking:
                order.details.tracking_number = tracking
            order.status = status
            db.session.commit()

    def test_quote_creates_email_and_sms_once_and_test_mode_does_not_send(self):
        self.move(QUOTE)
        self.move(REVIEW)
        self.move(QUOTE)
        with app.app_context():
            messages = CustomerMessage.query.order_by(CustomerMessage.channel).all()
            self.assertEqual([(m.channel, m.address) for m in messages], [("email", "c@example.org"), ("sms", "+79000000021")])
            self.assertEqual(notify.process_outbox(db, CustomerMessage, ServiceRequest), 2)
            self.assertEqual({m.status for m in CustomerMessage.query}, {"test"})
            self.assertIn("1 500", CustomerMessage.query.first().body)

    def test_shipping_message_contains_tracking_number(self):
        self.move(SHIPPED, tracking="RA123456789RU")
        with app.app_context():
            notify.process_outbox(db, CustomerMessage, ServiceRequest)
            self.assertIn("RA123456789RU", CustomerMessage.query.filter_by(channel="sms").one().body)

    def test_provider_failure_retries_with_backoff_then_fails(self):
        self.move(QUOTE)
        with app.app_context(), patch.object(notify, "send_sms", side_effect=OSError("down")):
            now = datetime.utcnow()
            for attempt in range(notify.MAX_ATTEMPTS):
                notify.process_outbox(db, CustomerMessage, ServiceRequest, now=now + timedelta(hours=attempt * 2))
            sms = CustomerMessage.query.filter_by(channel="sms").one()
            self.assertEqual((sms.status, sms.attempts, sms.error), ("failed", notify.MAX_ATTEMPTS, "OSError"))
            self.assertEqual(CustomerMessage.query.filter_by(channel="email").one().status, "test")

    def test_sms_rate_limit_per_number(self):
        with app.app_context():
            for index in range(notify.SMS_PER_NUMBER_PER_HOUR):
                db.session.add(CustomerMessage(request_id=self.order_id, channel="sms", address="+79000000021",
                                               kind=f"old{index}", status="sent", sent_at=datetime.utcnow()))
            db.session.commit()
        self.move(QUOTE)
        with app.app_context():
            notify.process_outbox(db, CustomerMessage, ServiceRequest)
            sms = CustomerMessage.query.filter_by(channel="sms", kind="quote").one()
            self.assertEqual((sms.status, sms.error), ("skipped", "rate limit"))


if __name__ == "__main__":
    unittest.main()
