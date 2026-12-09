import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from sqlalchemy import event
from werkzeug.security import generate_password_hash

from office_app_online.app import (
    Customer, RequestLocation, RequestWorkflow, ServiceRequest, User, app, db,
)


class QueryCountGuardTest(unittest.TestCase):
    """Guard against N+1: list pages must not issue more queries when there are more orders."""

    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            db.session.add(User(username="chief", role="admin", password=generate_password_hash("pw")))
            self.customer = Customer(name="C", phone="+7 (900) 000-00-41", password=generate_password_hash("pw"))
            db.session.add(self.customer)
            db.session.commit()
            self.customer_id = self.customer.id

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def add_orders(self, count):
        with app.app_context():
            customer = db.session.get(Customer, self.customer_id)
            for _ in range(count):
                order = ServiceRequest(customer=customer, service_type="ابوستيل", status="جديد")
                order.workflow = RequestWorkflow(contact_name="C", contact_email="c@example.org", contact_phone="1", delivery="pickup")
                order.location = RequestLocation(city="moscow")
                db.session.add(order)
            db.session.commit()

    def queries(self, client, path):
        seen = []
        with app.app_context():
            engine = db.engine
        listener = lambda *args: seen.append(1)
        event.listen(engine, "before_cursor_execute", listener)
        try:
            self.assertEqual(client.get(path).status_code, 200)
        finally:
            event.remove(engine, "before_cursor_execute", listener)
        return len(seen)

    def test_list_pages_do_not_grow_with_orders(self):
        staff, customer = app.test_client(), app.test_client()
        with staff.session_transaction() as s:
            s["user"], s["user_session_version"] = "chief", 1
        with customer.session_transaction() as s:
            s["customer_id"] = self.customer_id
        self.add_orders(2)
        pages = [(staff, "/employee/requests"), (staff, "/staff/board"), (staff, "/admin/orders"),
                 (staff, "/admin/reports"), (staff, "/staff/customers"),
                 (staff, "/staff/follow-ups"), (staff, "/staff/leads"),
                 (staff, f"/staff/customers/{self.customer_id}"), (customer, "/customer_dashboard")]
        for client, path in pages:  # warm-up: first visit seeds the catalogue once
            client.get(path)
        before = [self.queries(c, p) for c, p in pages]
        self.add_orders(15)
        after = [self.queries(c, p) for c, p in pages]
        self.assertEqual(before, after, list(zip([p for _, p in pages], before, after)))


if __name__ == "__main__":
    unittest.main()
