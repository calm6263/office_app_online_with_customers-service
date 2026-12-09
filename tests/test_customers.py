import os
import unittest
from datetime import date, timedelta

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import (
    AuditLog, Company, CompanyMember, Customer, CustomerNote, CustomerTag, FollowUp, Lead, RequestWorkflow, ServiceRequest, Transaction, User, app, db,
)


class CustomersTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            pw = generate_password_hash("pw")
            db.session.add_all([User(username=name, role=role, password=pw)
                                for name, role in (("chief", "admin"), ("clerk", "user"), ("other", "user"))])
            anna = Customer(name="Anna", phone="+7 (900) 111-22-33", email="anna@example.org", password=pw)
            boris = Customer(name="Boris", phone="+7 (900) 444-55-66", password=pw)
            guest = Customer(name="Walk-in", phone="guest:0123456789abcd")
            empty = Customer(name="Leftover", phone="guest:ffffffffffffff")
            db.session.add_all([anna, boris, guest, empty])
            for owner, phone, paid, remaining in ((anna, "+7 (900) 111-22-33", 100, 250), (guest, "+7 (911) 777-88-99", 0, 0)):
                order = ServiceRequest(customer=owner, service_type="ابوستيل", status="جديد")
                order.workflow = RequestWorkflow(contact_name=owner.name, contact_email="x@example.org", contact_phone=phone, delivery="pickup")
                order.transaction = Transaction(date="2026-01-01", time="10:00", user="clerk", client_name=owner.name, services="[]",
                                                total=paid + remaining, paid_amount=paid, remaining_amount=remaining)
                db.session.add(order)
            db.session.add(CompanyMember(customer=boris, company=Company(name="Firm", inn="7700000000")))
            db.session.commit()
            self.ids = {c.name: c.id for c in (anna, boris, guest)}
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def login(self, name):
        with self.client.session_transaction() as s:
            s.clear()
            s["user"], s["user_session_version"], s["order_csrf"], s["locale"] = name, 1, "t", "en"

    def found(self, q="", kind=""):
        response = self.client.post(f"/staff/customers?kind={kind}", data={"order_csrf": "t", "q": q})
        self.assertEqual(response.status_code, 303)
        if q:
            self.assertNotIn(q, response.location)   # no personal data in URLs
        html = self.client.get(response.location).text
        return {name for name in ("Anna", "Boris", "Walk-in", "Leftover") if f"<bdi>{name}</bdi>" in html}

    def add_note(self, body="Prefers e-mail", customer="Anna"):
        return self.client.post(f"/staff/customers/{self.ids[customer]}/notes", data={"order_csrf": "t", "body": body})

    def test_only_staff_can_open(self):
        paths = ["/staff/customers", f"/staff/customers/{self.ids['Anna']}", "/staff/leads", "/staff/follow-ups"]
        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 302)
        with self.client.session_transaction() as s:
            s["customer_id"] = self.ids["Anna"]
        for path in paths:
            self.assertEqual(self.client.get(path).status_code, 302)

    def test_search_and_filters(self):
        self.login("clerk")
        self.assertEqual(self.found(), {"Anna", "Boris", "Walk-in"})
        self.assertEqual(self.found("ann"), {"Anna"})
        for phone in ("89001112233", "+7 900 111-22-33", "1112233"):
            self.assertEqual(self.found(phone), {"Anna"}, phone)
        self.assertEqual(self.found("9117778899"), {"Walk-in"})
        self.assertEqual(self.found("%"), set())
        for kind, names in (("registered", {"Anna", "Boris"}), ("guest", {"Walk-in"}), ("company", {"Boris"}), ("repeat", set()), ("inactive", set()),
                            ("debt", {"Anna"}), ("bad", {"Anna", "Boris", "Walk-in"})):
            self.assertEqual(self.found(kind=kind), names, kind)

    def test_customer_search_does_not_filter_leads(self):
        self.login("clerk")
        self.found("ann")
        self.assertIn('value="ann"', self.client.get("/staff/customers").text)
        self.assertNotIn('value="ann"', self.client.get("/staff/leads").text)

    def test_search_is_forgotten_after_logout(self):
        self.login("clerk")
        self.found("ann")
        self.client.post("/logout", data={"order_csrf": "t"})
        with self.client.session_transaction() as s:
            self.assertNotIn("customer_search", s)

    def test_card_shows_totals_and_escaped_note(self):
        self.login("clerk")
        self.add_note("<script>x</script>")
        html = self.client.get(f"/staff/customers/{self.ids['Anna']}").text
        self.assertIn("250 ₽", html)
        self.assertIn("&lt;script&gt;x", html)
        self.assertEqual(self.client.get("/staff/customers/99999").status_code, 404)

    def test_note_needs_text_and_csrf(self):
        self.login("clerk")
        self.add_note("  ")
        self.add_note("x" * 2001)
        self.client.post(f"/staff/customers/{self.ids['Anna']}/notes", data={"body": "no token"})
        with app.app_context():
            self.assertEqual(CustomerNote.query.count(), 0)

    def test_only_author_or_admin_deletes_note(self):
        self.login("clerk")
        self.add_note()
        self.add_note()
        with app.app_context():
            first, second = [n.id for n in CustomerNote.query.order_by(CustomerNote.id)]
        delete = lambda note: self.client.post(f"/staff/notes/{note}/delete", data={"order_csrf": "t"}).status_code
        self.login("other")
        self.assertEqual(delete(first), 403)
        self.login("clerk")
        self.assertEqual(delete(first), 303)
        self.login("chief")
        self.assertEqual(delete(second), 303)
        self.assertEqual(self.client.get("/admin/audit").status_code, 200)
        with app.app_context():
            self.assertEqual(CustomerNote.query.count(), 0)
            self.assertEqual([e.changes for e in AuditLog.query.filter_by(entity="customer_notes")], [{}, {}])

    def post(self, path, **data):
        return self.client.post(path, data={"order_csrf": "t", **data})

    def add_lead(self, phone="+7 922 000-11-22", **extra):
        return self.post("/staff/leads/new", **{"name": "Vera", "phone": phone, "source": "phone", "consent": "on", **extra})

    def test_tags_filter_customers(self):
        self.login("clerk")
        path = f"/staff/customers/{self.ids['Anna']}/tags"
        self.post(path, name=" VIP ")
        self.post(path, name="VIP")
        html = self.client.get("/staff/customers?tag=VIP").text
        self.assertIn("<bdi>Anna</bdi>", html)
        self.assertNotIn("<bdi>Boris</bdi>", html)
        self.assertEqual(self.post(path, name="x" * 31).status_code, 400)
        self.post(path, name="VIP", remove="1")
        with app.app_context():
            self.assertEqual(CustomerTag.query.count(), 0)

    def test_follow_up_is_listed_until_done(self):
        self.login("clerk")
        path = f"/staff/customers/{self.ids['Anna']}/follow-ups"
        self.post(path, title="Call back", due_on=date.today().isoformat())
        self.post(path, title="Past", due_on=(date.today() - timedelta(days=1)).isoformat())
        self.post(path, title="Bad date", due_on="x")
        for page in ("/staff/follow-ups", "/staff/tasks", f"/staff/customers/{self.ids['Anna']}"):
            self.assertIn("Call back", self.client.get(page).text, page)
        self.login("other")
        self.assertNotIn("Call back", self.client.get("/staff/follow-ups").text)
        self.assertIn("Call back", self.client.get("/staff/follow-ups?all=1").text)
        with app.app_context():
            item = FollowUp.query.one().id
        self.post(f"/staff/follow-ups/{item}/done")
        self.assertNotIn("Call back", self.client.get("/staff/follow-ups?all=1").text)

    def test_lead_needs_consent_and_is_not_duplicated(self):
        self.login("clerk")
        self.add_lead(consent="")
        self.add_lead(source="bad")
        with app.app_context():
            self.assertEqual(Lead.query.count(), 0)
        self.add_lead()
        self.add_lead(phone="89220001122")
        self.assertIn(f"/staff/customers/{self.ids['Anna']}", self.add_lead(phone="89001112233").location)
        with app.app_context():
            lead = Lead.query.one()
            self.assertEqual(lead.phone, "+7 (922) 000-11-22")
            self.assertTrue(lead.consent_version)
        self.assertIn("Vera", self.client.get("/staff/leads?status=new").text)
        self.assertNotIn("<bdi>Vera</bdi>", self.client.get("/staff/leads?status=lost").text)

    def test_lead_history_moves_to_customer_card(self):
        self.login("clerk")
        self.add_lead()
        with app.app_context():
            lead = Lead.query.one().id
        self.post(f"/staff/leads/{lead}/notes", body="Asked for a price", kind="call")
        self.post(f"/staff/leads/{lead}/follow-ups", title="Send offer", due_on=date.today().isoformat())
        self.assertIn("Asked for a price", self.client.get(f"/staff/leads/{lead}").text)
        self.post(f"/staff/leads/{lead}/status", status="won")   # nobody with this phone yet
        with app.app_context():
            self.assertEqual(Lead.query.one().status, "new")
            db.session.add(Customer(name="Vera", phone="+7 (922) 000-11-22"))
            db.session.commit()
        card = self.post(f"/staff/leads/{lead}/status", status="won").location
        html = self.client.get(card).text
        self.assertIn("Asked for a price", html)
        self.assertIn("Send offer", html)
        self.assertEqual(self.client.get(f"/staff/leads/{lead}").status_code, 200)

    def test_only_admin_erases_lead(self):
        self.login("clerk")
        self.add_lead()
        with app.app_context():
            lead = Lead.query.one().id
        self.post(f"/staff/leads/{lead}/notes", body="x")
        self.assertEqual(self.post(f"/staff/leads/{lead}/delete").status_code, 403)
        self.login("chief")
        self.assertEqual(self.post(f"/staff/leads/{lead}/delete").status_code, 303)
        with app.app_context():
            self.assertEqual((Lead.query.count(), CustomerNote.query.count()), (0, 0))

    def test_notes_follow_guest_who_registers(self):
        self.login("clerk")
        self.add_note(customer="Walk-in")
        visitor = app.test_client()
        with visitor.session_transaction() as s:
            s["guest_customer_id"], s["order_csrf"] = self.ids["Walk-in"], "t"
        visitor.post("/customer_register", data={"order_csrf": "t", "name": "Walk-in", "phone": "+7 911 777-88-99",
                                                 "email": "w@example.org", "password": "long-password", "consent": "on"})
        with app.app_context():
            account = Customer.query.filter_by(phone="+7 (911) 777-88-99").one()
            self.assertEqual(CustomerNote.query.one().customer_id, account.id)


if __name__ == "__main__":
    unittest.main()
