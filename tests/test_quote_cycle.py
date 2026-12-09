import os
import threading
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import Customer, OrderEvent, QuoteVersion, ServiceRequest, Transaction, User, app, db
from office_app_online.order_workflow import CANCELLED, CHANGE_REQUESTED, QUOTE
from office_app_online.payments import lock_checkout_changes


class QuoteCycleTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            pw = generate_password_hash("pw")
            db.session.add(User(username="clerk", role="user", password=pw))
            db.session.commit()
            customer = Customer(name="Owner", phone="+7 (900) 000-00-05", password=pw)
            order = ServiceRequest(customer=customer, service_type="ترجمة باسبور", status=QUOTE)
            order.transaction = Transaction(date="2026-11-30", time="10:00", user="clerk", client_name="Owner",
                                            services="[]", total=1000.0, remaining_amount=1000.0, paid_amount=0.0,
                                            payment_status="لاحقاً", payment_method="كاش", is_pending=True)
            from office_app_online.app import RequestWorkflow
            order.workflow = RequestWorkflow(contact_name="Owner", contact_email="o@example.org",
                                             contact_phone="+7 900", delivery="pickup")
            db.session.add(order)
            db.session.commit()
            self.order_id = order.id
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def as_user(self, identifier):
        self.client.post("/login", data={"identifier": identifier, "password": "pw"})
        with self.client.session_transaction() as s:
            s["order_csrf"] = "t"

    def test_price_changed_at_the_same_moment_is_not_accepted(self):
        """Staff change the price while the customer accepts the old one: the customer waits and must look again."""
        with app.app_context():
            if db.engine.dialect.name != "postgresql":
                self.skipTest("needs two real connections")
        self.as_user("+7 (900) 000-00-05")
        accept = threading.Thread(target=self.client.post, args=(f"/requests/{self.order_id}/accept-quote",),
                                  kwargs={"data": {"order_csrf": "t", "seen_total": "1000.00"}})
        with app.app_context():
            lock_checkout_changes(db)
            db.session.get(ServiceRequest, self.order_id).transaction.total = 1500.0
            db.session.flush()
            accept.start()
            accept.join(1)
            db.session.commit()
        accept.join(10)
        with app.app_context():
            order = db.session.get(ServiceRequest, self.order_id)
            self.assertEqual((order.status, float(order.transaction.total)), (QUOTE, 1500.0))

    def test_change_request_then_revised_quote_then_accept_keeps_versions(self):
        self.as_user("+7 (900) 000-00-05")
        self.client.post(f"/requests/{self.order_id}/request-change", data={"order_csrf": "t", "comment": "Нужно дешевле"})
        with app.app_context():
            self.assertEqual(db.session.get(ServiceRequest, self.order_id).status, CHANGE_REQUESTED)
            event = OrderEvent.query.filter_by(request_id=self.order_id, to_status=CHANGE_REQUESTED).one()
            self.assertEqual(event.note, "Нужно дешевле")
        self.client.post("/customer_logout")
        self.as_user("clerk")
        self.client.post(f"/requests/{self.order_id}/revise-quote", data={"order_csrf": "t", "total": "800"})
        self.client.post("/logout")
        self.as_user("+7 (900) 000-00-05")
        for seen in ("1000.00", "nan", "x", ""):      # the page was opened before the price changed, or a broken value
            self.client.post(f"/requests/{self.order_id}/accept-quote", data={"order_csrf": "t", "seen_total": seen})
            with app.app_context():
                self.assertEqual(db.session.get(ServiceRequest, self.order_id).status, QUOTE)
        self.assertIn('name="seen_total" value="800', self.client.get(f"/view_request/{self.order_id}").text)
        self.client.post(f"/requests/{self.order_id}/accept-quote", data={"order_csrf": "t", "seen_total": "800.00"})
        with app.app_context():
            versions = QuoteVersion.query.filter_by(request_id=self.order_id).order_by(QuoteVersion.id).all()
            self.assertEqual([(float(v.total), v.accepted) for v in versions], [(1000.0, False), (800.0, True)])

    def test_reject_cancels_and_clears_debt(self):
        self.as_user("+7 (900) 000-00-05")
        self.client.post(f"/requests/{self.order_id}/reject-quote", data={"order_csrf": "t"})
        with app.app_context():
            order = db.session.get(ServiceRequest, self.order_id)
            self.assertEqual(order.status, CANCELLED)
            self.assertFalse(order.transaction.is_pending)
            self.assertEqual(order.transaction.remaining_amount, 0)

    def test_other_customer_cannot_reject(self):
        with app.app_context():
            db.session.add(Customer(name="Other", phone="+7 (900) 000-00-06", password=generate_password_hash("pw")))
            db.session.commit()
        self.as_user("+7 (900) 000-00-06")
        self.assertEqual(self.client.post(f"/requests/{self.order_id}/reject-quote",
                                          data={"order_csrf": "t"}).status_code, 404)

    def test_change_needs_a_comment_and_only_from_quote_stage(self):
        self.as_user("+7 (900) 000-00-05")
        self.client.post(f"/requests/{self.order_id}/request-change", data={"order_csrf": "t", "comment": ""})
        with app.app_context():
            self.assertEqual(db.session.get(ServiceRequest, self.order_id).status, QUOTE)
        self.client.post(f"/requests/{self.order_id}/reject-quote", data={"order_csrf": "t"})
        self.assertEqual(self.client.post(f"/requests/{self.order_id}/request-change",
                                          data={"order_csrf": "t", "comment": "late"}).status_code, 409)


class BankQrTest(QuoteCycleTest):
    def set_requisites(self, **override):
        from office_app_online.app import SiteSetting
        values = {"payee": "ООО Тест", "inn": "7700000000", "kpp": "770001001", "bank": "Банк", "bic": "044500000",
                  "account": "40702810000000000000", "corr_account": "30101810000000000000"}
        values.update(override)
        with app.app_context():
            for key, value in values.items():
                db.session.merge(SiteSetting(key=key, value=value))
            db.session.commit()

    def test_qr_shown_after_acceptance_when_requisites_complete(self):
        self.as_user("+7 (900) 000-00-05")
        self.client.post(f"/requests/{self.order_id}/accept-quote", data={"order_csrf": "t", "seen_total": "1000.00"})
        self.assertNotIn("bank-qr", self.client.get(f"/view_request/{self.order_id}").text)
        self.set_requisites()
        page = self.client.get(f"/view_request/{self.order_id}").text
        self.assertIn("bank-qr", page)
        self.assertIn("<svg", page)
        with app.app_context(), app.test_request_context():
            from office_app_online.app import payment_qr_svg
            self.assertIsNotNone(payment_qr_svg(db.session.get(ServiceRequest, self.order_id)))

    def test_admin_rejects_malformed_inn(self):
        with app.app_context():
            db.session.add(User(username="chief", role="admin", password=generate_password_hash("pw")))
            db.session.commit()
        self.as_user("chief")
        self.client.post("/admin/settings", data={"order_csrf": "t", "inn": "12ab", "phone": "", "email": "", "hours": "x"})
        with app.app_context():
            from office_app_online.app import SiteSetting
            self.assertIsNone(db.session.get(SiteSetting, "inn"))



class WorkStageTest(QuoteCycleTest):
    def test_staff_sets_stage_customer_sees_it(self):
        with app.app_context():
            order = db.session.get(ServiceRequest, self.order_id)
            order.status = "قيد التنفيذ"
            db.session.commit()
        self.as_user("+7 (900) 000-00-05")
        self.assertEqual(self.client.post(f"/requests/{self.order_id}/work-stage",
                                          data={"order_csrf": "t", "stage": "layout"}).status_code, 302)
        self.client.post("/customer_logout")
        self.as_user("clerk")
        self.assertEqual(self.client.post(f"/requests/{self.order_id}/work-stage",
                                          data={"order_csrf": "t", "stage": "bogus"}).status_code, 400)
        self.client.post(f"/requests/{self.order_id}/work-stage", data={"order_csrf": "t", "stage": "proofreading"})
        self.client.post("/logout")
        self.as_user("+7 (900) 000-00-05")
        page = self.client.get(f"/view_request/{self.order_id}").text
        self.assertIn('class="is-current">', page)
        with app.app_context():
            self.assertEqual(OrderEvent.query.filter_by(request_id=self.order_id, note="stage:proofreading").count(), 1)


if __name__ == "__main__":
    unittest.main()
