import io
import json
import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from openpyxl import load_workbook
from werkzeug.datastructures import MultiDict

from office_app_online.app import ServiceRequest, Transaction, app, db


class CustomerPortalTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
            from werkzeug.security import generate_password_hash
            from office_app_online.app import User
            for name in ("staff", "regular"):
                db.session.add(User(username=name, role="user", password=generate_password_hash("unused")))
            db.session.commit()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def test_customer_can_submit_and_read_multilingual_request(self):
        response = self.client.get("/login")
        self.assertIn('lang="ru" dir="ltr"', response.text)
        self.client.post("/language", data={"language": "ar", "next": "/login"})
        self.assertIn('lang="ar" dir="rtl"', self.client.get("/login").text)
        self.client.post("/language", data={"language": "ru", "next": "/login"})
        response = self.client.get("/login")
        self.assertIn('lang="ru" dir="ltr"', response.text)
        self.assertIn("Номер телефона или имя пользователя", response.text)
        self.assertEqual(response.text.count('name="password"'), 1)
        self.client.post("/customer_register", data={
            "name": "Test Customer", "phone": "1234567",
            "email": "customer@example.org", "password": "test-password", "consent": "on",
        })
        self.client.post("/login", data={"identifier": "1234567", "password": "test-password"})

        response = self.client.post("/new_service_request", data={
            "service_type": "ترجمة باسبور", "description": "Test request",
            "source_codes": ["ar"], "target_codes": ["invalid"],
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn('value="ar" checked', response.text)
        incomplete = self.client.post("/new_service_request", data={
            "service_type": "ترجمة باسبور", "description": "Test request",
            "source_codes": ["ar"],
        })
        self.assertEqual(incomplete.status_code, 400)
        with app.app_context():
            self.assertEqual(ServiceRequest.query.count(), 0)

        self.client.get("/new_service_request")
        with self.client.session_transaction() as session:
            order_csrf = session["order_csrf"]
        response = self.client.post("/new_service_request", data=MultiDict({
            "order_csrf": order_csrf, "consent": "on",
            "service_type": "ترجمة باسبور", "description": "Test request",
            "source_codes": ["ar", "ru", "ar"], "target_codes": ["en", "fr"],
        }), follow_redirects=True)
        self.assertIn("Перевод паспорта", response.text)
        self.assertIn("Заявка отправлена", response.text)

        response = self.client.get("/view_request/1?from=dashboard")
        self.assertIn("Детали заявки", response.text)
        self.assertIn("Арабский, Русский", response.text)
        self.assertIn("Английский, Французский", response.text)
        with app.app_context():
            saved = ServiceRequest.query.one()
            self.assertEqual(saved.languages.source_codes, ["ar", "ru"])
            self.assertEqual(saved.languages.target_codes, ["en", "fr"])
            db.session.add(ServiceRequest(customer_id=saved.customer_id, service_type=saved.service_type))
            db.session.commit()
        self.assertEqual(self.client.get("/view_request/2").status_code, 200)
        self.assertIn("/view_request/1?from=dashboard", response.text)
        response = self.client.post("/language", data={
            "language": "ar", "next": "/view_request/1?from=dashboard",
        }, follow_redirects=True)
        self.assertIn("ترجمة باسبور", response.text)
        response = self.client.post("/language", data={
            "language": "en", "next": "/view_request/1",
        }, follow_redirects=True)
        self.assertIn('lang="en" dir="ltr"', response.text)
        self.assertIn("English, French", response.text)
        self.assertIn("Source languages", response.text)

        with self.client.session_transaction() as session:
            session.pop("customer_id")
            session["user"] = "staff"; session["user_session_version"] = 1
        response = self.client.get("/create_transaction_from_request/1")
        self.assertIn("Arabic, Russian", response.text)
        self.assertIn("English, French", response.text)

    def test_language_rejects_invalid_locale_and_external_redirect(self):
        self.assertEqual(self.client.post("/language", data={"language": "invalid"}).status_code, 400)
        response = self.client.post("/language", data={"language": "ru", "next": "//example.org"})
        self.assertEqual(response.location, "/")

    def test_health_checks_database(self):
        self.assertEqual(self.client.get("/healthz").json, {"status": "ok"})

    def test_employee_transaction_and_exports_follow_locale(self):
        result = app.test_cli_runner().invoke(
            args=["create-user", "ابراهيم", "--role", "admin", "--password", "test-password"],
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.client.post("/language", data={"language": "ru", "next": "/login"})
        response = self.client.post("/login", data={"username": "ابراهيم", "password": "test-password"})
        self.assertEqual(response.location, "/employee/requests")

        response = self.client.get("/main")
        self.assertIn("Новая операция", response.text)
        self.assertIn('name="price_ترجمة باسبور"', response.text)
        self.assertIn("Перевод паспорта", response.text)
        response = self.client.post("/add_transaction", data={
            "client_name": "Test Customer", "phone": "1234567",
            "office_location": "داخل المكتب", "services[]": "ترجمة باسبور",
            "price_ترجمة باسبور": "125", "quantity": "2",
            "payment_status": "مدفوعة", "payment_method": "كاش",
        }, follow_redirects=True)
        self.assertIn("Операция создана", response.text)
        with app.app_context():
            transaction = Transaction.query.one()
            self.assertEqual(transaction.payment_status, "مدفوعة")
            self.assertEqual(json.loads(transaction.services)[0]["name"], "ترجمة باسبور")

        for path, label in (
            ("/review_transactions", "Просмотр операций"),
            ("/edit_transaction/1", "Редактировать операцию"),
            ("/print_transaction/1", "Печать операции"),
            ("/transaction_files/1", "Файлы операции"),
            ("/manage_users", "Управление пользователями"),
            ("/notifications", "Уведомления"),
        ):
            with self.subTest(path=path):
                self.assertIn(label, self.client.get(path).text)

        response = self.client.get("/export_excel")
        workbook = load_workbook(io.BytesIO(response.data))
        self.assertEqual(workbook.active.title, "Операции")
        self.assertEqual(workbook.active["A1"].value, "Номер")
        self.assertIn("Перевод паспорта", workbook.active["H2"].value)
        self.assertFalse(workbook.active.sheet_view.rightToLeft)

        response = self.client.get("/export_pdf")
        self.assertEqual(response.mimetype, "application/pdf")
        self.assertTrue(response.data.startswith(b"%PDF"))

        self.client.post("/language", data={"language": "en", "next": "/main"})
        self.assertIn("New transaction", self.client.get("/main").text)
        response = self.client.get("/export_excel")
        workbook = load_workbook(io.BytesIO(response.data))
        self.assertEqual(workbook.active.title, "Transactions")
        self.assertEqual(workbook.active["A1"].value, "Number")
        self.assertIn("Passport translation", workbook.active["H2"].value)

        self.client.post("/language", data={"language": "ar", "next": "/main"})
        response = self.client.get("/export_excel")
        workbook = load_workbook(io.BytesIO(response.data))
        self.assertEqual(workbook.active.title, "المعاملات")
        self.assertEqual(workbook.active["A1"].value, "رقم")
        self.assertTrue(workbook.active.sheet_view.rightToLeft)
        self.assertEqual(self.client.get("/export_pdf").mimetype, "application/pdf")

    def test_guest_request_quote_payment_and_delivery(self):
        from unittest.mock import Mock, patch
        from office_app_online.order_workflow import COMPLETE, PAYMENT, PRODUCTION, QUOTE, READY, SHIPPED

        self.assertIn("Перевод и заверение документов онлайн", self.client.get("/").text)
        self.assertEqual(self.client.get("/services/not-a-service").status_code, 404)
        self.client.post("/language", data={"language": "en", "next": "/services/apostille"})
        response = self.client.get("/services/apostille")
        self.assertIn("Request this service", response.text)
        self.assertIn("/new_service_request?service=apostille", response.text)
        response = self.client.get("/new_service_request?service=apostille")
        self.assertIn('value="ابوستيل" data-translation="false" selected', response.text)
        self.assertIn('name="email"', response.text)
        with self.client.session_transaction() as session:
            guest_csrf = session["order_csrf"]

        invalid = self.client.post("/new_service_request", data={"service_type": "unknown"})
        self.assertEqual(invalid.status_code, 400)
        response = self.client.post("/new_service_request?service=apostille", data={
            "service_type": "ابوستيل", "description": "Sample document",
            "name": "Sample Customer", "phone": "1234567", "email": "sample@example.org",
            "delivery": "courier", "delivery_address": "Sample street 10", "order_csrf": guest_csrf, "consent": "on", "destination_country": "Италия",
            "variant": "diploma", "contact_method": "email", "contact_time": "Weekdays after 16:00",
        }, follow_redirects=True)
        self.assertIn("Request submitted", response.text)
        self.assertIn("Apostille", response.text)

        staff = app.test_client()
        with staff.session_transaction() as session:
            session["user"] = "staff"; session["user_session_version"] = 1
        staff.get("/create_transaction_from_request/1")
        with staff.session_transaction() as session:
            staff_csrf = session["order_csrf"]
        staff.post("/save_transaction_from_request/1", data={
            "office_location": "المكتب الرئيسي", "total": "125.50", "order_csrf": staff_csrf,
        })
        with app.app_context():
            order = ServiceRequest.query.one()
            self.assertEqual(order.status, QUOTE)
            self.assertEqual(order.transaction.phone, "1234567")
            self.assertEqual(order.workflow.delivery_address, "Sample street 10")
            self.assertEqual(order.details.variant, "diploma")
            self.assertEqual(order.details.contact_method, "email")
            self.assertIsNone(order.languages)

        with patch.dict(app.config, PAYMENT_GATEWAY=Mock(configured=True)):
            response = self.client.get("/view_request/1")
            self.assertIn("Accept quote", response.text)
            self.assertNotIn("Pay with YooKassa", response.text)
            self.assertEqual(self.client.post("/requests/1/accept-quote", data={
                "order_csrf": guest_csrf, "seen_total": "125.50",
            }).status_code, 303)
            self.assertIn("Pay with YooKassa", self.client.get("/view_request/1").text)

        with app.app_context():
            self.assertEqual(ServiceRequest.query.one().status, PAYMENT)
        staff.post("/update_to_paid/1", data={"order_csrf": staff_csrf})
        with app.app_context():
            self.assertEqual(ServiceRequest.query.one().status, PRODUCTION)

        staff.get("/view_request/1")
        with staff.session_transaction() as session:
            staff_csrf = session["order_csrf"]
        for status in (READY, SHIPPED, COMPLETE):
            response = staff.post("/employee/requests/1/advance", data={
                "order_csrf": staff_csrf, "tracking_number": "TRACK2026",
            })
            self.assertEqual(response.status_code, 303)
            with app.app_context():
                self.assertEqual(ServiceRequest.query.one().status, status)

        self.assertIn('class="order-board-item"', self.client.get("/customer_dashboard?status=complete").text)
        self.assertNotIn('class="order-board-item"', self.client.get("/customer_dashboard?status=action").text)
        self.assertIn("TRACK2026", self.client.get("/view_request/1").text)
        self.client.post("/customer_register", data={
            "name": "Sample Customer", "phone": "1234567",
            "email": "sample@example.org", "password": "test-password", "consent": "on",
        })
        self.client.post("/login", data={"identifier": "1234567", "password": "test-password"})
        self.assertIn("Apostille", self.client.get("/customer_dashboard").text)

    def test_yookassa_reconciles_only_verified_payments(self):
        from datetime import datetime
        from unittest.mock import Mock, patch

        from office_app_online.app import Customer, OnlineCheckout, RequestWorkflow
        from office_app_online.order_workflow import PAYMENT, PRODUCTION

        with app.app_context():
            customer = Customer(name="Payment customer", phone="1234567")
            transaction = Transaction(
                date="2026-11-30", time="12:00", user="staff", client_name=customer.name,
                services="[]", total=125.50, remaining_amount=125.50,
                payment_status="لاحقاً", payment_method="كاش",
            )
            db.session.add(ServiceRequest(
                customer=customer, service_type="ترجمة مستندات", transaction=transaction,
                status=PAYMENT,
                workflow=RequestWorkflow(
                    contact_name=customer.name, contact_email="payment@example.org",
                    contact_phone=customer.phone, delivery="pickup", accepted_at=datetime(2026, 11, 30),
                ),
            ))
            db.session.commit()

        gateway = Mock(configured=True)
        response_data = {
            "id": "provider-payment-1", "status": "pending", "paid": False,
            "amount": {"value": "125.50", "currency": "RUB"},
            "confirmation": {"confirmation_url": "https://payment.example.org/checkout"},
        }

        def create_payment(checkout, request_id):
            self.assertEqual(request_id, 1)
            self.assertEqual(checkout.amount, "125.50")
            response_data.update(
                id=f"provider-payment-{gateway.create.call_count}", status="pending", paid=False,
                metadata={"checkout": checkout.key},
            )
            return response_data

        gateway.create.side_effect = create_payment
        gateway.get.side_effect = lambda _: response_data
        event = {"object": {"id": response_data["id"], "status": "succeeded"}}
        with patch.dict(app.config, PAYMENT_GATEWAY=gateway):
            with self.client.session_transaction() as session:
                session["customer_id"] = 1
            self.assertIn("csrf_token", self.client.get("/view_request/1").text)
            with self.client.session_transaction() as session:
                csrf = session["checkout_csrf"]
            self.assertEqual(self.client.post("/requests/1/pay").status_code, 400)
            payment_url = "/requests/1/pay"
            for _ in range(2):
                result = self.client.post(payment_url, data={"csrf_token": csrf, "amount": "0.01"})
                self.assertEqual(result.location, response_data["confirmation"]["confirmation_url"])
            gateway.create.assert_called_once()
            webhook = "/payments/yookassa/webhook"
            self.assertEqual(self.client.post(webhook, json=event).status_code, 200)
            with app.app_context():
                self.assertEqual(db.session.get(Transaction, 1).remaining_amount, 125.50)

            first_key = response_data["metadata"]["checkout"]
            response_data["status"] = "canceled"
            self.assertEqual(self.client.post(webhook, json=event).status_code, 200)
            result = self.client.post(payment_url, data={"csrf_token": csrf})
            self.assertEqual(result.location, response_data["confirmation"]["confirmation_url"])
            self.assertEqual(gateway.create.call_count, 2)
            self.assertNotEqual(response_data["metadata"]["checkout"], first_key)
            event["object"]["id"] = response_data["id"]

            response_data.update(status="succeeded", paid=True, amount={"value": "0.01", "currency": "RUB"})
            self.assertEqual(self.client.post(webhook, json=event).status_code, 503)
            response_data["amount"]["value"] = "125.50"
            for _ in range(2):
                self.assertEqual(self.client.post(webhook, json=event).status_code, 200)
            with app.app_context():
                transaction = db.session.get(Transaction, 1)
                self.assertEqual(transaction.remaining_amount, 0)
                self.assertEqual(transaction.paid_amount, 125.50)
                self.assertEqual(transaction.payment_method, "أونلاين")
                self.assertEqual(db.session.get(OnlineCheckout, 1).state, "paid")
                self.assertEqual(db.session.get(ServiceRequest, 1).status, PRODUCTION)
            with app.app_context():
                from office_app_online.app import Customer
                stranger = Customer(name="Other customer", phone="+7 (900) 999-99-99", password="x")
                db.session.add(stranger)
                db.session.commit()
                stranger_id = stranger.id
            with self.client.session_transaction() as session:
                session["customer_id"] = stranger_id
            self.assertEqual(self.client.post(payment_url, data={"csrf_token": csrf}).status_code, 404)

    def test_customer_attachments_require_the_request_owner(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        from office_app_online.app import Customer, RequestFile

        with app.app_context():
            customer = Customer(name="Document owner", phone="5550100")
            service_request = ServiceRequest(customer=customer, service_type="ترجمة مستندات")
            db.session.add(RequestFile(
                request=service_request,
                file_path="transaction_files/customer_requests/1/example.txt",
                file_type="txt",
            ))
            db.session.commit()

        with TemporaryDirectory() as folder, patch.dict(app.config, UPLOAD_FOLDER=folder):
            path = Path(folder) / "customer_requests/1/example.txt"
            path.parent.mkdir(parents=True)
            path.write_text("example", encoding="utf-8")
            self.assertEqual(self.client.get("/request-attachments/1").status_code, 404)
            with app.app_context():
                stranger = Customer(name="Other customer", phone="5550199")
                db.session.add(stranger)
                db.session.commit()
                stranger_id = stranger.id
            with self.client.session_transaction() as session:
                session["customer_id"] = stranger_id
            self.assertEqual(self.client.get("/request-attachments/1").status_code, 404)
            with self.client.session_transaction() as session:
                session["customer_id"] = 1
            with self.client.get("/request-attachments/1") as response:
                self.assertEqual(response.data, b"example")
                self.assertTrue(response.cache_control.no_store)
            self.assertEqual(self.client.get("/static/transaction_files/1/1.pdf").status_code, 404)

    def test_retired_services_cannot_reenter_workflows(self):
        from office_app_online.app import Customer

        retired = "التسجيل على الجامعة"
        with app.app_context():
            customer = Customer(name="Historical customer", phone="5550180")
            db.session.add(ServiceRequest(customer=customer, service_type=retired))
            db.session.add(Transaction(
                date="2026-11-30", time="12:00", user="staff", client_name=customer.name,
                services=json.dumps([{"name": "ترجمة مستندات", "price": 100, "status": "قيد التنفيذ"}]),
                quantity=1, total=100, remaining_amount=100,
            ))
            db.session.commit()

        for path in ("/services", "/new_service_request"):
            self.assertNotIn(retired, self.client.get(path).text)
        self.assertEqual(self.client.post("/new_service_request", data={"service_type": retired}).status_code, 400)

        with self.client.session_transaction() as session:
            session["user"] = "staff"; session["user_session_version"] = 1
        self.assertNotIn(retired, self.client.get("/employee/requests").text)
        self.assertEqual(self.client.get("/create_transaction_from_request/1").status_code, 404)
        self.assertEqual(self.client.post("/save_transaction_from_request/1", data={"total": "100"}).status_code, 404)
        for route in ("/add_transaction", "/edit_transaction/1"):
            self.assertEqual(self.client.post(route, data={
                "services[]": ["ترجمة مستندات", retired],
            }).status_code, 400)
        with app.app_context():
            self.assertEqual(Transaction.query.count(), 1)
            self.assertIsNone(ServiceRequest.query.one().transaction_id)


    def test_post_work_payment_unlocks_the_final_file(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import Mock, patch
        from office_app_online.order_workflow import PAYMENT, PRODUCTION, READY

        self.client.get("/new_service_request?service=written-translation")
        with self.client.session_transaction() as session:
            guest_token = session["order_csrf"]
        payload = {
            "service_type": "ترجمة تحريرية", "variant": "legal",
            "source_codes": ["ar"], "target_codes": ["ru"], "delivery": "digital",
            "name": "Sample Guest", "phone": "5550121", "email": "guest@example.org",
            "order_csrf": guest_token, "consent": "on",
        }
        self.assertEqual(self.client.post("/new_service_request", data={
            **payload, "variant": "simultaneous",
        }).status_code, 400)
        self.assertEqual(self.client.post("/new_service_request", data=payload).status_code, 302)

        staff = app.test_client()
        with staff.session_transaction() as session:
            session["user"] = "staff"; session["user_session_version"] = 1
        staff.get("/create_transaction_from_request/1")
        with staff.session_transaction() as session:
            staff_token = session["order_csrf"]
        staff.post("/save_transaction_from_request/1", data={
            "office_location": "المكتب الرئيسي", "total": "120.00",
            "order_csrf": staff_token, "payment_timing": "after",
        })
        self.assertEqual(self.client.post("/requests/1/accept-quote", data={
            "order_csrf": guest_token, "seen_total": "120.00",
        }).status_code, 303)
        self.assertEqual(staff.post("/update_to_paid/1", data={"order_csrf": staff_token}).status_code, 409)

        with TemporaryDirectory() as temp, patch.dict(app.config, UPLOAD_FOLDER=temp, PAYMENT_GATEWAY=Mock(configured=True)):
            with app.app_context():
                self.assertEqual(ServiceRequest.query.one().status, PRODUCTION)
            self.assertNotIn('action="/requests/1/pay"', self.client.get("/view_request/1").text)
            advance = "/employee/requests/1/advance"
            self.assertEqual(staff.post(advance, data={"order_csrf": staff_token}).status_code, 303)
            with app.app_context():
                self.assertEqual(ServiceRequest.query.one().status, PRODUCTION)
            self.assertEqual(staff.post(advance, data={
                "order_csrf": staff_token, "result_file": (io.BytesIO(b"Final translation"), "final.txt"),
            }).status_code, 303)
            with app.app_context():
                self.assertEqual(ServiceRequest.query.one().status, PAYMENT)
            self.assertIn('action="/requests/1/pay"', self.client.get("/view_request/1").text)
            self.assertEqual(self.client.get("/requests/1/result").status_code, 404)
            staff.post("/update_to_paid/1", data={"order_csrf": staff_token})
            with app.app_context():
                self.assertEqual(ServiceRequest.query.one().status, READY)
            with self.client.get("/requests/1/result") as result:
                self.assertEqual(result.data, b"Final translation")
                self.assertIn("attachment;", result.headers["Content-Disposition"])
            self.assertEqual(app.test_client().get("/requests/1/result").status_code, 404)


    def test_unified_sign_in_detects_roles_and_rejects_ambiguous_credentials(self):
        from werkzeug.security import generate_password_hash
        from office_app_online.app import Customer, User

        with app.app_context():
            db.session.add_all([
                User(username="5550144", password=generate_password_hash("staff-password")),
                Customer(
                    name="Sample Customer", phone="5550144",
                    password=generate_password_hash("customer-password"),
                ),
            ])
            db.session.commit()

        data = {"identifier": "5550144", "password": "customer-password"}
        response = self.client.post("/login?service=apostille", data=data)
        self.assertEqual(response.location, "/new_service_request?service=apostille")
        with self.client.session_transaction() as session:
            self.assertIn("customer_id", session)
            self.assertNotIn("user", session)

        response = self.client.post("/login?service=apostille", data={
            **data, "password": "staff-password",
        })
        self.assertEqual(response.location, "/employee/requests")
        with self.client.session_transaction() as session:
            self.assertEqual(session["user"], "5550144")
            self.assertNotIn("customer_id", session)

        with app.app_context():
            Customer.query.one().password = generate_password_hash("staff-password")
            db.session.commit()
        fresh = app.test_client()
        response = fresh.post("/login", data={**data, "password": "staff-password"})
        self.assertEqual(response.status_code, 200)
        with fresh.session_transaction() as session:
            self.assertNotIn("user", session)
            self.assertNotIn("customer_id", session)

    def test_city_selection_carries_into_guest_request(self):
        self.assertEqual(self.client.get("/cities/not-a-city").status_code, 404)
        response = self.client.get("/cities/tula")
        self.assertIn('<h1 id="city-title">Тула</h1>', response.text)
        self.assertIn('/payment-delivery', response.text)
        self.assertIn('/contacts', response.text)
        self.assertEqual(self.client.get("/payment-delivery").status_code, 200)
        self.assertEqual(self.client.get("/contacts").status_code, 200)

        response = self.client.get("/new_service_request?service=apostille")
        self.assertIn('value="tula" selected', response.text)
        with self.client.session_transaction() as session:
            token = session["order_csrf"]
        form = {
            "service_type": "ابوستيل", "order_csrf": token, "name": "Sample Customer",
            "phone": "5550999", "email": "sample@example.org", "delivery": "digital", "consent": "on", "destination_country": "Италия",
        }
        self.assertEqual(self.client.post("/new_service_request", data={
            **form, "city": "invalid",
        }).status_code, 400)
        self.assertEqual(self.client.post("/new_service_request", data=form).status_code, 302)
        with app.app_context():
            self.assertEqual(ServiceRequest.query.one().location.city, "tula")
        self.client.get("/cities/moscow")
        response = self.client.get("/view_request/1")
        self.assertIn("Город заявки</strong> Тула", response.text)

    def test_homepage_banner_requires_admin_and_supports_replace_hide_and_reset(self):
        from PIL import Image
        from office_app_online.app import User

        with app.app_context():
            db.session.add_all([
                User(username="manager", role="admin", password="unused"),
            ])
            db.session.commit()

        route = "/admin/homepage-banner"
        self.assertEqual(self.client.get(route).status_code, 403)
        with self.client.session_transaction() as session:
            session["user"] = "regular"; session["user_session_version"] = 1
        self.assertEqual(self.client.post(route, data={"enabled": "on"}).status_code, 403)
        with self.client.session_transaction() as session:
            session["user"] = "manager"; session["user_session_version"] = 1
        response = self.client.get(route)
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as session:
            token = session["order_csrf"]
        self.assertEqual(self.client.post(route, data={"enabled": "on"}).status_code, 400)

        photo = io.BytesIO()
        Image.new("RGB", (10, 10), "navy").save(photo, "PNG")
        photo.seek(0)
        data = {"order_csrf": token, "enabled": "on"}
        response = self.client.post(route, data={**data, "image": (photo, "upload.png")})
        self.assertEqual(response.status_code, 303)
        public = app.test_client()
        self.assertIn("/homepage-banner/image", public.get("/").text)
        with public.get("/homepage-banner/image") as image:
            self.assertEqual(image.mimetype, "image/webp")
            self.assertEqual(Image.open(io.BytesIO(image.data)).size, (10, 10))

        invalid = (io.BytesIO(b"plain text"), "invalid.png")
        self.client.post(route, data={**data, "image": invalid})
        self.assertEqual(public.get("/homepage-banner/image").status_code, 200)
        self.client.post(route, data={"order_csrf": token})
        self.assertNotIn('id="promo-heading"', public.get("/").text)
        self.assertEqual(public.get("/homepage-banner/image").status_code, 404)
        self.client.post(route, data={**data, "action": "reset"})
        self.assertIn("/static/img/notary-banner.webp", public.get("/").text)
        self.assertEqual(public.get("/homepage-banner/image").status_code, 404)
