import os
import unittest
from datetime import date, datetime

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import (
    Company, Customer, Invoice, RequestLanguages, ServiceRequest, Transaction, User, app, db,
)


def order(customer, status, amount, when):
    o = ServiceRequest(customer=customer, service_type="ترجمة باسبور", status=status, request_date=when)
    o.transaction = Transaction(date=when.strftime("%Y-%m-%d"), time="10:00", user="chief", client_name=customer.name,
                                services="[]", total=amount, paid_amount=0.0, remaining_amount=amount,
                                payment_status="لاحقاً", payment_method="كاش", is_pending=True)
    o.languages = RequestLanguages(source_codes=["ar"], target_codes=["ru"])
    return o


class CompanyInvoiceTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            pw = generate_password_hash("pw")
            db.session.add(User(username="chief", role="admin", password=pw))
            employee = Customer(name="Employee", phone="+7 (900) 000-00-11", password=pw)
            outsider = Customer(name="Outsider", phone="+7 (900) 000-00-12", password=pw)
            db.session.add_all([employee, outsider, Company(name="ООО Пример", inn="7700000001"),
                                Company(name="ООО Другое", inn="7700000002")])
            month = datetime(2026, 10, 15, 12)
            db.session.add_all([order(employee, "مكتمل", 1000.0, month), order(employee, "قيد التنفيذ", 500.0, month),
                                order(employee, "بانتظار موافقة العميل", 900.0, month),
                                order(outsider, "مكتمل", 700.0, month)])
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def login(self, who):
        self.client.post("/login", data={"identifier": who, "password": "pw"})
        with self.client.session_transaction() as s:
            s["order_csrf"] = "t"

    def test_invoice_covers_only_member_orders_in_work_once_and_payment_settles(self):
        self.login("chief")
        self.client.post("/admin/companies/1/members", data={"order_csrf": "t", "phone": "8 900 000 00 11"})
        response = self.client.post("/admin/invoices", data={"order_csrf": "t", "company_id": "1", "month": "2026-10"})
        self.assertEqual(response.status_code, 303)
        with app.app_context():
            invoice = Invoice.query.one()
            self.assertEqual(float(invoice.total), 1500.0)
            self.assertEqual(len(invoice.lines), 2)
        self.client.post("/admin/invoices", data={"order_csrf": "t", "company_id": "1", "month": "2026-10"})
        with app.app_context():
            self.assertEqual(Invoice.query.count(), 1)
        self.assertIn("Счёт на оплату", self.client.get("/admin/invoices/1").text)
        self.assertIn("Акт оказанных услуг", self.client.get("/admin/invoices/1?doc=act").text)
        self.client.post("/admin/invoices/1/paid", data={"order_csrf": "t"})
        self.assertEqual(self.client.post("/admin/invoices/1/paid", data={"order_csrf": "t"}).status_code, 409)
        with app.app_context():
            self.assertTrue(Invoice.query.one().is_paid)
            self.assertEqual(sum(t.remaining_amount for t in Transaction.query.filter(Transaction.client_name == "Employee")), 900.0)

    def test_company_customer_sees_only_own_invoices(self):
        self.login("chief")
        self.client.post("/admin/companies/1/members", data={"order_csrf": "t", "phone": "+7 (900) 000-00-11"})
        self.client.post("/admin/invoices", data={"order_csrf": "t", "company_id": "1", "month": "2026-10"})
        self.client.post("/logout")
        self.login("+7 (900) 000-00-12")
        self.assertEqual(self.client.get("/account/invoices").status_code, 404)
        self.assertEqual(self.client.get("/account/invoices/1").status_code, 404)
        self.client.post("/customer_logout")
        self.login("+7 (900) 000-00-11")
        self.assertEqual(self.client.get("/account/invoices").status_code, 200)
        self.assertEqual(self.client.get("/account/invoices/1").status_code, 200)

    def test_bad_inn_rejected_and_reorder_prefills_languages(self):
        self.login("chief")
        response = self.client.post("/admin/content/companies/new", data={"order_csrf": "t", "name": "X", "inn": "12"})
        self.assertEqual(response.status_code, 400)
        self.client.post("/logout")
        self.login("+7 (900) 000-00-11")
        page = self.client.get("/new_service_request?service=passport-translation&repeat=1").text
        self.assertIn('value="ar" checked', page)
        self.assertIn("/new_service_request?service=passport-translation&amp;repeat=1", self.client.get("/customer_dashboard").text)


if __name__ == "__main__":
    unittest.main()
