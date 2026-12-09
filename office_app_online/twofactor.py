"""Two-step login for every role.

Staff and admins: authenticator app (TOTP), mandatory. Customers: optional, authenticator app or e-mail code.
Everyone who enables it gets ten one-time recovery codes.

Rules kept here in one place (web views below, the API reuses the same functions):
* the password step never logs anyone in: it leaves a short-lived "pending" marker bound to the password;
* TOTP secrets are stored encrypted (OFFICE_TOTP_KEYS, comma-separated Fernet keys, first one encrypts);
  without the key the second step fails closed;
* a code works once (last used time step is stored under a row lock), recovery and e-mail codes are
  consumed with a conditional UPDATE, so two parallel requests cannot both succeed;
* wrong codes are counted in the database (not in the cookie) and lock the second step for a while.
"""

import hashlib
import hmac
import os
import secrets
import time
from datetime import datetime, timedelta

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from flask import Blueprint, abort, current_app, flash, make_response, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

ISSUER = "Глагол"
PENDING_SECONDS = 300          # time to finish the second step after the password
REAUTH_SECONDS = 300           # password re-check before changing security settings
ENROLL_TTL = timedelta(minutes=15)
EMAIL_CODE_TTL = timedelta(minutes=10)
EMAIL_RESEND_SECONDS = 60
EMAIL_CODES_PER_HOUR = 5
EMAIL_CODE_ATTEMPTS = 5
MAX_FAILURES = 10
LOCK_TIME = timedelta(minutes=15)
RECOVERY_CODES = 10

EVENT_LABELS = {
    "enabled": "فُعّلت المصادقة الثنائية",
    "changed": "غُيّرت طريقة المصادقة أو الهاتف",
    "disabled": "أُوقفت المصادقة الثنائية",
    "codes_renewed": "أُنشئت رموز احتياطية جديدة",
    "reset_by_admin": "أعاد المدير ضبط المصادقة الثنائية",
    "login_totp": "دخول بتطبيق المصادقة",
    "login_email": "دخول برمز البريد",
    "login_recovery": "دخول برمز احتياطي",
    "recovery_used": "استُخدم رمز احتياطي",
    "locked": "قُفل الدخول مؤقتًا بعد محاولات خاطئة",
    "password_reset": "غُيّرت كلمة المرور عبر رابط البريد",  # nosec B105 - event label text
    "token_reuse": "أُعيد استعمال رمز تطبيق قديم فأُلغيت جلسة التطبيق",  # nosec B105 - event label text
}


class TwoFactorUnavailable(Exception):
    """Encryption key missing or broken: the second step cannot be checked, so it fails closed."""


def _fernet():
    keys = [key.strip() for key in os.environ.get("OFFICE_TOTP_KEYS", "").split(",") if key.strip()]
    if not keys:
        raise TwoFactorUnavailable("OFFICE_TOTP_KEYS is not set")
    try:
        return MultiFernet([Fernet(key.encode()) for key in keys])
    except (ValueError, TypeError) as error:
        raise TwoFactorUnavailable("OFFICE_TOTP_KEYS is invalid") from error


def encrypt_secret(secret):
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(token):
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as error:
        raise TwoFactorUnavailable("TOTP secret cannot be decrypted") from error


def normalise_code(raw):
    return "".join(ch for ch in str(raw or "") if ch.isalnum()).lower()[:32]


def password_fingerprint(password_hash):
    """Changes whenever the password changes; binds a pending second step to the password it followed."""
    return hashlib.sha256((password_hash or "").encode()).hexdigest()[:16]


def recovery_hash(credential_id, code):
    return hashlib.sha256(f"glagol-recovery:{credential_id}:{normalise_code(code)}".encode()).hexdigest()


def format_recovery(code):
    return "-".join(code[i:i + 4] for i in range(0, len(code), 4))


def otpauth_uri(secret, label):
    return pyotp.TOTP(secret).provisioning_uri(name=label, issuer_name=ISSUER)


def qr_data_uri(uri):
    return segno.make(uri, error="m").svg_data_uri(scale=5, border=2, dark="#0f2a30", light="#ffffff")


def register_twofactor(app, ns):
    db = ns["db"]
    User, Customer = ns["User"], ns["Customer"]
    UserSecurity, CustomerSecurity = ns["UserSecurity"], ns["CustomerSecurity"]
    MfaCredential, MfaRecoveryCode, MfaEmailCode = ns["MfaCredential"], ns["MfaRecoveryCode"], ns["MfaEmailCode"]
    SecurityEvent = ns["SecurityEvent"]
    translate, limiter, notify = ns["translate"], ns["limiter"], ns["notify"]
    user_security, end_user_sessions = ns["user_security"], ns["end_user_sessions"]

    bp = Blueprint("security", __name__, url_prefix="/security")

    # ------------------------------------------------------------------ policy
    def staff_mfa_required():
        if app.testing and not app.config.get("MFA_IN_TESTS"):
            return False
        return os.environ.get("OFFICE_STAFF_2FA_REQUIRED", "1") != "0"

    def email_available():
        """E-mail codes only when a mail server is configured; otherwise a customer could lock himself out."""
        return bool(os.environ.get("OFFICE_SMTP_HOST")) or app.testing

    def metric(event):
        counter = ns.get("MFA_EVENTS")
        if counter is not None:
            counter.labels(event=event).inc()

    def record(kind, account_id, event, actor=""):
        db.session.add(SecurityEvent(account_kind=kind, account_id=account_id, event=event, actor=actor[:60]))
        metric(event)

    # ------------------------------------------------------------------ accounts
    def load_account(kind, account_id):
        model = User if kind == "staff" else Customer
        return db.session.get(model, account_id) if account_id else None

    def credential_for(kind, account_id, create=False, lock=False):
        column = MfaCredential.user_id if kind == "staff" else MfaCredential.customer_id
        query = db.select(MfaCredential).where(column == account_id)
        if lock:
            query = query.with_for_update()
        credential = db.session.execute(query).scalar_one_or_none()
        if credential is None and create:
            credential = MfaCredential(**({"user_id": account_id} if kind == "staff" else {"customer_id": account_id}))
            db.session.add(credential)
            db.session.flush()
        return credential

    def is_enabled(credential):
        return bool(credential and credential.confirmed_at and credential.method)

    def customer_security(customer_id):
        record_ = db.session.get(CustomerSecurity, customer_id)
        if record_ is None:
            record_ = CustomerSecurity(customer_id=customer_id, session_version=1)
            db.session.add(record_)
            db.session.flush()
        return record_

    def end_account_sessions(kind, account):
        if kind == "staff":
            end_user_sessions(account)
        else:
            customer_security(account.id).session_version += 1

    def current_account():
        """The fully logged-in account (password + second step where required)."""
        if session.get("user"):
            user = User.query.filter_by(username=session["user"]).first()
            return ("staff", user) if user else (None, None)
        if session.get("customer_id"):
            customer = db.session.get(Customer, session["customer_id"])
            return ("customer", customer) if customer and customer.password else (None, None)
        return None, None

    def refresh_current_session(kind, account):
        if kind == "staff":
            session["user_session_version"] = user_security(account).session_version
            session["user_mfa"] = True
        else:
            session["customer_session_version"] = customer_security(account.id).session_version

    # ------------------------------------------------------------------ login flow
    def begin_login(kind, account, next_slug=None):
        """Called after a correct password. Returns the response that continues the login."""
        credential = credential_for(kind, account.id)
        if is_enabled(credential) or (kind == "staff" and staff_mfa_required()):
            session["mfa_pending"] = {
                "kind": kind, "id": account.id, "pv": password_fingerprint(account.password),
                "exp": int(time.time()) + PENDING_SECONDS, "next": next_slug or "",
                "mode": "verify" if is_enabled(credential) else "enroll",
            }
            if is_enabled(credential):
                if credential.method == "email":
                    send_email_code(account, "login", quiet=True)
                db.session.commit()
                return redirect(url_for("security.verify"))
            db.session.commit()
            return redirect(url_for("security.setup"))
        return complete_login(kind, account, mfa=False, next_slug=next_slug)

    def complete_login(kind, account, mfa, next_slug=None):
        session.pop("mfa_pending", None)
        session.pop("mfa_reauth", None)
        session.pop("order_csrf", None)
        session.pop("checkout_csrf", None)
        if kind == "staff":
            session.pop("customer_id", None)
            session.pop("guest_customer_id", None)
            session["user"] = account.username
            session["user_session_version"] = user_security(account).session_version
            session["user_mfa"] = bool(mfa)
            db.session.commit()
            return redirect(url_for("employee_requests"))
        session.pop("user", None)
        session["customer_id"] = account.id
        session["customer_session_version"] = customer_security(account.id).session_version
        db.session.commit()
        if next_slug:
            return redirect(url_for("new_service_request", service=next_slug))
        return redirect(url_for("customer_dashboard"))

    def pending_login():
        """The pending second step, or None when it expired / the password changed / the account is gone."""
        data = session.get("mfa_pending")
        if not isinstance(data, dict) or data.get("kind") not in ("staff", "customer"):
            return None, None
        if int(data.get("exp", 0)) < time.time():
            session.pop("mfa_pending", None)
            return None, None
        account = load_account(data["kind"], data.get("id"))
        if account is None or password_fingerprint(account.password) != data.get("pv"):
            session.pop("mfa_pending", None)
            return None, None
        if data["kind"] == "staff":
            security = db.session.get(UserSecurity, account.id)
            if security is not None and not security.is_active:
                session.pop("mfa_pending", None)
                return None, None
        return data, account

    # ------------------------------------------------------------------ factor checks
    def locked(credential):
        return bool(credential.locked_until and credential.locked_until > datetime.utcnow())

    def note_failure(credential):
        credential.failed_count = (credential.failed_count or 0) + 1
        if credential.failed_count >= MAX_FAILURES:
            credential.locked_until = datetime.utcnow() + LOCK_TIME
            credential.failed_count = 0
            kind = "staff" if credential.user_id else "customer"
            record(kind, credential.user_id or credential.customer_id, "locked")

    def check_totp(credential, code, secret_token):
        """Valid for the current 30-second step ±1, and only for a step newer than the last accepted one."""
        if not (len(code) == 6 and code.isdigit()):
            return False
        totp = pyotp.TOTP(decrypt_secret(secret_token))
        now_step = int(time.time()) // 30
        matched = None
        for step in (now_step - 1, now_step, now_step + 1):
            if hmac.compare_digest(totp.at(step * 30), code) and step > (credential.last_used_step or 0):
                matched = step
        if matched is None:
            return False
        credential.last_used_step = matched
        return True

    def email_code_hash(customer_id, purpose, code):
        return hmac.new(app.secret_key.encode(), f"{customer_id}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()

    def check_email_code(customer_id, purpose, code):
        if not (len(code) == 6 and code.isdigit()):
            return False
        now = datetime.utcnow()
        latest = db.session.execute(
            db.select(MfaEmailCode).where(
                MfaEmailCode.customer_id == customer_id, MfaEmailCode.purpose == purpose,
                MfaEmailCode.used_at.is_(None), MfaEmailCode.expires_at > now,
            ).order_by(MfaEmailCode.created_at.desc(), MfaEmailCode.id.desc()).limit(1).with_for_update()
        ).scalar_one_or_none()
        if latest is None or latest.attempts >= EMAIL_CODE_ATTEMPTS:
            return False
        if not hmac.compare_digest(latest.code_hash, email_code_hash(customer_id, purpose, code)):
            latest.attempts += 1
            return False
        consumed = db.session.execute(
            db.update(MfaEmailCode).where(MfaEmailCode.id == latest.id, MfaEmailCode.used_at.is_(None))
            .values(used_at=now)
        ).rowcount
        return consumed == 1

    def use_recovery_code(credential, code):
        if len(code) != 12:
            return False
        consumed = db.session.execute(
            db.update(MfaRecoveryCode).where(
                MfaRecoveryCode.credential_id == credential.id,
                MfaRecoveryCode.code_hash == recovery_hash(credential.id, code),
                MfaRecoveryCode.used_at.is_(None),
            ).values(used_at=datetime.utcnow())
        ).rowcount
        return consumed == 1

    def verify_factor(kind, account, raw_code, allow_recovery=True):
        """Checks a code for an enabled account. Returns (ok, used, message)."""
        credential = credential_for(kind, account.id, lock=True)
        if not is_enabled(credential):
            return False, None, translate("المصادقة الثنائية غير مفعّلة لهذا الحساب")
        if locked(credential):
            return False, None, translate("محاولات خاطئة كثيرة. حاول مجددًا بعد 15 دقيقة.")
        code = normalise_code(raw_code)
        used = None
        if credential.method == "totp" and check_totp(credential, code, credential.secret_enc):
            used = "totp"
        elif credential.method == "email" and kind == "customer" and check_email_code(account.id, "login", code):
            used = "email"
        elif allow_recovery and use_recovery_code(credential, code):
            used = "recovery"
        if used is None:
            note_failure(credential)
            db.session.commit()
            return False, None, translate("الرمز غير صحيح أو انتهت صلاحيته")
        credential.failed_count = 0
        credential.locked_until = None
        return True, used, ""

    def remaining_recovery(credential):
        if not credential:
            return 0
        return db.session.execute(
            db.select(db.func.count(MfaRecoveryCode.id)).where(
                MfaRecoveryCode.credential_id == credential.id, MfaRecoveryCode.used_at.is_(None))
        ).scalar_one()

    def new_recovery_codes(credential):
        db.session.execute(db.delete(MfaRecoveryCode).where(MfaRecoveryCode.credential_id == credential.id))
        alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
        codes = ["".join(secrets.choice(alphabet) for _ in range(12)) for _ in range(RECOVERY_CODES)]
        for code in codes:
            db.session.add(MfaRecoveryCode(credential_id=credential.id, code_hash=recovery_hash(credential.id, code)))
        return [format_recovery(code) for code in codes]

    # ------------------------------------------------------------------ e-mail codes
    def send_email_code(customer, purpose, quiet=False):
        """Creates and sends a 6-digit code. Returns an error message or ''. Cool-down and hourly cap per customer."""
        if not customer.email:
            return translate("لا يوجد بريد إلكتروني في الحساب")
        now = datetime.utcnow()
        recent = db.session.execute(
            db.select(MfaEmailCode.created_at, MfaEmailCode.purpose, MfaEmailCode.used_at,
                      MfaEmailCode.expires_at, MfaEmailCode.attempts).where(
                MfaEmailCode.customer_id == customer.id, MfaEmailCode.created_at > now - timedelta(hours=1))
            .order_by(MfaEmailCode.created_at.desc())
        ).all()
        # cool-down only while a usable code of the same purpose is still waiting in the mailbox:
        # an enrolment code must not block the login code, and a used code must not block the next one
        usable = [row.created_at for row in recent if row.purpose == purpose and row.used_at is None
                  and row.expires_at > now and row.attempts < EMAIL_CODE_ATTEMPTS]
        if usable and (now - usable[0]).total_seconds() < EMAIL_RESEND_SECONDS:
            return "" if quiet else translate("انتظر دقيقة قبل طلب رمز جديد")
        if len(recent) >= EMAIL_CODES_PER_HOUR:
            return translate("طلبت رموزًا كثيرة. حاول بعد ساعة.")
        code = f"{secrets.randbelow(10 ** 6):06d}"
        db.session.add(MfaEmailCode(
            customer_id=customer.id, purpose=purpose, code_hash=email_code_hash(customer.id, purpose, code),
            expires_at=now + EMAIL_CODE_TTL,
        ))
        db.session.flush()
        text = f"Глагол: код для входа — {code}. Он действует 10 минут. Никому его не сообщайте."
        try:
            notify.send_email(customer.email, text, subject="Глагол: код подтверждения")
        except Exception as error:  # the code stays valid; the customer can ask for a new one
            app.logger.error("2fa e-mail failed: %s", type(error).__name__)
            return translate("تعذّر إرسال الرسالة. حاول مجددًا بعد قليل.")
        metric("email_code_sent")
        return ""

    def security_notice(kind, account, text):
        """Best-effort e-mail to a customer about a security change on the account."""
        if kind != "customer" or not getattr(account, "email", None):
            return
        try:
            notify.send_email(account.email, text, subject="Глагол: безопасность аккаунта")
        except Exception as error:
            app.logger.error("security notice failed: %s", type(error).__name__)

    # ------------------------------------------------------------------ views
    def pending_key():
        data = session.get("mfa_pending") or {}
        return "mfa:" + hashlib.sha256(f"{app.secret_key}|{data.get('kind')}|{data.get('id')}".encode()).hexdigest()[:24]

    def no_store(response):
        response = make_response(response)
        response.headers["Cache-Control"] = "no-store"
        return response

    def fail_closed():
        app.logger.error("two-step login unavailable: encryption key missing or invalid")
        return render_template("error_page.html", code=503,
                               title=translate("تسجيل الدخول متوقف مؤقتًا. حاول لاحقًا.")), 503

    @bp.route("/verify", methods=["GET", "POST"])
    @limiter.limit("20 per minute", methods=["POST"])
    @limiter.limit("10 per 15 minutes", methods=["POST"], key_func=pending_key)
    def verify():
        data, account = pending_login()
        if data is None:
            flash(translate("انتهت مهلة الدخول، أدخل كلمة المرور مجددًا"), "warning")
            return redirect(url_for("login"))
        if data["mode"] == "enroll":
            return redirect(url_for("security.setup"))
        credential = credential_for(data["kind"], account.id)
        if not is_enabled(credential):
            session.pop("mfa_pending", None)
            return redirect(url_for("login"))
        try:
            if request.method == "POST":
                if request.form.get("action") == "resend" and credential.method == "email":
                    error = send_email_code(account, "login")
                    db.session.commit()
                    flash(error or translate("أرسلنا رمزًا جديدًا إلى بريدك"), "warning" if error else "success")
                    return redirect(url_for("security.verify"))
                ok, used, message = verify_factor(data["kind"], account, request.form.get("code", ""))
                if ok:
                    record(data["kind"], account.id, "login_" + used)
                    if used == "recovery":
                        left = remaining_recovery(credential)
                        flash(translate("دخلت برمز احتياطي. بقي لديك رموز احتياطية:") + f" {left}", "warning")
                        security_notice(data["kind"], account,
                                        "Глагол: в ваш аккаунт выполнен вход с резервным кодом. Если это были не вы — свяжитесь с нами.")
                    return complete_login(data["kind"], account, mfa=True, next_slug=data.get("next"))
                db.session.commit()
                flash(message, "danger")
                return redirect(url_for("security.verify"))
        except TwoFactorUnavailable:
            db.session.rollback()
            return fail_closed()
        return no_store(render_template(
            "security/verify.html", method=credential.method, kind=data["kind"],
            email_hint=mask_email(getattr(account, "email", "")) if credential.method == "email" else "",
        ))

    def mask_email(address):
        if not address or "@" not in address:
            return ""
        name, domain = address.split("@", 1)
        return (name[:1] + "•••" + (name[-1:] if len(name) > 2 else "")) + "@" + domain

    def setup_identity():
        """Who is enrolling: a staff member forced to enrol at login, or a logged-in account by choice."""
        data, account = pending_login()
        if data is not None and data["mode"] == "enroll":
            return data["kind"], account, True
        kind, account = current_account()
        if kind is None:
            return None, None, False
        if kind == "staff" and staff_mfa_required() and not session.get("user_mfa"):
            return None, None, False
        return kind, account, False

    def reauth_fresh():
        return int(session.get("mfa_reauth", 0)) > time.time()

    @bp.route("/setup", methods=["GET", "POST"])
    @limiter.limit("20 per minute", methods=["POST"])
    def setup():
        kind, account, forced = setup_identity()
        if kind is None:
            return redirect(url_for("login"))
        credential = credential_for(kind, account.id)
        if not forced:
            # changing an existing factor or turning it on needs a fresh password (and code if enabled)
            if not reauth_fresh():
                flash(translate("أكّد كلمة المرور أولًا"), "warning")
                return redirect(url_for("security.overview"))
        method = request.values.get("method", "totp")
        if kind == "staff" or method not in ("totp", "email"):
            method = "totp"
        if method == "email" and (not account.email or not email_available()):
            flash(translate("لا يوجد بريد إلكتروني في الحساب"), "danger")
            return redirect(url_for("security.overview"))
        try:
            credential = credential_for(kind, account.id, create=True, lock=True)
            if locked(credential):
                db.session.commit()
                flash(translate("محاولات خاطئة كثيرة. حاول مجددًا بعد 15 دقيقة."), "danger")
                return redirect(url_for("security.overview") if not forced else url_for("login"))
            fresh = (credential.pending_method == method and credential.pending_created_at
                     and credential.pending_created_at > datetime.utcnow() - ENROLL_TTL)
            if not fresh:
                credential.pending_method = method
                credential.pending_created_at = datetime.utcnow()
                credential.pending_secret_enc = encrypt_secret(pyotp.random_base32()) if method == "totp" else None
                if method == "email":
                    error = send_email_code(account, "enroll", quiet=True)
                    if error:
                        flash(error, "danger")
                db.session.commit()
            if request.method == "POST":
                if request.form.get("action") == "resend" and method == "email":
                    error = send_email_code(account, "enroll")
                    db.session.commit()
                    flash(error or translate("أرسلنا رمزًا جديدًا إلى بريدك"), "warning" if error else "success")
                    return redirect(url_for("security.setup", method=method))
                code = normalise_code(request.form.get("code", ""))
                if method == "totp":
                    ok = check_totp(credential, code, credential.pending_secret_enc)
                else:
                    ok = check_email_code(account.id, "enroll", code)
                if not ok:
                    note_failure(credential)
                    db.session.commit()
                    flash(translate("الرمز غير صحيح أو انتهت صلاحيته"), "danger")
                    return redirect(url_for("security.setup", method=method))
                was_enabled = is_enabled(credential)
                credential.method = method
                credential.secret_enc = credential.pending_secret_enc if method == "totp" else None
                credential.confirmed_at = datetime.utcnow()
                credential.pending_method = credential.pending_secret_enc = credential.pending_created_at = None
                credential.failed_count = 0
                credential.locked_until = None
                codes = new_recovery_codes(credential)
                end_account_sessions(kind, account)
                record(kind, account.id, "changed" if was_enabled else "enabled", actor=session.get("user", ""))
                security_notice(kind, account, "Глагол: двухэтапный вход для вашего аккаунта включён или изменён.")
                if forced:
                    data = session.get("mfa_pending") or {}
                    complete_login(kind, account, mfa=True, next_slug=data.get("next"))
                else:
                    session.pop("mfa_reauth", None)
                    refresh_current_session(kind, account)
                    db.session.commit()
                return no_store(render_template("security/recovery_codes.html", codes=codes, first_time=True))
            secret = decrypt_secret(credential.pending_secret_enc) if method == "totp" else ""
        except TwoFactorUnavailable:
            db.session.rollback()
            return fail_closed()
        label = account.username if kind == "staff" else account.phone
        uri = otpauth_uri(secret, label) if secret else ""
        return no_store(render_template(
            "security/setup.html", method=method, kind=kind, forced=forced,
            qr=qr_data_uri(uri) if uri else "", secret=" ".join(secret[i:i + 4] for i in range(0, len(secret), 4)),
            email_hint=mask_email(account.email or "") if method == "email" else "",
        ))

    @bp.get("")
    def overview():
        kind, account = current_account()
        if kind is None:
            return redirect(url_for("login"))
        credential = credential_for(kind, account.id)
        events = db.session.execute(
            db.select(SecurityEvent).where(SecurityEvent.account_kind == kind, SecurityEvent.account_id == account.id)
            .order_by(SecurityEvent.created_at.desc()).limit(8)
        ).scalars().all()
        return no_store(render_template(
            "security/overview.html", kind=kind, enabled=is_enabled(credential),
            method=credential.method if is_enabled(credential) else None,
            recovery_left=remaining_recovery(credential) if is_enabled(credential) else 0,
            events=events, required=(kind == "staff" and staff_mfa_required()),
            has_email=bool(getattr(account, "email", None)) and email_available(),
        ))

    def check_password(account):
        return bool(account.password and check_password_hash(account.password, request.form.get("password", "")))

    @bp.post("/confirm")
    @limiter.limit("10 per 15 minutes")
    def confirm():
        """Password (+ current code when enabled) before enabling, changing or disabling."""
        kind, account = current_account()
        if kind is None:
            return redirect(url_for("login"))
        action = request.form.get("action", "")
        if action not in ("enable", "change", "disable", "codes"):
            abort(400)
        credential = credential_for(kind, account.id)
        enabled = is_enabled(credential)
        if not check_password(account):
            flash(translate("كلمة المرور غير صحيحة"), "danger")
            return redirect(url_for("security.overview"))
        try:
            if enabled:
                ok, used, message = verify_factor(kind, account, request.form.get("code", ""), allow_recovery=(action != "codes"))
                if not ok:
                    flash(message, "danger")
                    return redirect(url_for("security.overview"))
                if used == "recovery":
                    record(kind, account.id, "recovery_used", actor=session.get("user", ""))
            elif action != "enable":
                abort(400)
        except TwoFactorUnavailable:
            db.session.rollback()
            return fail_closed()
        if action == "disable":
            if kind == "staff" and staff_mfa_required():
                db.session.commit()
                flash(translate("المصادقة الثنائية إلزامية لحسابات الموظفين"), "danger")
                return redirect(url_for("security.overview"))
            db.session.delete(credential)
            end_account_sessions(kind, account)
            refresh_current_session(kind, account)
            record(kind, account.id, "disabled", actor=session.get("user", ""))
            security_notice(kind, account, "Глагол: двухэтапный вход для вашего аккаунта выключен. Если это были не вы — свяжитесь с нами.")
            db.session.commit()
            flash(translate("أُوقفت المصادقة الثنائية"), "success")
            return redirect(url_for("security.overview"))
        if action == "codes":
            codes = new_recovery_codes(credential)
            record(kind, account.id, "codes_renewed", actor=session.get("user", ""))
            db.session.commit()
            return no_store(render_template("security/recovery_codes.html", codes=codes, first_time=False))
        db.session.commit()
        session["mfa_reauth"] = int(time.time()) + REAUTH_SECONDS
        method = request.form.get("method", "totp")
        return redirect(url_for("security.setup", method=method if method in ("totp", "email") else "totp"))

    @bp.post("/cancel")
    def cancel():
        session.pop("mfa_pending", None)
        return redirect(url_for("login"))

    # ------------------------------------------------------------------ admin reset
    def reset_account(kind, account, actor):
        credential = credential_for(kind, account.id)
        if credential is not None:
            db.session.delete(credential)
        end_account_sessions(kind, account)
        record(kind, account.id, "reset_by_admin", actor=actor)
        security_notice(kind, account, "Глагол: администратор сбросил двухэтапный вход вашего аккаунта. Включите его заново в разделе «Безопасность».")

    @bp.post("/admin/reset/<int:user_id>")
    def admin_reset_staff(user_id):
        admin = ns["current_staff_user"]()
        if admin is None or not ns["current_user_is_admin"]():
            abort(403)
        user = db.session.get(User, user_id) or abort(404)
        if user.id == admin.id:
            flash(translate("لإعادة ضبط حسابك استخدم صفحة الأمان"), "danger")
            return redirect(url_for("manage_users"))
        reset_account("staff", user, admin.username)
        db.session.commit()
        flash(translate("أُعيد ضبط المصادقة الثنائية. سيضبطها الموظف عند دخوله التالي."), "success")
        return redirect(url_for("manage_users"))

    @bp.post("/admin/reset-customer")
    def admin_reset_customer():
        admin = ns["current_staff_user"]()
        if admin is None or not ns["current_user_is_admin"]():
            abort(403)
        phone = ns["canonical_phone"](request.form.get("phone", ""))
        customer = Customer.query.filter_by(phone=phone).first() if phone else None
        if customer is None or not is_enabled(credential_for("customer", customer.id)):
            flash(translate("لا يوجد عميل بهذا الرقم مفعّلة لديه المصادقة الثنائية"), "warning")
            return redirect(url_for("manage_users"))
        reset_account("customer", customer, admin.username)
        db.session.commit()
        flash(translate("أُعيد ضبط المصادقة الثنائية للعميل"), "success")
        return redirect(url_for("manage_users"))

    @app.cli.command("reset-2fa")
    def reset_2fa_command():
        """Reset two-step login when nobody can sign in (e.g. the only admin lost the phone).
        Usage: flask reset-2fa then type the staff username or the customer phone."""
        import click
        identifier = click.prompt("Staff username or customer phone").strip()
        ns["use_db_identity"]("system")
        user = User.query.filter_by(username=identifier).first()
        if user is not None:
            reset_account("staff", user, "cli")
        else:
            customer = Customer.query.filter_by(phone=ns["canonical_phone"](identifier)).first()
            if customer is None:
                raise click.ClickException("account not found")
            reset_account("customer", customer, "cli")
        db.session.commit()
        click.echo("two-step login reset; the account sets it up again at next sign-in")

    @app.context_processor
    def twofactor_context():
        return {"staff_mfa_required": staff_mfa_required, "security_event_labels": EVENT_LABELS}

    app.register_blueprint(bp)
    return {
        "begin_login": begin_login, "staff_mfa_required": staff_mfa_required, "customer_security": customer_security,
        "credential_for": credential_for, "is_enabled": is_enabled, "verify_factor": verify_factor,
        "complete_login": complete_login, "pending_login": pending_login, "send_email_code": send_email_code,
        "record": record, "new_recovery_codes": new_recovery_codes,
    }
