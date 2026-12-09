"""Customer "forgot password": a single-use e-mail link.

* the answer never says whether an account exists;
* the link is built only from OFFICE_PUBLIC_URL (never from the request Host header);
* the token is stored as a hash, lives 30 minutes, works once, a new request cancels the old one,
  and it stops working if the password changed meanwhile;
* opening the link moves the token into the session at once, so it does not stay in the address bar;
* a new password does not log in: the normal login (and its second step) follows; all sessions end.
"""

import hashlib
import os
import secrets
from datetime import datetime, timedelta

from flask import flash, make_response, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

try:
    from .twofactor import password_fingerprint
except ImportError:
    from twofactor import password_fingerprint

TOKEN_TTL = timedelta(minutes=30)
MIN_PASSWORD = 8


def token_hash(token):
    return hashlib.sha256(f"glagol-reset:{token}".encode()).hexdigest()


def register_recovery(app, ns):
    db, Customer, PasswordResetToken = ns["db"], ns["Customer"], ns["PasswordResetToken"]
    translate, limiter, notify = ns["translate"], ns["limiter"], ns["notify"]
    canonical_phone, twofactor = ns["canonical_phone"], ns["TWOFACTOR"]

    def available():
        if app.testing:
            return not app.config.get("RECOVERY_UNAVAILABLE_IN_TESTS")
        return bool(os.environ.get("OFFICE_SMTP_HOST") and os.environ.get("OFFICE_PUBLIC_URL"))

    def public_base():
        return (os.environ.get("OFFICE_PUBLIC_URL") or ("http://localhost" if app.testing else "")).rstrip("/")

    def identifier_key():
        identifier = (request.form.get("identifier") or "").strip().lower()
        return "reset:" + hashlib.sha256(f"{app.secret_key}|{identifier}".encode()).hexdigest()[:24]

    def find_customer(identifier):
        identifier = (identifier or "").strip()
        if not identifier:
            return None
        if "@" in identifier:
            matches = Customer.query.filter(db.func.lower(Customer.email) == identifier.lower(),
                                            Customer.password.is_not(None)).limit(2).all()
            return matches[0] if len(matches) == 1 else None   # shared e-mail: never guess the account
        return Customer.query.filter(Customer.phone.in_({identifier, canonical_phone(identifier)}),
                                     Customer.password.is_not(None)).first()

    def no_store(response):
        response = make_response(response)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/forgot-password", methods=["GET", "POST"])
    @limiter.limit("5 per hour", methods=["POST"])
    @limiter.limit("3 per hour", methods=["POST"], key_func=identifier_key)
    def forgot_password():
        if not available():
            return render_template("security/forgot_password.html", available=False)
        if request.method == "POST":
            customer = find_customer(request.form.get("identifier"))
            if customer is not None and customer.email:
                now = datetime.utcnow()
                db.session.execute(db.update(PasswordResetToken).where(
                    PasswordResetToken.customer_id == customer.id, PasswordResetToken.used_at.is_(None)
                ).values(used_at=now))   # a new link cancels the previous ones
                token = secrets.token_urlsafe(32)
                db.session.add(PasswordResetToken(
                    customer_id=customer.id, token_hash=token_hash(token),
                    password_fingerprint=password_fingerprint(customer.password), expires_at=now + TOKEN_TTL,
                ))
                db.session.commit()
                link = f"{public_base()}/reset-password/{token}"
                try:
                    notify.send_email(customer.email, (
                        "Глагол: ссылка для смены пароля — " + link + "\n\n"
                        "Ссылка действует 30 минут и работает один раз. "
                        "Если вы не запрашивали смену пароля, просто проигнорируйте это письмо."
                    ), subject="Глагол: восстановление пароля")
                except Exception as error:
                    app.logger.error("password reset e-mail failed: %s", type(error).__name__)
            # same answer whether the account exists or not
            flash(translate("إن كان الحساب موجودًا وفيه بريد إلكتروني فسيصله رابط لتغيير كلمة المرور خلال دقائق."), "success")
            return redirect(url_for("login"))
        return render_template("security/forgot_password.html", available=True)

    def valid_token(raw):
        if not raw:
            return None
        row = PasswordResetToken.query.filter_by(token_hash=token_hash(raw)).first()
        if row is None or row.used_at is not None or row.expires_at <= datetime.utcnow():
            return None
        customer = db.session.get(Customer, row.customer_id)
        if customer is None or password_fingerprint(customer.password) != row.password_fingerprint:
            return None
        return row

    @app.get("/reset-password/<token>")
    @limiter.limit("20 per hour")
    def reset_password_link(token):
        session["password_reset_token"] = token[:128]
        return redirect(url_for("reset_password"))     # the token leaves the address bar at once

    @app.route("/reset-password", methods=["GET", "POST"])
    @limiter.limit("10 per hour", methods=["POST"])
    def reset_password():
        row = valid_token(session.get("password_reset_token"))
        if row is None:
            session.pop("password_reset_token", None)
            flash(translate("الرابط غير صالح أو انتهت مدته. اطلب رابطًا جديدًا."), "danger")
            return redirect(url_for("forgot_password"))
        if request.method == "POST":
            password = request.form.get("password", "")
            if len(password) < MIN_PASSWORD or password != request.form.get("password_confirm", ""):
                flash(translate("كلمة المرور 8 أحرف على الأقل، ويجب أن يتطابق الحقلان"), "danger")
                return redirect(url_for("reset_password"))
            consumed = db.session.execute(db.update(PasswordResetToken).where(
                PasswordResetToken.id == row.id, PasswordResetToken.used_at.is_(None)
            ).values(used_at=datetime.utcnow())).rowcount
            if consumed != 1:
                db.session.rollback()
                session.pop("password_reset_token", None)
                flash(translate("الرابط غير صالح أو انتهت مدته. اطلب رابطًا جديدًا."), "danger")
                return redirect(url_for("forgot_password"))
            customer = db.session.get(Customer, row.customer_id)
            customer.password = generate_password_hash(password)
            twofactor["customer_security"](customer.id).session_version += 1   # every session ends
            twofactor["record"]("customer", customer.id, "password_reset")
            db.session.commit()
            session.pop("password_reset_token", None)
            session.pop("customer_id", None)
            session.pop("customer_session_version", None)
            try:
                notify.send_email(customer.email, "Глагол: пароль вашего аккаунта изменён. Если это были не вы — свяжитесь с нами.",
                                  subject="Глагол: безопасность аккаунта")
            except Exception as error:
                app.logger.error("password change notice failed: %s", type(error).__name__)
            flash(translate("تم تغيير كلمة المرور. سجّل الدخول بكلمة المرور الجديدة."), "success")
            return redirect(url_for("login"))
        return no_store(render_template("security/reset_password.html"))
