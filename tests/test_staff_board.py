import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import (
    Customer, RequestAssignment, RequestOptions, ServiceRequest, User, app, db,
)


class StaffBoardTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            pw = generate_password_hash("pw")
            db.session.add_all([User(username="lead", role="manager", password=pw),
                                User(username="clerk", role="user", password=pw)])
            db.session.commit()
            owner = Customer(name="Owner", phone="+7 (900) 000-00-01", password=pw)
            other = Customer(name="Other", phone="+7 (900) 000-00-02", password=pw)
            db.session.add_all([owner, other])
            order = ServiceRequest(customer=owner, service_type="ترجمة باسبور", status="جديد")
            order.options = RequestOptions(readiness="same_day", document_count=5)
            db.session.add(order)
            db.session.commit()
            self.order_id = order.id
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def login(self, name):
        self.client.post("/login", data={"identifier": name, "password": "pw"})
        with self.client.session_transaction() as s:
            s["order_csrf"] = "t"

    def test_board_requires_staff(self):
        self.assertEqual(self.client.get("/staff/board").status_code, 302)
        self.login("+7 (900) 000-00-01")
        self.assertEqual(self.client.get("/staff/board").status_code, 302)

    def test_board_shows_order_and_json_reports_new_order_alert(self):
        self.login("clerk")
        page = self.client.get("/staff/board").text
        self.assertIn(f"#{self.order_id}", page)
        state = self.client.get("/staff/board.json?since=0").json
        self.assertEqual([a["order"] for a in state["alerts"]], [self.order_id])
        self.assertEqual(self.client.get("/staff/board?fragment=1").status_code, 200)
        self.assertEqual(self.client.get("/staff/tasks").status_code, 200)
        self.client.post("/staff/alerts/read", data={"order_csrf": "t"})
        self.assertEqual(self.client.get("/staff/board.json").json["unread"], 0)

    def test_only_manager_assigns(self):
        self.login("clerk")
        self.assertEqual(self.client.post(f"/staff/orders/{self.order_id}/assign",
                                          data={"order_csrf": "t", "user_id": "2"}).status_code, 403)
        self.client.post("/logout")
        self.login("lead")
        with app.app_context():
            clerk_id = User.query.filter_by(username="clerk").one().id
        response = self.client.post(f"/staff/orders/{self.order_id}/assign",
                                    data={"order_csrf": "t", "user_id": str(clerk_id), "due_on": "2099-01-01"})
        self.assertEqual(response.status_code, 400)  # more than a year ahead
        from datetime import date
        self.client.post(f"/staff/orders/{self.order_id}/assign",
                         data={"order_csrf": "t", "user_id": str(clerk_id), "due_on": date.today().isoformat()})
        with app.app_context():
            self.assertEqual(db.session.get(RequestAssignment, self.order_id).user_id, clerk_id)

    def test_quote_estimate_uses_price_list_and_discount(self):
        with app.app_context(), app.test_request_context():
            from office_app_online.app import SERVICE_PRICES
            order = db.session.get(ServiceRequest, self.order_id)
            estimate = app.jinja_env.globals["quote_estimate"](order)
            price = SERVICE_PRICES["passport-translation"][0]
            subtotal = price * 5 + 2200 * 5
            self.assertEqual(estimate["total"], subtotal - round(subtotal * 0.1))

    def test_customer_sees_tracking_of_own_order_only(self):
        self.login("+7 (900) 000-00-01")
        page = self.client.get(f"/view_request/{self.order_id}").text
        self.assertIn("track-steps", page)
        self.assertNotIn("assign-form", page)
        self.client.post("/customer_logout")
        self.login("+7 (900) 000-00-02")
        self.assertEqual(self.client.get(f"/view_request/{self.order_id}").status_code, 302)


if __name__ == "__main__":
    unittest.main()
