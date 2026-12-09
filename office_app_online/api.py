"""REST API for the customer mobile app: /api/v1.

Authentication is a bearer token, never cookies, so cross-site request forgery does not apply and the
website session is never touched. Tokens are random, stored only as hashes, short-lived (access 15 min,
refresh 30 days, rotated on every use; a refresh token used twice revokes its whole family).
Every order rule is the website's own function (submit_order, accept_quote_for_customer, ...), and the
customer identity flows into the same ownership checks and PostgreSQL row-level security.
"""

import hashlib
import os
import secrets
from datetime import datetime, timedelta

from flask import Blueprint, abort, current_app, g, jsonify, request, send_file
from sqlalchemy.orm import selectinload
from werkzeug.exceptions import HTTPException
from werkzeug.security import check_password_hash, generate_password_hash

ACCESS_TTL = timedelta(minutes=15)
REFRESH_TTL = timedelta(days=30)
TICKET_TTL = timedelta(minutes=5)
PUBLIC_ENDPOINTS = {"api.login", "api.second_step", "api.resend_code", "api.refresh", "api.catalog", "api.openapi"}

STATUS_CODES = {
    "جديد": "review", "بانتظار موافقة العميل": "quote", "طلب العميل تعديل العرض": "change_requested",
    "بانتظار الدفع": "payment", "قيد التنفيذ": "production", "جاهز للتسليم": "ready", "تم الشحن": "shipped",
    "مكتمل": "complete", "ملغي": "cancelled",
}
PROGRESS = ["review", "quote", "payment", "production", "ready", "shipped", "complete"]


def digest(value):
    return hashlib.sha256(f"glagol-api:{value}".encode()).hexdigest()


def register_api(app, ns):
    db, Customer, ServiceRequest = ns["db"], ns["Customer"], ns["ServiceRequest"]
    ApiToken, ApiLoginTicket, OrderEvent = ns["ApiToken"], ns["ApiLoginTicket"], ns["OrderEvent"]
    translate, limiter, canonical_phone = ns["translate"], ns["limiter"], ns["canonical_phone"]
    twofactor = ns["TWOFACTOR"]
    from_twofactor = __import__((__package__ + ".twofactor") if __package__ else "twofactor",
                                fromlist=["password_fingerprint"])
    password_fingerprint = from_twofactor.password_fingerprint

    bp = Blueprint("api", __name__, url_prefix="/api/v1")
    # compared when the phone is unknown, so the answer takes the same time either way
    dummy_hash = generate_password_hash(secrets.token_hex(16))

    # ------------------------------------------------------------------ helpers
    def error(code, message, status):
        return jsonify({"error": {"code": code, "message": translate(message)}}), status

    @bp.errorhandler(HTTPException)
    def http_error(exc):
        names = {400: "bad_request", 401: "unauthorized", 403: "forbidden", 404: "not_found", 409: "conflict",
                 413: "too_large", 429: "too_many_requests"}
        messages = {429: "محاولات كثيرة. انتظر قليلًا ثم حاول مجددًا.", 413: "الملفات أكبر من المسموح",
                    409: "لا يمكن تنفيذ هذا الإجراء في حالة الطلب الحالية", 404: "غير موجود"}
        return error(names.get(exc.code, "error"), messages.get(exc.code, exc.name), exc.code)

    def json_body():
        data = request.get_json(silent=True)
        return data if isinstance(data, dict) else {}

    def customer_security_version(customer_id):
        return twofactor["customer_security"](customer_id).session_version

    def issue_tokens(customer, family=None):
        access, refresh = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        now = datetime.utcnow()
        db.session.add(ApiToken(
            customer_id=customer.id, family=family or secrets.token_hex(16),
            access_hash=digest(access), refresh_hash=digest(refresh),
            access_expires_at=now + ACCESS_TTL, refresh_expires_at=now + REFRESH_TTL,
            session_version=customer_security_version(customer.id),
        ))
        # housekeeping: this customer's long-dead tokens
        db.session.execute(db.delete(ApiToken).where(
            ApiToken.customer_id == customer.id, ApiToken.refresh_expires_at < now - timedelta(days=1)))
        db.session.commit()
        return {"access_token": access, "refresh_token": refresh, "token_type": "Bearer",  # nosec B105 - OAuth token type name, not a secret
                "expires_in": int(ACCESS_TTL.total_seconds())}

    def phone_key():
        phone = canonical_phone(str(json_body().get("phone", "")))
        return "api-login:" + hashlib.sha256(f"{app.secret_key}|{phone}".encode()).hexdigest()[:24]

    def ticket_key():
        return "api-2fa:" + digest(str(json_body().get("ticket", "")))[:24]

    # ------------------------------------------------------------------ request identity
    @bp.before_request
    def authenticate():
        g.api_request = True
        g.api_customer_id = None
        language = (request.headers.get("Accept-Language") or "ru")[:2].lower()
        g.api_locale = language if language in ("ru", "en", "ar") else "ru"
        if request.endpoint in PUBLIC_ENDPOINTS or request.method == "OPTIONS":
            return None
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        token = db.session.execute(db.select(ApiToken).where(
            ApiToken.access_hash == digest(header[7:].strip()))).scalar_one_or_none()
        now = datetime.utcnow()
        if (token is None or token.revoked_at is not None or token.access_expires_at <= now
                or token.session_version != customer_security_version(token.customer_id)):
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        customer = db.session.get(Customer, token.customer_id)
        if customer is None or not customer.password:
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        g.api_customer_id, g.api_token = customer.id, token
        ns["use_db_identity"]("customer", customer.id)
        return None

    @bp.after_request
    def dev_cors(response):
        """Only for the browser preview of the app during development (OFFICE_API_DEV_ORIGINS); off by default.
        The native app does not need CORS, and no cookies are ever accepted here."""
        allowed = {o.strip() for o in os.environ.get("OFFICE_API_DEV_ORIGINS", "").split(",") if o.strip()}
        origin = request.headers.get("Origin", "")
        if origin and origin in allowed:
            response.headers["Access-Control-Allow-Origin"] = origin
            response.headers["Access-Control-Allow-Headers"] = "Authorization, Content-Type, Accept-Language"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Max-Age"] = "600"
            response.headers.add("Vary", "Origin")
        return response

    # ------------------------------------------------------------------ auth
    @bp.post("/auth/login")
    @limiter.limit("20 per minute")
    @limiter.limit("10 per 15 minutes", key_func=phone_key)
    def login():
        body = json_body()
        phone, password = canonical_phone(str(body.get("phone", ""))), str(body.get("password", ""))
        customer = Customer.query.filter_by(phone=phone).first() if phone else None
        # staff accounts and guests never sign in here; the answer does not say which part was wrong
        if customer is None or not customer.password:
            check_password_hash(dummy_hash, password)
            return error("invalid_credentials", "بيانات الدخول غير صحيحة", 401)
        if not check_password_hash(customer.password, password):
            return error("invalid_credentials", "بيانات الدخول غير صحيحة", 401)
        credential = twofactor["credential_for"]("customer", customer.id)
        if twofactor["is_enabled"](credential):
            ticket = secrets.token_urlsafe(32)
            db.session.add(ApiLoginTicket(
                customer_id=customer.id, ticket_hash=digest(ticket),
                password_fingerprint=password_fingerprint(customer.password),
                expires_at=datetime.utcnow() + TICKET_TTL,
            ))
            if credential.method == "email":
                twofactor["send_email_code"](customer, "login", quiet=True)
            db.session.commit()
            return jsonify({"mfa_required": True, "method": credential.method, "ticket": ticket})
        return jsonify(issue_tokens(customer))

    def open_ticket(raw):
        row = db.session.execute(db.select(ApiLoginTicket).where(
            ApiLoginTicket.ticket_hash == digest(str(raw or "")))).scalar_one_or_none()
        if row is None or row.used_at is not None or row.expires_at <= datetime.utcnow():
            return None, None
        customer = db.session.get(Customer, row.customer_id)
        if customer is None or password_fingerprint(customer.password) != row.password_fingerprint:
            return None, None
        return row, customer

    @bp.post("/auth/2fa")
    @limiter.limit("20 per minute")
    @limiter.limit("10 per 15 minutes", key_func=ticket_key)
    def second_step():
        body = json_body()
        row, customer = open_ticket(body.get("ticket"))
        if row is None:
            return error("ticket_expired", "انتهت مهلة الدخول، أدخل كلمة المرور مجددًا", 401)
        try:
            ok, used, message = twofactor["verify_factor"]("customer", customer, str(body.get("code", "")))
        except from_twofactor.TwoFactorUnavailable:
            db.session.rollback()
            return error("unavailable", "تسجيل الدخول متوقف مؤقتًا. حاول لاحقًا.", 503)
        if not ok:
            return error("invalid_code", message, 401)
        # the ticket works once: consumed in the database (not in Redis), so a Redis outage cannot reopen it
        consumed = db.session.execute(db.update(ApiLoginTicket).where(
            ApiLoginTicket.id == row.id, ApiLoginTicket.used_at.is_(None)).values(used_at=datetime.utcnow())).rowcount
        if consumed != 1:
            db.session.rollback()
            return error("ticket_expired", "انتهت مهلة الدخول، أدخل كلمة المرور مجددًا", 401)
        twofactor["record"]("customer", customer.id, "login_" + used, actor="app")
        return jsonify(issue_tokens(customer))

    @bp.post("/auth/2fa/resend")
    @limiter.limit("5 per 15 minutes", key_func=ticket_key)
    def resend_code():
        row, customer = open_ticket(json_body().get("ticket"))
        if row is None:
            return error("ticket_expired", "انتهت مهلة الدخول، أدخل كلمة المرور مجددًا", 401)
        credential = twofactor["credential_for"]("customer", customer.id)
        if not twofactor["is_enabled"](credential) or credential.method != "email":
            abort(409)
        message = twofactor["send_email_code"](customer, "login")
        db.session.commit()
        if message:
            return error("not_sent", message, 429)
        return jsonify({"sent": True})

    @bp.post("/auth/refresh")
    @limiter.limit("60 per minute")
    def refresh():
        token = db.session.execute(db.select(ApiToken).where(
            ApiToken.refresh_hash == digest(str(json_body().get("refresh_token", ""))))).scalar_one_or_none()
        now = datetime.utcnow()
        if token is None:
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        if token.rotated_at is not None or token.revoked_at is not None:
            # an old refresh token came back: someone else may hold the newer one -> end the whole chain
            db.session.execute(db.update(ApiToken).where(ApiToken.family == token.family, ApiToken.revoked_at.is_(None))
                               .values(revoked_at=now))
            twofactor["record"]("customer", token.customer_id, "token_reuse", actor="app")
            db.session.commit()
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        customer = db.session.get(Customer, token.customer_id)
        if (token.refresh_expires_at <= now or customer is None or not customer.password
                or token.session_version != customer_security_version(customer.id)):
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        rotated = db.session.execute(db.update(ApiToken).where(
            ApiToken.id == token.id, ApiToken.rotated_at.is_(None), ApiToken.revoked_at.is_(None),
        ).values(rotated_at=now, revoked_at=now)).rowcount
        if rotated != 1:
            db.session.rollback()
            return error("unauthorized", "سجّل الدخول من جديد", 401)
        return jsonify(issue_tokens(customer, family=token.family))

    @bp.post("/auth/logout")
    def logout():
        db.session.execute(db.update(ApiToken).where(
            ApiToken.family == g.api_token.family, ApiToken.revoked_at.is_(None)).values(revoked_at=datetime.utcnow()))
        db.session.commit()
        return jsonify({"ok": True})

    # ------------------------------------------------------------------ profile and catalogue
    @bp.get("/me")
    def me():
        customer = db.session.get(Customer, g.api_customer_id)
        credential = twofactor["credential_for"]("customer", customer.id)
        enabled = twofactor["is_enabled"](credential)
        return jsonify({"name": customer.name, "phone": customer.phone, "email": customer.email or "",
                        "two_factor": {"enabled": enabled, "method": credential.method if enabled else None}})

    @bp.get("/catalog")
    @limiter.limit("120 per minute")
    def catalog():
        services, prices = ns["PUBLIC_SERVICES"], ns["SERVICE_PRICES"]
        groups = []
        for key, (label, slugs) in ns["SERVICE_GROUPS"].items():
            groups.append({"key": key, "name": translate(label), "services": [{
                "slug": slug, "name": translate(services[slug].name), "translation": services[slug].translation,
                "price_from": prices[slug][0] if slug in prices else None,
                "unit": translate(prices[slug][1]) if slug in prices else "",
            } for slug in slugs if slug in services]})
        return jsonify({
            "groups": groups,
            "languages": [{"code": code, "name": translate(name)} for code, name in ns["TRANSLATION_LANGUAGES"].items()],
            "cities": [{"code": code, "name": translate(name)} for code, name in ns["CITIES"].items()],
            "delivery": [{"code": code, "name": translate(name)} for code, name in ns["DELIVERY_OPTIONS"].items()],
            "payment": [{"code": code, "name": translate(name)} for code, name in ns["PAYMENT_PREFERENCES"].items()],
        })

    # ------------------------------------------------------------------ orders
    def order_json(order, detail=False):
        code = STATUS_CODES.get(order.status, "review")
        transaction = order.transaction
        data = {
            "id": order.id, "service": translate(order.service_type), "status": code,
            "status_label": translate(order.status), "created_at": order.request_date.isoformat() if order.request_date else None,
            "progress": PROGRESS.index(code) if code in PROGRESS else None, "progress_steps": len(PROGRESS),
            "total": float(transaction.total) if transaction and transaction.total is not None else None,
            "remaining": float(transaction.remaining_amount) if transaction and transaction.remaining_amount is not None else None,
        }
        if detail:
            details, workflow = order.details, order.workflow
            data.update({
                "description": order.description or "",
                "languages": {"source": list(order.languages.source_codes), "target": list(order.languages.target_codes)}
                if order.languages else None,
                "delivery": workflow.delivery if workflow else None,
                "tracking_number": (details.tracking_number if details else "") or "",
                "files": [{"id": f.id, "type": f.file_type} for f in order.files],
                "can_answer_quote": order.status == ns["QUOTE"] and bool(transaction),
                "can_pay": bool(ns["can_pay_order"](order)),
                "has_result": bool(details and details.result_path and order.status in {ns["READY"], ns["SHIPPED"], ns["COMPLETE"]}),
                "timeline": [{"status": STATUS_CODES.get(e.to_status, ""), "label": translate(e.to_status),
                              "at": e.created_at.isoformat()} for e in order.events if e.to_status],
            })
        return data

    def my_order(order_id):
        order = ServiceRequest.query.filter_by(id=order_id, customer_id=g.api_customer_id).first()
        if order is None:
            abort(404)
        return order

    @bp.get("/orders")
    def orders():
        rows = ServiceRequest.query.options(selectinload(ServiceRequest.transaction)).filter_by(
            customer_id=g.api_customer_id).order_by(ServiceRequest.request_date.desc()).limit(100).all()
        return jsonify({"orders": [order_json(order) for order in rows]})

    @bp.get("/orders/<int:order_id>")
    def order_detail(order_id):
        return jsonify(order_json(my_order(order_id), detail=True))

    def order_key():
        return f"api-order:{g.get('api_customer_id')}"

    @bp.post("/orders")
    @limiter.limit("15 per hour", key_func=order_key)
    def create_order():
        if request.content_length and request.content_length > 16 * 1024 * 1024:
            abort(413)
        slug = request.form.get("service", "")
        service = ns["PUBLIC_SERVICES"].get(slug)
        service_type = service.name if service else ""
        selected = {field: list(dict.fromkeys(request.form.getlist(field))) for field in ("source_codes", "target_codes")}
        city = request.form.get("city", ns["DEFAULT_CITY"])
        outcome = ns["submit_order"](ns["ACTIVE_SERVICES_BY_NAME"].get(service_type), service_type, selected, city,
                                     g.api_customer_id, False, channel="app")
        if outcome.kind == "error":
            return error("invalid", outcome.message, 400)
        if outcome.kind == "duplicate":
            return jsonify({"duplicate": True}), 200
        if outcome.kind != "created":
            return error("failed", "حدث خطأ أثناء تقديم الطلب", 500)
        return jsonify(order_json(outcome.order, detail=True)), 201

    @bp.post("/orders/<int:order_id>/quote/accept")
    @limiter.limit("20 per hour")
    def quote_accept(order_id):
        if ns["accept_quote_for_customer"](order_id, json_body().get("total")) is None:
            return error("price_changed", "تغيّر السعر. راجع العرض الجديد قبل قبوله.", 409)
        return jsonify(order_json(my_order(order_id), detail=True))

    @bp.post("/orders/<int:order_id>/quote/reject")
    @limiter.limit("20 per hour")
    def quote_reject(order_id):
        ns["reject_quote_for_customer"](ns["customer_quote_order"](order_id, check_csrf=False))
        return jsonify(order_json(my_order(order_id), detail=True))

    @bp.post("/orders/<int:order_id>/quote/change")
    @limiter.limit("20 per hour")
    def quote_change(order_id):
        comment = str(json_body().get("comment", "")).strip()
        if not 3 <= len(comment) <= 500:
            return error("invalid", "اكتب ما تريد تعديله في العرض", 400)
        ns["change_quote_for_customer"](ns["customer_quote_order"](order_id, check_csrf=False), comment)
        return jsonify(order_json(my_order(order_id), detail=True))

    @bp.post("/orders/<int:order_id>/payment")
    @limiter.limit("30 per hour")
    def payment(order_id):
        payments = app.extensions["payments_api"]
        my_order(order_id)
        if not app.config["PAYMENT_GATEWAY"].configured:
            return error("payment_unavailable", "الدفع الإلكتروني غير متاح حاليًا. يمكنك الدفع بالتحويل البنكي أو في المكتب.", 503)
        kind, value = payments["open_checkout"](order_id)
        if kind == "redirect":
            return jsonify({"confirmation_url": value})
        if kind == "error":
            return error("payment_unavailable", "تعذّر فتح صفحة الدفع، حاول مجددًا", 502)
        return jsonify({"state": value})

    @bp.post("/orders/<int:order_id>/payment/refresh")
    @limiter.limit("60 per hour")
    def payment_refresh(order_id):
        payments = app.extensions["payments_api"]
        if not app.config["PAYMENT_GATEWAY"].configured:
            return jsonify({"state": None, "order": order_json(my_order(order_id), detail=True)})
        try:
            checkout = payments["refresh_checkout"](order_id)
        except payments["PaymentError"]:
            db.session.rollback()
            return error("payment_unavailable", "تعذّر التحقق من الدفع الآن", 502)
        return jsonify({"state": checkout.state if checkout else None, "order": order_json(my_order(order_id), detail=True)})

    @bp.get("/orders/<int:order_id>/result")
    def result(order_id):
        order = my_order(order_id)
        details = order.details
        if order.status not in {ns["READY"], ns["SHIPPED"], ns["COMPLETE"]} or not details or not details.result_path:
            abort(404)
        return ns["serve_office_attachment"](details.result_path, download_name=details.result_name)

    @bp.get("/openapi.json")
    def openapi():
        return send_file(current_app.root_path + "/static/api/openapi.json", mimetype="application/json", max_age=300)

    app.register_blueprint(bp)
