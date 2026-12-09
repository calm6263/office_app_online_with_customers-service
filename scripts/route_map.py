"""Regenerate the role/route table of docs/case-study/site-map.md (throwaway in-memory DB):
    PYTHONPATH=. OFFICE_DATABASE_URI=sqlite:// OFFICE_LOG_FILE= python scripts/route_map.py
"""
import re
import sys

from werkzeug.security import generate_password_hash

from office_app_online.app import (
    Customer, RequestWorkflow, ServiceRequest, User, UserSecurity, app, db, seed_content,
)
from office_app_online.catalog import PUBLIC_SERVICES

app.config["TESTING"] = True
with app.app_context():
    db.create_all()
    pw = generate_password_hash("x")
    db.session.add_all([User(username="chief", role="admin", password=pw), User(username="clerk", role="user", password=pw)])
    customer = Customer(name="Client", phone="+7 (900) 100-00-01", password=pw, email="c@example.org")
    order = ServiceRequest(customer=customer, service_type=next(iter(PUBLIC_SERVICES.values())).name, status="جديد")
    order.workflow = RequestWorkflow(contact_name="Client", contact_email="c@example.org", contact_phone="+7 (900) 100-00-01",
                                     delivery="pickup")
    db.session.add(order)
    db.session.commit()
    seed_content()
    from office_app_online.app import Article
    article = Article.query.first()
    rules = sorted(app.url_map.iter_rules(), key=lambda r: r.rule)
    slug = next(iter(PUBLIC_SERVICES))

def client_for(role):
    client = app.test_client()
    with client.session_transaction() as s:
        if role == "customer":
            s["customer_id"] = 1
        elif role in ("staff", "admin"):
            s["user"] = "chief" if role == "admin" else "clerk"
            s["user_session_version"] = 1
    return client

def fill(rule):
    path = rule.rule
    path = re.sub(r"<int:[^>]+>", "1", path)
    path = path.replace("<slug>", slug)
    if rule.endpoint == "city_details":
        path = "/cities/moscow"
    if rule.endpoint == "news_article":
        path = f"/news/{article.slug}" if article else None
    return None if (path is None or "<" in path) else path

clients = {role: client_for(role) for role in ("guest", "customer", "staff", "admin")}
print("| Path | Methods | guest | customer | staff | admin |")
print("|---|---|---|---|---|---|")
for rule in rules:
    if rule.endpoint == "static":
        continue
    methods = ",".join(sorted(m for m in rule.methods if m not in ("HEAD", "OPTIONS")))
    path = fill(rule) if "GET" in rule.methods else None
    cells = []
    for role, client in clients.items():
        if path is None:
            cells.append("·")
            continue
        code = client.get(path).status_code
        cells.append("✅" if code == 200 else ("↪" if code in (301, 302, 303, 308) else str(code)))
    print(f"| `{rule.rule}` | {methods} | " + " | ".join(cells) + " |")
