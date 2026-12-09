import os
import unittest
from datetime import datetime, timedelta

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online.app import (
    Customer, OnlineCheckout, OrderEvent, ServiceRequest, StaffAlert, Transaction, User, app, db,
)
from office_app_online.order_workflow import PAYMENT, PRODUCTION


class FakeGateway:
    configured = True

    def __init__(self):
        self.payments = {}

    def remote(self, key, status="succeeded", payment_id="pay-1", amount="1500.00", refunded=None):
        payment = {"id": payment_id, "status": status, "paid": status == "succeeded",
                   "amount": {"value": amount, "currency": "RUB"}, "metadata": {"checkout": key}}
        if refunded:
            payment["refunded_amount"] = {"value": refunded, "currency": "RUB"}
        self.payments[payment_id] = payment
        return payment

    def get(self, payment_id):
        return self.payments[payment_id]

    def list_payments(self, created_since):
        return list(self.payments.values())


class PaymentReconciliationTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.previous = app.config["PAYMENT_GATEWAY"]
        self.gateway = app.config["PAYMENT_GATEWAY"] = FakeGateway()
        with app.app_context():
            db.create_all()
            db.session.add(User(username="clerk", role="user", password="x"))
            db.session.commit()
            order = ServiceRequest(customer=Customer(name="C", phone="guest:p"), service_type="ابوستيل", status=PAYMENT)
            order.transaction = Transaction(date="2026-11-30", time="10:00", user="clerk", client_name="C", services="[]",
                                            total=1500.0, paid_amount=0.0, remaining_amount=1500.0, is_pending=True)
            db.session.add(order)
            db.session.flush()
            self.checkout_created = datetime.utcnow() - timedelta(minutes=30)
            db.session.add(OnlineCheckout(transaction_id=order.transaction.id, amount="1500.00",
                                          created_at=self.checkout_created))
            db.session.commit()
            self.order_id, self.transaction_id = order.id, order.transaction.id
            self.key = db.session.get(OnlineCheckout, self.transaction_id).key

    def tearDown(self):
        app.config["PAYMENT_GATEWAY"] = self.previous
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def run_job(self, now=None):
        with app.app_context():
            return app.extensions["reconcile_payments"](now=now)

    def test_payment_with_unknown_id_is_found_and_completed(self):
        self.gateway.remote(self.key)
        self.assertEqual(self.run_job(), 1)
        with app.app_context():
            checkout = db.session.get(OnlineCheckout, self.transaction_id)
            self.assertEqual((checkout.state, checkout.provider_id), ("paid", "pay-1"))
            self.assertEqual(db.session.get(ServiceRequest, self.order_id).status, PRODUCTION)
            self.assertEqual(db.session.get(Transaction, self.transaction_id).remaining_amount, 0)

    def test_dead_attempt_expires_after_a_day_so_customer_can_retry(self):
        self.assertEqual(self.run_job(), 0)  # young and unknown: wait
        self.assertEqual(self.run_job(now=datetime.utcnow() + timedelta(days=2)), 1)
        with app.app_context():
            self.assertEqual(db.session.get(OnlineCheckout, self.transaction_id).state, "canceled")

    def test_missed_webhook_is_caught_for_known_payment(self):
        with app.app_context():
            db.session.get(OnlineCheckout, self.transaction_id).provider_id = "pay-1"
            db.session.commit()
        self.gateway.remote(self.key, status="pending")
        self.run_job()
        with app.app_context():
            self.assertEqual(db.session.get(OnlineCheckout, self.transaction_id).state, "pending")
        self.gateway.remote(self.key, status="succeeded")
        self.run_job()
        with app.app_context():
            self.assertEqual(db.session.get(OnlineCheckout, self.transaction_id).state, "paid")

    def test_wrong_amount_from_provider_is_not_accepted(self):
        self.gateway.remote(self.key, amount="1.00")
        self.run_job()
        with app.app_context():
            self.assertEqual(db.session.get(OnlineCheckout, self.transaction_id).state, "pending")

    def test_refund_webhook_records_event_and_alerts_staff_once(self):
        with app.app_context():
            db.session.get(OnlineCheckout, self.transaction_id).provider_id = "pay-1"
            db.session.commit()
        self.gateway.remote(self.key, refunded="1500.00")
        client = app.test_client()
        body = {"event": "refund.succeeded", "object": {"payment_id": "pay-1", "amount": {"value": "1.00"}}}
        self.assertEqual(client.post("/payments/yookassa/webhook", json=body).status_code, 200)
        client.post("/payments/yookassa/webhook", json=body)
        with app.app_context():
            self.assertEqual(OrderEvent.query.filter_by(request_id=self.order_id, note="refund:1500.00").count(), 1)
            self.assertEqual(StaffAlert.query.filter_by(request_id=self.order_id, kind="refund").count(), 1)


if __name__ == "__main__":
    unittest.main()
