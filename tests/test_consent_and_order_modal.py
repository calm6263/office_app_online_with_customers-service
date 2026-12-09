import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online.app import ConsentRecord, Customer, RequestOptions, RequestPayment, ServiceRequest, app, db


class ConsentAndOrderModalTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def order_payload(self, **extra):
        self.client.get("/services")
        with self.client.session_transaction() as session:
            token = session["order_csrf"]
        payload = {
            "order_csrf": token, "service_type": "ابوستيل", "city": "moscow",
            "name": "Sample Guest", "phone": "+7 (900) 000-00-01", "email": "guest@example.org",
            "contact_method": "whatsapp", "contact_time": "10:30", "delivery": "pickup",
            "payment_preference": "bank", "destination_country": "Италия",
        }
        payload.update(extra)
        return payload

    def test_order_without_consent_saves_nothing(self):
        response = self.client.post("/new_service_request", data=self.order_payload())
        self.assertEqual(response.status_code, 400)
        with app.app_context():
            self.assertEqual(ServiceRequest.query.count(), 0)
            self.assertEqual(Customer.query.count(), 0)
            self.assertEqual(ConsentRecord.query.count(), 0)

    def test_order_with_consent_stores_proof_channel_and_payment_preference(self):
        response = self.client.post("/new_service_request", data=self.order_payload(consent="on"))
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            order = ServiceRequest.query.one()
            consent = ConsentRecord.query.one()
            self.assertEqual((consent.form, consent.request_id), ("order", order.id))
            self.assertEqual(order.details.contact_method, "whatsapp")
            self.assertEqual(db.session.get(RequestPayment, order.id).preference, "bank")

    def test_unknown_payment_preference_is_rejected(self):
        response = self.client.post("/new_service_request", data=self.order_payload(
            consent="on", payment_preference="crypto"))
        self.assertEqual(response.status_code, 400)

    def test_registration_without_consent_creates_no_account(self):
        self.client.post("/customer_register", data={
            "name": "Sample", "phone": "+7 900 000 00 02", "email": "s@example.org", "password": "pw-123456",
        })
        with app.app_context():
            self.assertEqual(Customer.query.count(), 0)

    def test_public_pages_show_order_modal_prices_and_privacy(self):
        page = self.client.get("/services").text
        self.assertIn('id="orderModal"', page)
        self.assertIn('name="consent"', page)
        self.assertIn("₽", page)
        self.assertEqual(self.client.get("/privacy").status_code, 200)


class OrderOptionsTest(ConsentAndOrderModalTest):
    def test_legalisation_requires_destination_country(self):
        response = self.client.post("/new_service_request", data=self.order_payload(
            consent="on", service_type="أبوستيل وزارة العدل", destination_country=""))
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/new_service_request", data=self.order_payload(
            consent="on", service_type="أبوستيل وزارة العدل", destination_country="Италия"))
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            self.assertEqual(RequestOptions.query.one().destination_country, "Италия")

    def test_notarised_translation_stores_attachment_term_and_recertification(self):
        response = self.client.post("/new_service_request", data=self.order_payload(
            consent="on", service_type="ترجمة باسبور", source_codes="ar", target_codes="ru",
            attach_to="notarised_copy", readiness="same_day", recertify_of="17", document_count="3"))
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            options = RequestOptions.query.one()
            self.assertEqual((options.attach_to, options.readiness, options.recertify_of, options.document_count),
                             ("notarised_copy", "same_day", 17, 3))

    def test_unsafe_link_and_bad_numbers_are_rejected(self):
        for extra in ({"files_link": "javascript:alert(1)"}, {"document_count": "0"},
                      {"document_count": "abc"}, {"recertify_of": "-4"}):
            response = self.client.post("/new_service_request", data=self.order_payload(consent="on", **extra))
            self.assertEqual(response.status_code, 400, extra)
        with app.app_context():
            self.assertEqual(ServiceRequest.query.count(), 0)

    def test_unknown_attach_option_is_refused(self):
        response = self.client.post("/new_service_request", data=self.order_payload(
            consent="on", service_type="ترجمة باسبور", source_codes="ar", target_codes="ru", attach_to="x"))
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
