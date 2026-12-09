"""Online payment through the customer's own pages and the provider's notifications (fake gateway, no network)."""
import os
import unittest
from datetime import datetime

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import Customer, OnlineCheckout, RequestWorkflow, ServiceRequest, Transaction, User, app, db
from office_app_online.order_workflow import PAYMENT, PRODUCTION
from office_app_online.payments import PaymentError


class FakeGateway:
    configured = True

    def __init__(self):
        self.payments, self.created, self.broken, self.amount = {}, 0, False, None

    def create(self, checkout, request_id):
        if self.broken:
            raise PaymentError("down")
        self.created += 1
        self.payments["pay-1"] = {
            "id": "pay-1", "status": "pending", "paid": False, "metadata": {"checkout": checkout.key},
            "amount": {"value": self.amount or checkout.amount, "currency": "RUB"},
            "confirmation": {"confirmation_url": "https://pay.example/1"}}
        return self.payments["pay-1"]

    def get(self, payment_id):
        if self.broken:
            raise PaymentError("down")
        return self.payments[payment_id]

    def settle(self, status="succeeded"):
        self.payments["pay-1"].update(status=status, paid=status == "succeeded")


class CheckoutPagesTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        previous = app.config["PAYMENT_GATEWAY"]
        self.addCleanup(app.config.update, PAYMENT_GATEWAY=previous)
        self.gateway = app.config["PAYMENT_GATEWAY"] = FakeGateway()
        with app.app_context():
            db.create_all()
            db.session.add(User(username="clerk", role="user", password="x"))
            owner, stranger = (Customer(name=n, phone=f"+7 (900) 000-00-0{i}", password=generate_password_hash("pw"))
                               for i, n in enumerate(("Owner", "Stranger")))
            order = ServiceRequest(customer=owner, service_type="ابوستيل", status=PAYMENT)
            order.workflow = RequestWorkflow(contact_name="O", contact_email="o@example.org", contact_phone="1",
                                             delivery="pickup", accepted_at=datetime(2030, 1, 1))
            order.transaction = Transaction(date="2030-01-01", time="10:00", user="clerk", client_name="O", services="[]",
                                            total=1500.0, paid_amount=0.0, remaining_amount=1500.0, is_pending=True)
            db.session.add_all([stranger, order])
            db.session.commit()
            self.order_id, self.transaction_id = order.id, order.transaction.id
            self.owner, self.stranger = (self.sign_in(c.id) for c in (owner, stranger))

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def sign_in(self, customer_id):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(customer_id=customer_id, customer_session_version=1, checkout_csrf="t")
        return client

    def pay(self, client=None, token="t"):
        return (client or self.owner).post(f"/requests/{self.order_id}/pay", data={"csrf_token": token})

    def notify(self, body=None):
        return app.test_client().post("/payments/yookassa/webhook", json=body or {
            "event": "payment.succeeded", "object": {"id": "pay-1", "status": "succeeded", "paid": True}}).status_code

    def state(self):
        with app.app_context():
            transaction = db.session.get(Transaction, self.transaction_id)
            checkout = db.session.get(OnlineCheckout, self.transaction_id)
            return (transaction.remaining_amount, db.session.get(ServiceRequest, self.order_id).status,
                    checkout.state if checkout else None)

    def test_two_clicks_make_one_payment_and_return_page_confirms_it(self):
        for _ in range(2):
            self.assertEqual(self.pay().location, "https://pay.example/1")
        self.assertEqual(self.gateway.created, 1)
        self.owner.get(f"/requests/{self.order_id}/payment-return")
        self.assertEqual(self.state(), (1500, PAYMENT, "pending"))
        self.gateway.settle()
        for _ in range(2):
            self.owner.get(f"/requests/{self.order_id}/payment-return")
        self.assertEqual(self.state(), (0, PRODUCTION, "paid"))
        self.assertEqual(self.pay().status_code, 409)           # already paid

    def test_forged_notification_does_not_pay_the_order(self):
        self.pay()
        self.assertEqual(self.notify(), 200)                     # body says «paid», the provider says «pending»
        self.assertEqual(self.state(), (1500, PAYMENT, "pending"))
        self.gateway.settle()
        self.assertEqual([self.notify(), self.notify()], [200, 200])
        self.assertEqual(self.state(), (0, PRODUCTION, "paid"))

    def test_cancelled_payment_can_be_tried_again(self):
        self.pay()
        self.gateway.settle("canceled")
        self.assertEqual(self.notify(), 200)
        self.assertEqual(self.state(), (1500, PAYMENT, "canceled"))
        self.assertEqual(self.pay().location, "https://pay.example/1")
        self.assertEqual(self.gateway.created, 2)

    def test_provider_failure_or_wrong_amount_changes_nothing(self):
        self.gateway.broken = True
        self.assertIn(f"/view_request/{self.order_id}", self.pay().location)
        self.gateway.broken, self.gateway.amount = False, "1.00"
        self.assertIn(f"/view_request/{self.order_id}", self.pay().location)
        self.assertEqual(self.state(), (1500, PAYMENT, "pending"))

    def test_payment_is_for_the_owner_with_a_valid_token_only(self):
        self.assertEqual(self.pay(self.stranger).status_code, 404)
        self.assertEqual(self.pay(app.test_client()).status_code, 400)
        self.assertEqual(self.pay(token="wrong").status_code, 400)
        self.assertEqual(self.gateway.created, 0)

    def test_malformed_notifications_are_refused(self):
        for body in ([], {"object": None}, {"object": {"id": 5}}, {"object": {"id": "x" * 65}},
                     {"event": "refund.succeeded", "object": {}}):
            self.assertEqual(app.test_client().post("/payments/yookassa/webhook", json=body).status_code, 400, body)
        self.assertEqual(self.notify({"object": {"id": "unknown"}}), 200)


if __name__ == "__main__":
    unittest.main()
