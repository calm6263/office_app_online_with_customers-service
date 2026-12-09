import base64
import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from secrets import compare_digest
from types import SimpleNamespace
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from flask import Blueprint, abort, flash, redirect, request, session, url_for
from sqlalchemy.exc import IntegrityError


if __package__:
    from .order_workflow import PAYMENT, active_customer_id, can_pay_order, status_after_payment
else:
    from order_workflow import PAYMENT, active_customer_id, can_pay_order, status_after_payment


class PaymentError(Exception):
    pass


def payment_amount(value):
    try:
        amount = Decimal(str(value))
        if amount.is_finite() and amount > 0 and amount == amount.quantize(Decimal("0.01")):
            return f"{amount:.2f}"
    except InvalidOperation:
        pass
    return None


class YooKassa:
    def __init__(self, shop_id, secret, public_url):
        self.configured = bool(shop_id and secret and public_url)
        self.authorization = base64.b64encode(f"{shop_id}:{secret}".encode()).decode()
        self.public_url = public_url.rstrip("/")
        if self.configured:
            origin = urlsplit(self.public_url)
            if (origin.scheme != "https" or not origin.hostname or origin.username
                    or origin.path or origin.query or origin.fragment):
                raise ValueError("OFFICE_PUBLIC_URL must be an HTTPS origin")

    def call(self, path, payload=None, key=None):
        headers = {"Authorization": f"Basic {self.authorization}"}
        if payload is not None:
            headers.update({"Content-Type": "application/json", "Idempotence-Key": key})
        msg = Request(
            f"https://api.yookassa.ru/v3/payments{path}",
            data=json.dumps(payload).encode() if payload is not None else None,
            headers=headers,
        )
        try:
            with urlopen(msg, timeout=10) as result:  # nosec B310 - fixed https://api.yookassa.ru URL
                payment = json.load(result)
        except (URLError, OSError, ValueError) as exc:
            raise PaymentError("Payment provider unavailable") from exc
        if not isinstance(payment, dict):
            raise PaymentError("Invalid payment response")
        return payment

    def create(self, checkout, request_id):
        return self.call("", {
            "amount": {"value": checkout.amount, "currency": "RUB"},
            "capture": True,
            "confirmation": {
                "type": "redirect",
                "return_url": self.public_url + url_for("payments.payment_return", request_id=request_id),
            },
            "description": f"Service request #{request_id}",
            "metadata": {"checkout": checkout.key},
        }, key=checkout.key)

    def get(self, payment_id):
        return self.call("/" + quote(payment_id, safe=""))

    def list_payments(self, created_since):
        """Payments created since a moment (used to find a payment whose id we never stored)."""
        stamp = created_since.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        result = self.call(f"?created_at.gte={quote(stamp)}&limit=100")
        items = result.get("items")
        return items if isinstance(items, list) else []


def lock_checkout_changes(db):
    """One money change at a time (quotes, payments, balances); held until the transaction ends."""
    if db.engine.dialect.name == "sqlite":
        db.session.execute(db.text("BEGIN IMMEDIATE"))
    else:
        db.session.execute(db.text("SELECT pg_advisory_xact_lock(730501)"))


def register_payments(app, db, service_request_model, transaction_model, checkout_model):
    routes = Blueprint("payments", __name__)

    def provider():
        gateway = app.config["PAYMENT_GATEWAY"]
        if not gateway.configured:
            abort(404)
        return gateway

    def customer_request(request_id):
        customer_id = active_customer_id()
        if not customer_id:
            abort(404)
        return service_request_model.query.filter_by(
            id=request_id, customer_id=customer_id,
        ).first_or_404()

    def reconcile(transaction_id, key, remote, register=False):
        lock_checkout_changes(db)
        checkout = db.session.get(checkout_model, transaction_id, populate_existing=True)
        if checkout is None or checkout.key != key:
            raise PaymentError("Checkout was replaced")

        amount = remote.get("amount")
        metadata = remote.get("metadata")
        remote_id = remote.get("id")
        if (not isinstance(remote_id, str) or not remote_id or len(remote_id) > 64
                or not isinstance(amount, dict) or not isinstance(metadata, dict)
                or metadata.get("checkout") != key
                or payment_amount(amount.get("value")) != checkout.amount
                or amount.get("currency") != "RUB"):
            raise PaymentError("Payment verification mismatch")
        if register and checkout.provider_id is None:
            checkout.provider_id = remote_id
        if remote_id != checkout.provider_id:
            raise PaymentError("Payment identifier mismatch")
        if checkout.state == "paid":
            return checkout
        if remote.get("status") == "canceled":
            checkout.state = "canceled"
            return checkout
        if remote.get("status") != "succeeded" or remote.get("paid") is not True:
            return checkout

        transaction = db.session.get(transaction_model, checkout.transaction_id)
        if transaction is None or payment_amount(transaction.remaining_amount) != checkout.amount:
            raise PaymentError("Transaction balance changed")

        transaction.payment_status = "مدفوعة"
        transaction.payment_method = "أونلاين"
        transaction.paid_amount = transaction.total
        transaction.remaining_amount = 0
        transaction.paid_by = "ЮKassa"
        transaction.paid_date = datetime.now().strftime("%Y-%m-%d")
        transaction.is_pending = False
        if transaction.service_request and transaction.service_request.status == PAYMENT:
            transaction.service_request.status = status_after_payment(transaction.service_request)
        checkout.state = "paid"
        return checkout

    def flash_status(checkout):
        if checkout and checkout.state == "paid":
            flash("تم تأكيد الدفع", "success")
        elif checkout and checkout.state == "canceled":
            flash("أُلغي الدفع، يمكنك المحاولة مجددًا", "warning")
        else:
            flash("الدفع قيد الانتظار", "info")

    def open_checkout(request_id):
        """Create or resume the provider checkout for the current customer's order.
        Returns ("redirect", https_url) or ("status", state | None) or ("error", None). Shared with the mobile API."""
        gateway = provider()
        lock_checkout_changes(db)
        service_request = customer_request(request_id)
        if not can_pay_order(service_request):
            abort(409)
        transaction = service_request.transaction
        amount = payment_amount(transaction.remaining_amount) if transaction else None
        if not amount:
            abort(409)

        checkout = db.session.get(checkout_model, transaction.id)
        if checkout is None or checkout.state == "canceled":
            try:
                if checkout is not None:
                    db.session.execute(db.delete(checkout_model).where(
                        checkout_model.transaction_id == transaction.id,
                        checkout_model.state == "canceled",
                    ))
                checkout = checkout_model(transaction_id=transaction.id, amount=amount)
                db.session.add(checkout)
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                checkout = db.session.get(checkout_model, transaction.id)
        if checkout is None or checkout.amount != amount or checkout.state == "paid":
            abort(409)
        # Release the write lock before going to the provider.
        db.session.commit()

        try:
            transaction_id, key = checkout.transaction_id, checkout.key
            register = checkout.provider_id is None
            if register:
                # The provider guarantees idempotency for 24 hours.
                if checkout.created_at < datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(hours=23):
                    raise PaymentError("Unresolved checkout requires reconciliation")
                remote = gateway.create(checkout, request_id)
            else:
                remote = gateway.get(checkout.provider_id)
            checkout = reconcile(transaction_id, key, remote, register=register)
            db.session.commit()
            if remote.get("status") == "pending":
                target = (remote.get("confirmation") or {}).get("confirmation_url", "")
                if urlsplit(target).scheme == "https" and urlsplit(target).hostname:
                    return "redirect", target
            return "status", checkout.state if checkout else None
        except PaymentError:
            db.session.rollback()
            app.logger.warning("Unable to start checkout for request %s", request_id)
            return "error", None

    def refresh_checkout(request_id):
        """Ask the provider for the current state (after the customer returns). Returns state or None; raises PaymentError."""
        gateway = provider()
        service_request = customer_request(request_id)
        checkout = db.session.get(checkout_model, service_request.transaction_id) if service_request.transaction_id else None
        if checkout and checkout.provider_id:
            checkout = reconcile(checkout.transaction_id, checkout.key, gateway.get(checkout.provider_id))
            db.session.commit()
        return checkout

    @routes.post("/requests/<int:request_id>/pay")
    def start_payment(request_id):
        token = session.get("checkout_csrf")
        if not token or not compare_digest(token, request.form.get("csrf_token", "")):
            abort(400)
        kind, value = open_checkout(request_id)
        if kind == "redirect":
            return redirect(value, code=303)
        if kind == "error":
            flash("تعذّر فتح صفحة الدفع، حاول مجددًا", "warning")
        else:
            flash_status(SimpleNamespace(state=value) if value else None)
        return redirect(url_for("view_request", request_id=request_id), code=303)

    @routes.get("/requests/<int:request_id>/payment-return")
    def payment_return(request_id):
        try:
            checkout = refresh_checkout(request_id)
            flash_status(checkout)
        except PaymentError:
            db.session.rollback()
            flash("تعذّر التحقق من الدفع الآن", "warning")
        return redirect(url_for("view_request", request_id=request_id), code=303)

    def reconcile_pending(now=None):
        """Periodic safety net: finish payments whose id was never stored, expire dead attempts,
        re-check pending ones (missed webhooks). Returns the number of checkouts updated."""
        gateway = app.config["PAYMENT_GATEWAY"]
        if not gateway.configured:
            return 0
        now = now or datetime.now(timezone.utc).replace(tzinfo=None)
        updated = 0
        pending = checkout_model.query.filter(
            checkout_model.state == "pending", checkout_model.created_at < now - timedelta(minutes=5),
        ).order_by(checkout_model.created_at).limit(100).all()
        for checkout in pending:
            transaction_id, key, created = checkout.transaction_id, checkout.key, checkout.created_at
            try:
                if checkout.provider_id:
                    reconcile(transaction_id, key, gateway.get(checkout.provider_id))
                else:
                    match = next((item for item in gateway.list_payments(created - timedelta(minutes=5))
                                  if isinstance(item, dict) and (item.get("metadata") or {}).get("checkout") == key), None)
                    if match is not None:
                        reconcile(transaction_id, key, match, register=True)
                    elif created < now - timedelta(hours=24):
                        # the provider's idempotency window is over and no payment exists: let the customer retry
                        db.session.get(checkout_model, transaction_id).state = "canceled"
                    else:
                        continue
                db.session.commit()
                updated += 1
            except PaymentError:
                db.session.rollback()
                app.logger.warning("Reconciliation postponed for one checkout")
        return updated

    app.extensions["reconcile_payments"] = reconcile_pending
    app.extensions["payments_api"] = {"open_checkout": open_checkout, "refresh_checkout": refresh_checkout,
                                      "PaymentError": PaymentError}

    @routes.post("/payments/yookassa/webhook")
    def webhook():
        gateway = provider()
        payload = request.get_json(silent=True)
        if isinstance(payload, dict) and str(payload.get("event", "")).startswith("refund."):
            refund = payload.get("object") if isinstance(payload.get("object"), dict) else {}
            payment_id = refund.get("payment_id")
            if not isinstance(payment_id, str) or not payment_id or len(payment_id) > 64:
                abort(400)
            checkout = checkout_model.query.filter_by(provider_id=payment_id).first()
            hook = app.config.get("PAYMENT_REFUND_HOOK")
            if checkout is not None and hook is not None:
                try:
                    remote = gateway.get(payment_id)  # never trust the notification body
                    refunded = (remote.get("refunded_amount") or {}).get("value")
                    if payment_amount(refunded):
                        hook(checkout.transaction_id, payment_amount(refunded))
                        db.session.commit()
                except PaymentError:
                    db.session.rollback()
                    return "", 503
            return "", 200
        payment = payload.get("object") if isinstance(payload, dict) else None
        remote_id = payment.get("id") if isinstance(payment, dict) else None
        if not isinstance(remote_id, str) or not remote_id or len(remote_id) > 64:
            abort(400)
        checkout = checkout_model.query.filter_by(provider_id=remote_id).first()
        if checkout is None:
            metadata = payment.get("metadata")
            key = metadata.get("checkout") if isinstance(metadata, dict) else None
            if isinstance(key, str) and checkout_model.query.filter_by(key=key, provider_id=None).first():
                return "", 503
            return "", 200
        try:
            reconcile(checkout.transaction_id, checkout.key, gateway.get(remote_id))
            db.session.commit()
        except PaymentError:
            db.session.rollback()
            app.logger.warning("Unable to reconcile YooKassa notification")
            return "", 503
        return "", 200

    app.register_blueprint(routes)


def checkout_key():
    return uuid4().hex
