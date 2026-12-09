import os
import unittest

os.environ.setdefault("OFFICE_DATABASE_URI", "sqlite://")
os.environ["OFFICE_LOG_FILE"] = ""

from office_app_online.app import app, db
from office_app_online.content import ARTICLES
from office_app_online.service_catalog import PUBLIC_SERVICES

PUBLIC_PATHS = ["/", "/services", "/prices", "/about", "/business", "/news", "/faq", "/contacts",
                "/payment-delivery", "/privacy", "/login", "/customer_register", "/new_service_request",
                "/search?q=апостиль", "/cities/tula"]


class PublicPagesTest(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        with app.app_context():
            db.create_all()
        self.client = app.test_client()

    def tearDown(self):
        with app.app_context():
            db.drop_all()
            db.engine.dispose()

    def test_every_public_page_opens_in_each_language(self):
        for language in ("ru", "ar", "en"):
            self.client.post("/language", data={"language": language, "next": "/"})
            paths = PUBLIC_PATHS + [f"/services/{slug}" for slug in PUBLIC_SERVICES]
            paths += [f"/news/{article['slug']}" for article in ARTICLES]
            for path in paths:
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200, (language, path))

    def test_unknown_article_is_404(self):
        self.assertEqual(self.client.get("/news/missing").status_code, 404)

    def test_search_finds_services_in_russian(self):
        page = self.client.get("/search?q=апостиль").text
        page = page[page.index('search-results'):page.index('<footer')]
        self.assertIn("/services/apostille-power-of-attorney", page)
        self.assertNotIn("/services/oral-interpreting", page)

    def test_search_ignores_too_short_or_long_queries(self):
        self.assertEqual(self.client.get("/search?q=a").status_code, 200)
        self.assertEqual(self.client.get("/search?q=" + "x" * 500).status_code, 200)

    def test_every_service_has_a_russian_and_english_name(self):
        from office_app_online.i18n import TRANSLATIONS
        for service in PUBLIC_SERVICES.values():
            for language in ("ru", "en"):
                self.assertIn(service.name, TRANSLATIONS[language], (language, service.name))
                self.assertIn(service.description, TRANSLATIONS[language], (language, service.description))



class SecurityHeadersTest(PublicPagesTest):
    def test_html_pages_send_strict_csp_with_nonce_and_no_cdn(self):
        response = self.client.get("/services")
        csp = response.headers["Content-Security-Policy"]
        self.assertIn("script-src 'self'", csp)
        self.assertNotIn("'unsafe-inline'", csp.split("script-src", 1)[1].split(";", 1)[0])
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertNotIn("cdn.jsdelivr.net", response.text)
        self.assertNotIn("<script>", response.text)
        self.assertNotIn(' onclick="', response.text)
        login = self.client.get("/login")
        nonce = login.headers["Content-Security-Policy"].split("'nonce-", 1)[1].split("'", 1)[0]
        self.assertIn(f'<script nonce="{nonce}">', login.text)
        self.assertNotEqual(nonce, self.client.get("/login").headers["Content-Security-Policy"].split("'nonce-", 1)[1].split("'", 1)[0])

if __name__ == "__main__":
    unittest.main()
