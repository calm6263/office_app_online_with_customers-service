import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import (
    AuditLog, CatalogService, OrderEvent, ServiceRequest, StaffAlert, Transaction, User, app, db, format_ru_phone,
)

ADMIN_PAGES = ["/admin/", "/admin/?period=year", "/admin/reports", "/admin/reports?year=2025", "/admin/orders",
               "/admin/settings", "/admin/audit"] + [f"/admin/content/{e}" for e in
                                                     ("groups", "services", "offices", "articles", "faq")]


class AdminPanelTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            pw = generate_password_hash("pw")
            db.session.add_all([User(username="chief", role="admin", password=pw),
                                User(username="clerk", role="user", password=pw)])
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def login(self, name):
        self.client.post("/login", data={"identifier": name, "password": "pw"})
        with self.client.session_transaction() as s:
            s["order_csrf"] = "test-token"
        return "test-token"

    def test_admin_pages_require_admin_role(self):
        for path in ADMIN_PAGES:
            self.assertEqual(self.client.get(path).status_code, 302, path)
        self.login("clerk")
        for path in ADMIN_PAGES:
            self.assertEqual(self.client.get(path).status_code, 403, path)

    def test_admin_pages_open(self):
        self.login("chief")
        for path in ADMIN_PAGES:
            self.assertEqual(self.client.get(path).status_code, 200, path)

    def test_new_service_appears_on_public_site_and_price_edit_can_be_undone(self):
        token = self.login("chief")
        with app.app_context():
            group_id = str(db.session.execute(db.text("select id from service_group limit 1")).scalar())
        form = {"order_csrf": token, "slug": "sworn-test", "group_id": group_id, "name_ar": "خدمة اختبار",
                "name_ru": "Тестовая услуга", "name_en": "Test service", "price": "990", "unit": "page",
                "kind": "written", "icon": "star", "position": "1", "is_active": "on"}
        self.assertEqual(self.client.post("/admin/content/services/new", data=form).status_code, 303)
        self.client.post("/language", data={"language": "ru", "next": "/"})
        self.assertIn("Тестовая услуга", self.client.get("/services").text)
        self.assertEqual(self.client.get("/services/sworn-test").status_code, 200)
        with app.app_context():
            service = CatalogService.query.filter_by(slug="sworn-test").one()
        form.update(price="1500")
        self.client.post(f"/admin/content/services/{service.id}", data=form)
        self.assertIn("1 500", self.client.get("/services").text)
        with app.app_context():
            entry = AuditLog.query.filter_by(action="update").one()
            self.assertEqual(entry.changes["price"], [990, 1500])
        self.client.post(f"/admin/audit/{entry.id}/undo", data={"order_csrf": token})
        with app.app_context():
            self.assertEqual(CatalogService.query.filter_by(slug="sworn-test").one().price, 990)

    def test_hidden_service_disappears_and_cannot_be_ordered(self):
        token = self.login("chief")
        with app.app_context():
            service = CatalogService.query.filter_by(slug="apostille").one()
            data = {c.name: getattr(service, c.name) for c in CatalogService.__table__.columns}
        form = {k: str(v) for k, v in data.items() if v is not None and not isinstance(v, bool)}
        form.update(order_csrf=token, group_id=str(data["group_id"]))
        form.pop("is_active", None)
        self.client.post(f"/admin/content/services/{data['id']}", data=form)
        self.assertEqual(self.client.get("/services/apostille").status_code, 404)

    def test_service_with_orders_is_not_deleted(self):
        token = self.login("chief")
        with app.app_context():
            service = CatalogService.query.filter_by(slug="apostille").one()
            from office_app_online.app import Customer
            customer = Customer(name="Guest", phone="guest:1")
            db.session.add(ServiceRequest(customer=customer, service_type=service.name_ar, status="جديد"))
            db.session.commit()
            service_id = service.id
        self.client.post(f"/admin/content/services/{service_id}/delete", data={"order_csrf": token})
        with app.app_context():
            self.assertIsNotNone(db.session.get(CatalogService, service_id))

    def test_delete_requires_csrf(self):
        self.login("chief")
        with app.app_context():
            service_id = CatalogService.query.filter_by(slug="apostille").one().id
        self.assertEqual(self.client.post(f"/admin/content/services/{service_id}/delete").status_code, 400)

    def test_order_trace_and_staff_alert_on_new_order(self):
        with app.app_context():
            from office_app_online.app import Customer
            order = ServiceRequest(customer=Customer(name="G", phone="guest:2"), service_type="ابوستيل", status="جديد")
            db.session.add(order)
            db.session.commit()
            order.status = "بانتظار موافقة العميل"
            db.session.commit()
            events = OrderEvent.query.filter_by(request_id=order.id).order_by(OrderEvent.id).all()
            self.assertEqual([(e.from_status, e.to_status) for e in events],
                             [("", "جديد"), ("جديد", "بانتظار موافقة العميل")])
            self.assertEqual(StaffAlert.query.filter_by(request_id=order.id, kind="new").count(), 2)

    def test_settings_phone_is_normalised(self):
        token = self.login("chief")
        self.client.post("/admin/settings", data={"order_csrf": token, "phone": "8 900 123 45 67",
                                                  "email": "office@example.org", "hours": "9–18"})
        self.assertIn("+7 (900) 123-45-67", self.client.get("/contacts").text)
        self.assertEqual(format_ru_phone("+7 900 1234567"), "+7 (900) 123-45-67")
        self.assertIsNone(format_ru_phone("12345"))

    def test_reports_csv_escapes_formulas(self):
        self.login("chief")
        with app.app_context():
            from office_app_online.app import Customer
            db.session.add(ServiceRequest(customer=Customer(name="G", phone="guest:3"),
                                          service_type="=HYPERLINK(1)", status="جديد"))
            db.session.commit()
        body = self.client.get("/admin/reports.csv?kind=services").get_data(as_text=True)
        self.assertIn("'=HYPERLINK(1)", body)


if __name__ == "__main__":
    unittest.main()
