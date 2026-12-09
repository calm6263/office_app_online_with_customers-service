"""Staff money pages: transactions, expenses and user accounts, through the same URLs the pages use."""
import io
import json
import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.security import generate_password_hash

from office_app_online.app import Expense, Notification, Transaction, TransactionFile, User, app, db

SERVICE, OTHER = "ابوستيل", "ترجمة باسبور"


class FinanceRoutesTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            db.session.add_all([User(username=name, role=role, password=generate_password_hash("pw-123456"))
                                for name, role in (("chief", "admin"), ("clerk", "user"), ("other", "user"))])
            db.session.commit()
        self.chief, self.clerk, self.other = (self.sign_in(name) for name in ("chief", "clerk", "other"))

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()
            db.engine.dispose()

    def sign_in(self, name):
        client = app.test_client()
        with client.session_transaction() as session:
            session.update(user=name, user_session_version=1)
        return client

    def form(self, **changes):
        data = {"services[]": [SERVICE], f"price_{SERVICE}": "1500", "quantity": "2", "client_name": "Демо",
                "phone": "+7 900 000 00 01", "office_location": "Москва", "payment_status": "لاحقاً", "payment_method": "كاش"}
        return {**data, **changes}

    def rows(self):
        with app.app_context():
            return Transaction.query.order_by(Transaction.id).all()

    def add(self, **changes):
        self.clerk.post("/add_transaction", data=self.form(**changes))
        return self.rows()[-1]

    def test_total_paid_and_debt_for_each_payment_kind(self):
        for status, sent, paid, debt in (("مدفوعة", "", 3000, 0), ("لاحقاً", "", 0, 3000), ("تقسيط", "1000", 1000, 2000)):
            row = self.add(payment_status=status, paid_amount=sent or "0")
            self.assertEqual((row.total, row.paid_amount, row.remaining_amount), (3000, paid, debt), status)

    def test_invalid_money_is_never_saved(self):
        bad = [{f"price_{SERVICE}": price} for price in ("nan", "inf", "-5", "0", "abc", "")]
        bad += [{"quantity": "0"}, {"quantity": "-1"}, {"payment_status": "تقسيط", "paid_amount": "3001"},
                {"payment_status": "تقسيط", "paid_amount": "nan"}, {"client_name": ""}, {"payment_status": "?"}, {"services[]": []}]
        for change in bad:
            self.assertEqual(self.clerk.post("/add_transaction", data=self.form(**change)).status_code, 302, change)
            self.assertEqual(self.rows(), [], change)
        self.assertEqual(self.clerk.post("/add_transaction", data=self.form(**{"services[]": ["чужая"]})).status_code, 400)

    def test_edit_replaces_the_transaction_and_keeps_its_files(self):
        row = self.add(document_files=(io.BytesIO(b"%PDF-1.4\n%%EOF\n"), "scan.pdf"))
        with app.app_context():
            self.assertEqual(TransactionFile.query.filter_by(transaction_id=row.id).count(), 1)
        self.assertEqual(self.clerk.get(f"/edit_transaction/{row.id}").status_code, 200)
        self.clerk.post(f"/edit_transaction/{row.id}", data=self.form(**{f"price_{SERVICE}": "2000", "payment_status": "مدفوعة"}))
        edited, = self.rows()
        self.assertEqual((edited.total, edited.remaining_amount, edited.is_edit), (4000, 0, True))
        with app.app_context():
            self.assertEqual([f.transaction_id for f in TransactionFile.query.all()], [edited.id])

    def test_rejected_edit_leaves_the_original_untouched(self):
        row = self.add()
        for change in ({f"price_{SERVICE}": "nan"}, {f"price_{SERVICE}": "-1"}, {"quantity": "0"}, {"quantity": "x"},
                       {"payment_status": "تقسيط", "paid_amount": "99999"}):
            response = self.clerk.post(f"/edit_transaction/{row.id}", data=self.form(**change))
            self.assertIn(response.status_code, (200, 302), change)
            kept, = self.rows()
            self.assertEqual((kept.id, kept.total), (row.id, 3000), change)

    def test_mark_paid_complete_service_and_complete_all(self):
        row = self.add(**{"services[]": [SERVICE, OTHER], f"price_{OTHER}": "500"})
        self.clerk.post(f"/update_to_paid/{row.id}")
        paid, = self.rows()
        self.assertEqual((paid.paid_amount, paid.remaining_amount, paid.is_pending), (4000, 0, False))
        self.assertEqual(self.clerk.post(f"/complete_service/{row.id}/{SERVICE}").status_code, 302)   # no Referer header
        states = {s["name"]: s["status"] for s in json.loads(self.rows()[0].services)}
        self.assertEqual(states, {SERVICE: "تم الإنجاز", OTHER: "قيد التنفيذ"})
        self.clerk.post(f"/complete_transaction/{row.id}")
        self.assertEqual(self.rows()[0].status, "تم الإنجاز")
        for path in ("update_to_paid/999", "complete_transaction/999", f"complete_service/999/{SERVICE}"):
            self.assertEqual(self.clerk.post("/" + path).status_code, 302, path)

    def test_only_admin_deletes_a_transaction(self):
        row = self.add()
        self.clerk.post(f"/delete_transaction/{row.id}")
        self.assertEqual(len(self.rows()), 1)
        self.chief.post(f"/delete_transaction/{row.id}")
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.chief.post("/delete_transaction/999").status_code, 302)

    def test_file_is_deleted_by_its_author_or_admin_only(self):
        row = self.add(document_files=(io.BytesIO(b"%PDF-1.4\n%%EOF\n"), "scan.pdf"))
        with app.app_context():
            file_id = TransactionFile.query.one().id
        self.assertEqual(self.clerk.get(f"/transaction_files/{row.id}").status_code, 200)
        self.assertEqual(self.other.post(f"/delete_file/{file_id}").status_code, 302)
        with app.app_context():
            self.assertEqual(TransactionFile.query.count(), 1)
        self.assertEqual(self.clerk.post(f"/delete_file/{file_id}").status_code, 302)
        with app.app_context():
            self.assertEqual(TransactionFile.query.count(), 0)
        self.assertEqual(self.clerk.post("/delete_file/999").status_code, 302)

    def test_review_filters_reports_and_exports_open(self):
        self.add()
        for query in ("", "?pending=true", "?status_filter=قيد التنفيذ", "?payment_method=كاش", "?client_name=Демо",
                      "?start_date=2020-01-01&end_date=2090-01-01", "?start_date=bad"):
            self.assertEqual(self.chief.get("/review_transactions" + query).status_code, 200, query)
        self.assertEqual(self.chief.get("/export_excel").mimetype,
                         "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(self.chief.get("/export_pdf").mimetype, "application/pdf")
        for path in ("/export_excel", "/export_pdf"):
            self.assertEqual(self.clerk.get(path).status_code, 302)

    def test_expenses_are_admin_only_and_validated(self):
        data = {"date": "2030-01-01", "amount": "250.50", "description": "Бумага"}
        self.assertEqual(self.clerk.post("/save_expense", data=data).status_code, 403)
        self.assertTrue(self.chief.post("/save_expense", data=data).json["success"])
        with app.app_context():
            expense_id = Expense.query.one().id
        self.assertEqual(self.chief.get(f"/get_expense/{expense_id}").json["expense"]["amount"], 250.5)
        self.assertEqual(self.clerk.get(f"/get_expense/{expense_id}").status_code, 403)
        self.chief.post("/save_expense", data={**data, "expense_id": expense_id, "amount": "300"})
        for amount in ("nan", "inf", "-1", "x"):
            self.assertEqual(self.chief.post("/save_expense", data={**data, "amount": amount}).status_code, 400, amount)
        with app.app_context():
            self.assertEqual([e.amount for e in Expense.query.all()], [300])
        self.clerk.post(f"/delete_expense/{expense_id}")
        self.chief.post(f"/delete_expense/{expense_id}")
        with app.app_context():
            self.assertEqual(Expense.query.count(), 0)

    def test_staff_account_life_cycle(self):
        self.assertEqual(self.clerk.post("/add_user", data={"username": "x", "password": "pw-123456"}).status_code, 403)
        self.assertTrue(self.chief.post("/add_user", data={"username": "new", "password": "pw-123456"}).json["success"])
        self.assertEqual(self.chief.post("/add_user", data={"username": "new", "password": "pw-123456"}).status_code, 400)
        with app.app_context():
            user_id = User.query.filter_by(username="new").one().id
        self.assertTrue(self.chief.post(f"/update_user/{user_id}", data={"role": "manager"}).json["success"])
        self.assertTrue(self.chief.post(f"/update_user/{user_id}", data={"is_active": "0"}).json["success"])
        with app.app_context():
            db.session.add(Notification(user_id=user_id, message="hello"))
            db.session.commit()
        answer = self.chief.post(f"/delete_user/{user_id}")
        self.assertTrue(answer.json["success"], answer.json)
        with app.app_context():
            self.assertIsNone(User.query.filter_by(username="new").first())

    def test_notification_is_marked_read_by_its_owner_only(self):
        with app.app_context():
            note = Notification(user_id=User.query.filter_by(username="clerk").one().id, message="m")
            db.session.add(note)
            db.session.commit()
            note_id = note.id
        self.assertEqual(self.other.post(f"/mark_notification_read/{note_id}").status_code, 403)
        self.assertEqual(self.clerk.post(f"/mark_notification_read/{note_id}").status_code, 200)
        self.assertEqual(self.clerk.get("/notifications").status_code, 200)

    def test_anonymous_visitor_reaches_none_of_it(self):
        row = self.add()
        visitor = app.test_client()
        for path in (f"edit_transaction/{row.id}", f"update_to_paid/{row.id}", f"complete_transaction/{row.id}",
                     f"delete_transaction/{row.id}", "add_transaction", "delete_file/1", "delete_expense/1"):
            self.assertEqual(visitor.post("/" + path).status_code, 302, path)
        self.assertEqual([r.total for r in self.rows()], [3000])


if __name__ == "__main__":
    unittest.main()
