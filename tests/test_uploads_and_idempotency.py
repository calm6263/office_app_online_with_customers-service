import io
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from werkzeug.datastructures import MultiDict
from werkzeug.security import generate_password_hash

from office_app_online.app import (
    RequestFile, ServiceRequest, Transaction, TransactionFile, User, app, db,
)

PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


class UploadIdempotencyTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.folder = tempfile.TemporaryDirectory()
        self.previous_folder = app.config["UPLOAD_FOLDER"]
        app.config["UPLOAD_FOLDER"] = str(Path(self.folder.name) / "transaction_files")
        with app.app_context():
            db.create_all()
            db.session.add(User(username="clerk", role="admin", password=generate_password_hash("pw")))
            db.session.commit()
        self.client = app.test_client()
        self.client.get("/services")
        with self.client.session_transaction() as s:
            self.token = s["order_csrf"]

    def tearDown(self):
        app.config["UPLOAD_FOLDER"] = self.previous_folder
        with app.app_context():
            db.drop_all()
            db.engine.dispose()
        self.folder.cleanup()

    def order(self, files, key="a" * 32):
        return self.client.post("/new_service_request", data=MultiDict([
            ("order_csrf", self.token), ("service_type", "ابوستيل"), ("destination_country", "Италия"),
            ("name", "Guest"), ("phone", "+7 900 000 00 31"), ("email", "g@example.org"), ("consent", "on"),
            ("submission_key", key), *[("document_files", f) for f in files],
        ]), content_type="multipart/form-data")

    def test_fake_pdf_is_rejected_and_nothing_is_saved(self):
        response = self.order([(io.BytesIO(b"<script>alert(1)</script>"), "scan.pdf")])
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(ServiceRequest.query.count(), 0)
        self.assertEqual(list(Path(app.config["UPLOAD_FOLDER"]).rglob("*.*")), [])

    def test_two_files_with_same_name_are_both_kept(self):
        self.assertEqual(self.order([(io.BytesIO(PDF), "scan.pdf"), (io.BytesIO(PDF + b" "), "scan.pdf")]).status_code, 302)
        with app.app_context():
            paths = [f.file_path for f in RequestFile.query.all()]
        self.assertEqual(len(set(paths)), 2)
        self.assertEqual(len(list(Path(app.config["UPLOAD_FOLDER"]).rglob("*.pdf"))), 2)

    def test_repeated_submission_returns_first_order(self):
        self.assertEqual(self.order([(io.BytesIO(PDF), "a.pdf")]).status_code, 302)
        again = self.order([(io.BytesIO(PDF), "a.pdf")])
        self.assertEqual(again.status_code, 302)
        with app.app_context():
            self.assertEqual(ServiceRequest.query.count(), 1)
            self.assertEqual(RequestFile.query.count(), 1)
        self.assertEqual(len(list(Path(app.config["UPLOAD_FOLDER"]).rglob("*.pdf"))), 1)

    def test_too_many_files_rejected(self):
        response = self.order([(io.BytesIO(PNG), f"p{n}.png") for n in range(11)])
        self.assertEqual(response.status_code, 400)

    def test_edit_keeps_original_attachments(self):
        self.client.post("/login", data={"identifier": "clerk", "password": "pw"})
        with self.client.session_transaction() as s:
            s["order_csrf"] = "t"
        response = self.client.post("/add_transaction", data=MultiDict([
            ("client_name", "C"), ("phone", "1"), ("office_location", "داخل المكتب"), ("services[]", "ترجمة باسبور"),
            ("price_ترجمة باسبور", "100"), ("quantity", "1"), ("payment_status", "مدفوعة"), ("payment_method", "كاش"),
            ("document_files", (io.BytesIO(PDF), "orig.pdf")),
        ]), content_type="multipart/form-data")
        self.assertIn(response.status_code, (200, 302))
        with app.app_context():
            original = TransactionFile.query.one()
            path = Path(app.config["UPLOAD_FOLDER"]).parent / original.file_path
        self.assertTrue(path.exists())
        self.client.post("/edit_transaction/1", data=MultiDict([
            ("client_name", "C2"), ("phone", "1"), ("office_location", "داخل المكتب"), ("services[]", "ترجمة باسبور"),
            ("price_ترجمة باسبور", "150"), ("quantity", "1"), ("payment_status", "مدفوعة"), ("payment_method", "كاش"),
        ]))
        with app.app_context():
            files = TransactionFile.query.all()
            self.assertEqual(len(files), 1)
            edited = db.session.get(Transaction, files[0].transaction_id)
            self.assertEqual((edited.client_name, edited.total), ("C2", 150.0))
        self.assertTrue(path.exists())


if __name__ == "__main__":
    unittest.main()
