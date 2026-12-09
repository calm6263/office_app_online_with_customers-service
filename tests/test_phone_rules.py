import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online.app import Customer, RequestWorkflow, app, canonical_phone, db


class PhoneRulesTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def register(self, phone):
        return self.client.post("/customer_register", data={
            "name": "Анна", "phone": phone, "email": "a@example.org", "password": "long-password", "consent": "on"})

    def test_canonical_forms(self):
        for raw in ("8 900 123 45 67", "+7 (900) 123-45-67", "9001234567", "7-900-123-45-67"):
            self.assertEqual(canonical_phone(raw), "+7 (900) 123-45-67", raw)
        self.assertEqual(canonical_phone("  +1 202   555 0143 "), "+1 202 555 0143")

    def test_register_in_one_format_login_in_another(self):
        self.register("8 900 123 45 67")
        with app.app_context():
            self.assertEqual(Customer.query.one().phone, "+7 (900) 123-45-67")
        response = self.client.post("/login", data={"identifier": "+7 900 1234567", "password": "long-password"})
        self.assertEqual(response.location, "/customer_dashboard")

    def test_duplicate_number_in_other_format_is_not_revealed(self):
        first = self.register("+7 (900) 123-45-67")
        second = self.register("89001234567")
        self.assertEqual((first.status_code, first.location), (second.status_code, second.location))
        with app.app_context():
            self.assertEqual(Customer.query.count(), 1)

    def test_guest_order_stores_canonical_contact_phone(self):
        self.client.get("/services")
        with self.client.session_transaction() as s:
            token = s["order_csrf"]
        self.client.post("/new_service_request", data={
            "order_csrf": token, "service_type": "أبوستيل وزارة العدل", "destination_country": "Италия",
            "name": "Гость", "phone": "9001112233", "email": "g@example.org", "consent": "on"})
        with app.app_context():
            self.assertEqual(RequestWorkflow.query.one().contact_phone, "+7 (900) 111-22-33")


if __name__ == "__main__":
    unittest.main()
