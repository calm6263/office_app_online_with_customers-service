"""Row-level security checks. Run against a migrated PostgreSQL database as the application role:
OFFICE_DATABASE_URI=postgresql+psycopg://<app role>@host/db python -m unittest tests.rls_check
"""
import os
import unittest
from datetime import date

from werkzeug.security import generate_password_hash

from office_app_online.app import (
    Customer, CustomerNote, CustomerTag, FollowUp, Lead, OrderEvent, RequestFile, RequestWorkflow, ServiceRequest, Transaction, User, app, db,
)


def as_identity(role, customer=""):
    db.session.execute(db.text("SELECT set_config('app.role', :r, true), set_config('app.customer_id', :c, true)"),
                       {"r": role, "c": str(customer)})


class RowLevelSecurityTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            role = db.session.execute(db.text("select rolsuper, rolbypassrls from pg_roles where rolname = current_user")).one()
            self.assertEqual(tuple(role), (False, False), "tests must run as the restricted application role")
            pw = generate_password_hash("pw")
            self.alice = Customer(name="Alice", phone="+7 (900) 111-11-11", password=pw)
            self.bob = Customer(name="Bob", phone="+7 (900) 222-22-22", password=pw)
            db.session.add_all([self.alice, self.bob, User(username="rls-staff", role="admin", password=pw)])
            for owner in (self.alice, self.bob):
                order = ServiceRequest(customer=owner, service_type="ابوستيل", status="جديد")
                order.workflow = RequestWorkflow(contact_name=owner.name, contact_email="x@example.org",
                                                 contact_phone=owner.phone, delivery="pickup")
                order.files = [RequestFile(file_path="transaction_files/x.pdf", file_type="pdf")]
                order.transaction = Transaction(date="2026-11-30", time="10:00", user="rls-staff", client_name=owner.name,
                                                services="[]", total=100.0, remaining_amount=100.0, paid_amount=0.0)
                db.session.add(order)
            db.session.commit()
            self.ids = {c.name: c.id for c in (self.alice, self.bob)}
            self.orders = {r.customer_id: r.id for r in ServiceRequest.query.all()}
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            for table in reversed(db.metadata.sorted_tables):
                if table.name != "alembic_version":
                    db.session.execute(table.delete())
            db.session.commit()

    def test_database_hides_other_customers_rows_even_for_raw_queries(self):
        with app.app_context():
            as_identity("customer", self.ids["Alice"])
            self.assertEqual({r.customer_id for r in ServiceRequest.query.all()}, {self.ids["Alice"]})
            self.assertEqual(RequestFile.query.count(), 1)
            self.assertEqual(Transaction.query.count(), 1)
            self.assertEqual(db.session.execute(db.text("select count(*) from request_workflow")).scalar(), 1)
            hidden = self.orders[self.ids["Bob"]]
            changed = db.session.execute(db.text("update service_request set status='x' where id=:i"), {"i": hidden}).rowcount
            self.assertEqual(changed, 0)
            db.session.rollback()
            as_identity("anon")
            self.assertEqual(ServiceRequest.query.count(), 0)
            self.assertEqual(OrderEvent.query.count(), 0)
            db.session.rollback()
            as_identity("staff")
            self.assertEqual(ServiceRequest.query.count(), 2)
            db.session.rollback()

    def test_internal_notes_are_visible_to_staff_only(self):
        with app.app_context():
            as_identity("staff")
            db.session.add(CustomerNote(customer_id=self.ids["Alice"], author="rls-staff", body="internal"))
            db.session.add(CustomerTag(customer_id=self.ids["Alice"], name="VIP"))
            db.session.add(FollowUp(customer_id=self.ids["Alice"], title="x", due_on=date.today(), created_by="rls-staff"))
            db.session.add(Lead(name="L", phone="+7 (900) 333-33-33", source="phone", consent_version="1", created_by="rls-staff"))
            db.session.commit()
            for role, customer in (("customer", self.ids["Alice"]), ("anon", "")):
                as_identity(role, customer)
                for table in (CustomerNote, CustomerTag, FollowUp, Lead):
                    self.assertEqual(table.query.count(), 0, (role, table.__name__))
                with self.assertRaises(Exception):
                    db.session.execute(db.text("insert into customer_note (customer_id, author, body, created_at) "
                                               "values (:c, 'x', 'x', now())"), {"c": self.ids["Alice"]})
                db.session.rollback()
            as_identity("staff")
            self.assertEqual(CustomerNote.query.count(), 1)
            db.session.rollback()

    def test_customer_cannot_insert_order_for_someone_else(self):
        with app.app_context():
            as_identity("customer", self.ids["Alice"])
            with self.assertRaises(Exception):
                db.session.execute(db.text("insert into service_request (customer_id, service_type, status) values (:c, 'x', 'جديد')"),
                                   {"c": self.ids["Bob"]})
            db.session.rollback()

    def test_http_flows_work_under_row_security(self):
        self.client.post("/login", data={"identifier": "+7 (900) 111-11-11", "password": "pw"})
        self.assertEqual(self.client.get(f"/view_request/{self.orders[self.ids['Alice']]}").status_code, 200)
        self.assertNotEqual(self.client.get(f"/view_request/{self.orders[self.ids['Bob']]}").status_code, 200)
        self.client.post("/customer_logout")
        guest = app.test_client()
        guest.get("/services")
        with guest.session_transaction() as s:
            token = s["order_csrf"]
        response = guest.post("/new_service_request", data={
            "order_csrf": token, "service_type": "أبوستيل وزارة العدل", "destination_country": "Италия",
            "name": "Guest", "phone": "+7 900 333 33 33", "email": "g@example.org", "consent": "on",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn("/view_request/", guest.get("/customer_dashboard").get_data(as_text=True))
        response = guest.post("/customer_register", data={"order_csrf": token, "name": "Guest", "phone": "+7 900 333 33 34",
                                                          "email": "g2@example.org", "password": "long-password-1", "consent": "on"})
        self.assertEqual(response.status_code, 302)
        staff = app.test_client()
        staff.post("/login", data={"identifier": "rls-staff", "password": "pw"})
        self.assertEqual(staff.get("/admin/orders").status_code, 200)
        with app.app_context():
            as_identity("system")
            self.assertEqual(ServiceRequest.query.count(), 3)
            new_owner = Customer.query.filter_by(phone="+7 (900) 333-33-34").one()
            self.assertEqual(ServiceRequest.query.filter_by(customer_id=new_owner.id).count(), 1)

    def test_mobile_api_under_row_security(self):
        tokens = self.client.post("/api/v1/auth/login", json={"phone": "+7 (900) 111-11-11", "password": "pw"}).json
        auth = {"Authorization": "Bearer " + tokens["access_token"]}
        listed = self.client.get("/api/v1/orders", headers=auth).json["orders"]
        self.assertEqual([o["id"] for o in listed], [self.orders[self.ids["Alice"]]])
        self.assertEqual(self.client.get(f"/api/v1/orders/{self.orders[self.ids['Bob']]}", headers=auth).status_code, 404)
        created = self.client.post("/api/v1/orders", headers=auth, content_type="multipart/form-data", data={
            "service": "apostille-justice", "destination_country": "Италия", "consent": "on", "city": "moscow"})
        self.assertEqual(created.status_code, 201, created.get_data(as_text=True))
        with app.app_context():
            as_identity("customer", self.ids["Bob"])
            self.assertEqual(ServiceRequest.query.count(), 1)   # Bob still sees only his own order


if __name__ == "__main__":
    unittest.main()
