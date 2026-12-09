"""Capacity test: realistic mix for a translation office, run against the real stack (nginx -> gunicorn).

    docker compose -f compose.yaml -f compose.demo.yaml -f compose.loadtest.yaml up -d
Rate limits are switched off for the test only (all virtual users share one IP); see compose.loadtest.yaml.
Credentials come from the environment: LOADTEST_PASSWORD (customers from `flask seed-loadtest`) and
STAFF_USER / STAFF_PASSWORD (a demo staff account).
"""

import os
import random
import re
import uuid

from locust import HttpUser, between, task

CUSTOMERS = int(os.environ.get("LOADTEST_CUSTOMERS", "200"))
PASSWORD = os.environ.get("LOADTEST_PASSWORD", "")
STAFF_USER = os.environ.get("STAFF_USER", "")
STAFF_PASSWORD = os.environ.get("STAFF_PASSWORD", "")
TOKEN_RE = re.compile(r'name="order_csrf" value="([^"]+)"')
ORDER_LINK_RE = re.compile(r"/view_request/(\d+)")


def customer_phone(index):
    return f"+7 (999) 9{index // 10000 % 10}{index // 1000 % 10}-{index // 100 % 10}{index // 10 % 10}-{index % 10}0"


class Visitor(HttpUser):
    """Anonymous browsing: the bulk of real traffic."""
    weight = 6
    wait_time = between(2, 6)

    def on_start(self):
        catalog = self.client.get("/api/v1/catalog", name="/api/v1/catalog").json()
        self.slugs = [s["slug"] for g in catalog["groups"] for s in g["services"]] or [""]

    @task(5)
    def home(self):
        self.client.get("/", name="/")

    @task(4)
    def services(self):
        self.client.get("/services", name="/services")

    @task(3)
    def service_page(self):
        self.client.get(f"/services/{random.choice(self.slugs)}", name="/services/[slug]")

    @task(3)
    def prices(self):
        self.client.get("/prices", name="/prices")

    @task(1)
    def faq(self):
        self.client.get("/faq", name="/faq")

    @task(1)
    def contacts(self):
        self.client.get("/contacts", name="/contacts")


class WebCustomer(HttpUser):
    """Signed-in customer on the website following their orders."""
    weight = 2
    wait_time = between(3, 8)

    def on_start(self):
        index = random.randrange(CUSTOMERS)
        page = self.client.get("/login", name="/login [page]").text
        token = TOKEN_RE.search(page).group(1)
        self.client.post("/login", name="/login [post]", data={
            "order_csrf": token, "identifier": customer_phone(index), "password": PASSWORD})
        dashboard = self.client.get("/customer_dashboard", name="/customer_dashboard").text
        self.orders = ORDER_LINK_RE.findall(dashboard) or []

    @task(3)
    def dashboard(self):
        self.client.get("/customer_dashboard", name="/customer_dashboard")

    @task(4)
    def order(self):
        if self.orders:
            self.client.get(f"/view_request/{random.choice(self.orders)}", name="/view_request/[id]")


class AppCustomer(HttpUser):
    """Mobile app user via the API."""
    weight = 2
    wait_time = between(3, 8)

    def on_start(self):
        index = random.randrange(CUSTOMERS)
        tokens = self.client.post("/api/v1/auth/login", name="/api/v1/auth/login",
                                  json={"phone": customer_phone(index), "password": PASSWORD}).json()
        self.headers = {"Authorization": "Bearer " + tokens.get("access_token", ""), "Accept-Language": "ru"}
        self.orders = [o["id"] for o in self.client.get("/api/v1/orders", headers=self.headers,
                                                         name="/api/v1/orders").json().get("orders", [])]

    @task(4)
    def orders_list(self):
        self.client.get("/api/v1/orders", headers=self.headers, name="/api/v1/orders")

    @task(4)
    def order_detail(self):
        if self.orders:
            self.client.get(f"/api/v1/orders/{random.choice(self.orders)}", headers=self.headers,
                            name="/api/v1/orders/[id]")

    @task(2)
    def catalog(self):
        self.client.get("/api/v1/catalog", headers=self.headers, name="/api/v1/catalog")

    @task(1)
    def new_order(self):
        self.client.post("/api/v1/orders", headers=self.headers, name="/api/v1/orders [create]", data={
            "service": "apostille-justice", "destination_country": "Италия", "city": "moscow",
            "consent": "on", "submission_key": uuid.uuid4().hex})


class StaffTablet(HttpUser):
    """Office tablet: the order board polls for changes every 10 seconds."""
    weight = 1
    wait_time = between(9, 11)

    def on_start(self):
        page = self.client.get("/login", name="/login [page]").text
        token = TOKEN_RE.search(page).group(1)
        self.client.post("/login", name="/login [post]", data={
            "order_csrf": token, "identifier": STAFF_USER, "password": STAFF_PASSWORD})
        self.client.get("/staff/board", name="/staff/board")

    @task
    def poll(self):
        self.client.get("/staff/board.json", name="/staff/board.json")
