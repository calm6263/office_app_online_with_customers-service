import math
import os
import posixpath
import secrets
import shutil
import glob
import threading
import time
import logging
import traceback
import json
import re
from datetime import datetime, timedelta
from pathlib import Path
import click
from flask import abort, g, has_app_context, has_request_context, Flask, render_template, request, redirect, url_for, session, flash, send_file, send_from_directory, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.exceptions import HTTPException
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A3, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle
from xml.sax.saxutils import escape  # nosec B406 - only escapes text for the PDF output, never parses XML
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from arabic_reshaper import reshape
from bidi.algorithm import get_display
import pandas as pd
import io
from sqlalchemy import event, extract, func, case, inspect, Index, and_, or_
from sqlalchemy.orm import load_only, joinedload, selectinload
from sqlalchemy.exc import IntegrityError

if __package__:
    from .banner_image import MAX_BANNER_BYTES, normalize_banner_image
    from .cities import CITIES, DEFAULT_CITY
    from .i18n import locale, register_i18n, translate
    from .languages import LANGUAGES, LANGUAGE_TIERS, TRANSLATION_LANGUAGES
    from . import pricing
    from . import content
    from . import notify
    from . import catalog
    from .catalog import (
        PUBLIC_SERVICES, SERVICES_BY_NAME, ACTIVE_SERVICES_BY_NAME, SERVICE_GROUPS, SERVICE_PRICES, SERVICE_KIND,
    )
    from .i18n import OVERLAY, TRANSLATIONS
    from .order_workflow import (
        CANCELLED, CHANGE_REQUESTED, COMPLETE, CONTACT_METHODS, DELIVERY_OPTIONS, PAYMENT, PRODUCTION, QUOTE, READY, REVIEW, SHIPPED,
        active_customer_id, can_pay_order, order_csrf_token, status_after_payment, verify_order_csrf,
    )
    from .payments import YooKassa, checkout_key, lock_checkout_changes, payment_amount, register_payments
    from .service_catalog import (
        PUBLIC_SERVICES as SEED_SERVICES, SERVICE_GROUPS as SEED_GROUPS, SERVICE_VARIANTS,
        SERVICE_PRICES as SEED_PRICES, PRICE_UNITS, SERVICE_KIND as SEED_KIND, ATTACH_TO, READINESS_TERMS,
    )
else:
    from banner_image import MAX_BANNER_BYTES, normalize_banner_image
    from cities import CITIES, DEFAULT_CITY
    from i18n import locale, register_i18n, translate
    from languages import LANGUAGES, LANGUAGE_TIERS, TRANSLATION_LANGUAGES
    import pricing
    import content
    import notify
    import catalog
    from catalog import (
        PUBLIC_SERVICES, SERVICES_BY_NAME, ACTIVE_SERVICES_BY_NAME, SERVICE_GROUPS, SERVICE_PRICES, SERVICE_KIND,
    )
    from i18n import OVERLAY, TRANSLATIONS
    from order_workflow import (
        CANCELLED, CHANGE_REQUESTED, COMPLETE, CONTACT_METHODS, DELIVERY_OPTIONS, PAYMENT, PRODUCTION, QUOTE, READY, REVIEW, SHIPPED,
        active_customer_id, can_pay_order, order_csrf_token, status_after_payment, verify_order_csrf,
    )
    from payments import YooKassa, checkout_key, lock_checkout_changes, payment_amount, register_payments
    from service_catalog import (
        PUBLIC_SERVICES as SEED_SERVICES, SERVICE_GROUPS as SEED_GROUPS, SERVICE_VARIANTS,
        SERVICE_PRICES as SEED_PRICES, PRICE_UNITS, SERVICE_KIND as SEED_KIND, ATTACH_TO, READINESS_TERMS,
    )


# تحديد المسار الأساسي للمشروع
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)
register_i18n(app)

if os.environ.get("OFFICE_BEHIND_PROXY") == "1":
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=0)

from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

# OFFICE_RATE_LIMITS=off exists only for capacity (load) tests from a single machine, where every virtual user
# shares one IP; it is never set in production, and the startup log says loudly when it is.
RATE_LIMITS_ON = os.environ.get("OFFICE_RATE_LIMITS", "on") != "off"
limiter = Limiter(
    get_remote_address, app=app,
    storage_uri=os.environ.get("OFFICE_REDIS_URL", "memory://"),
    storage_options={"socket_connect_timeout": 1, "socket_timeout": 1},
    in_memory_fallback_enabled=True, swallow_errors=True, strategy="moving-window",
    key_prefix="glagol", enabled=RATE_LIMITS_ON,
)
if not RATE_LIMITS_ON:
    logging.getLogger("office").critical("RATE LIMITS ARE OFF (OFFICE_RATE_LIMITS=off) - load-test mode only")


@limiter.request_filter
def skip_limits_in_tests():
    return app.testing and not app.config.get("RATE_LIMIT_IN_TESTS")


def login_identifier_key():
    """Per-account limiter key; hashed so no phone number or username is stored in Redis."""
    import hashlib
    identifier = (request.form.get("identifier") or request.form.get("username") or request.form.get("phone") or "").strip().lower()
    return "login:" + hashlib.sha256((app.secret_key + "|" + identifier).encode()).hexdigest()[:24]


@app.errorhandler(429)
def too_many_requests(error):
    message = translate("محاولات كثيرة. انتظر قليلًا ثم حاول مجددًا.")
    if request.path.endswith(".json") or request.accept_mimetypes.best == "application/json":
        return jsonify({"success": False, "message": message}), 429
    return render_template("error_page.html", title=message, code=429), 429


def csp_nonce():
    if not hasattr(g, "csp_nonce"):
        g.csp_nonce = secrets.token_urlsafe(16)
    return g.csp_nonce


app.jinja_env.globals["csp_nonce"] = csp_nonce


@app.after_request
def security_headers(response):
    headers = response.headers
    headers.setdefault("X-Content-Type-Options", "nosniff")
    headers.setdefault("X-Frame-Options", "DENY")
    headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=()")
    headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    if response.mimetype == "text/html":
        nonce = g.get("csp_nonce", "")
        headers.setdefault("Content-Security-Policy", "; ".join([
            "default-src 'self'", f"script-src 'self' 'nonce-{nonce}'" if nonce else "script-src 'self'",
            "style-src 'self' 'unsafe-inline'", "img-src 'self' data:", "font-src 'self'",
            "connect-src 'self'", "form-action 'self' https://yoomoney.ru https://*.yookassa.ru",
            "frame-ancestors 'none'", "base-uri 'self'", "object-src 'none'",
        ]))
    if app.config.get("SESSION_COOKIE_SECURE"):
        headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


TWOFACTOR = {}  # filled by twofactor.register_twofactor at the end of this module

CSRF_EXEMPT_ENDPOINTS = {"payments.webhook", "healthz", "health"}


@app.before_request
def verify_staff_session():
    """A staff session ends at once when the account is deleted, disabled or its password/role changed."""
    username = session.get("user")
    if not username or request.endpoint in ("static", "health"):
        return None
    user = User.query.filter_by(username=username).first()
    security = db.session.get(UserSecurity, user.id) if user else None
    if (user is None or (security and not security.is_active)
            or session.get("user_session_version") != (security.session_version if security else 1)
            or (TWOFACTOR["staff_mfa_required"]() and not session.get("user_mfa"))):
        session.pop("user", None)
        session.pop("user_session_version", None)
        session.pop("user_mfa", None)
        if request.method == "GET" and not request.path.endswith(".json"):
            flash("انتهت الجلسة، يرجى تسجيل الدخول مجددًا", "warning")
            return redirect(url_for("login"))
        abort(401)
    g.staff_user = user
    return None


@app.before_request
def verify_customer_session():
    """A customer session ends when two-step login is turned on/off or reset from another place."""
    customer_id = session.get("customer_id")
    if not customer_id or request.endpoint in ("static", "health", "healthz"):
        return None
    security = db.session.get(CustomerSecurity, customer_id)
    expected = security.session_version if security else 1
    if db.session.get(Customer, customer_id) is None or session.get("customer_session_version", 1) != expected:
        session.pop("customer_id", None)
        session.pop("customer_session_version", None)
        if request.method == "GET" and not request.path.endswith(".json"):
            flash("انتهت الجلسة، يرجى تسجيل الدخول مجددًا", "warning")
            return redirect(url_for("login"))
        abort(401)
    return None


@app.before_request
def enforce_csrf():
    """Every state-changing request carries the session token (form field or X-CSRF-Token header)."""
    if request.method in ("GET", "HEAD", "OPTIONS") or request.endpoint in CSRF_EXEMPT_ENDPOINTS:
        return None
    if request.blueprint == "api":   # bearer token only, cookies are never read there
        return None
    if app.testing and not app.config.get("GLOBAL_CSRF_IN_TESTS"):
        return None
    expected = session.get("order_csrf")
    supplied = request.headers.get("X-CSRF-Token") or request.form.get("order_csrf", "")
    if not expected or not secrets.compare_digest(str(expected), str(supplied)):
        abort(400)
    return None
app.secret_key = os.environ.get("OFFICE_SECRET_KEY") or secrets.token_hex(32)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "OFFICE_DATABASE_URI", "sqlite:///office_services.db"
)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("OFFICE_SECURE_COOKIES") == "1"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

# تحديث المسارات لاستخدام المسار المطلق
# Customer documents live OUTSIDE the static folder: served only through permission-checked routes.
app.config['UPLOAD_FOLDER'] = os.path.join(
    os.environ.get("OFFICE_UPLOAD_DIR", os.path.join(os.path.dirname(BASE_DIR), "private_uploads")), "transaction_files")


def upload_path(relative_path):
    """Absolute path of a stored document from its relative 'transaction_files/...' path."""
    root = os.path.dirname(app.config["UPLOAD_FOLDER"])
    full = os.path.normpath(os.path.join(root, relative_path))
    if not full.startswith(os.path.normpath(root) + os.sep):
        abort(404)
    return full
app.config['BACKUP_DIR'] = os.path.join(BASE_DIR, 'database_backups')
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif', 'pdf', 'doc', 'docx', 'txt'}

# تحسين إعدادات جلسة قاعدة البيانات
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {
    'pool_pre_ping': True,
    'pool_recycle': 300,
}

db = SQLAlchemy(app)

# Static bundles: concatenated + minified with a content hash in the name (built in the image).
from flask_assets import Bundle, Environment as AssetsEnvironment

assets = AssetsEnvironment(app)
assets.url_expire = False
app.config["ASSETS_DEBUG"] = os.environ.get("OFFICE_ASSETS_BUNDLED") != "1"
app.config["ASSETS_MANIFEST"] = "json:gen/manifest.json"
app.config["ASSETS_CACHE"] = False
app.config["ASSETS_AUTO_BUILD"] = os.environ.get("OFFICE_ASSETS_BUNDLED") != "1"
assets.register("site_css", Bundle("css/office.css", "css/polish.css", filters="cssmin", output="gen/site.%(version)s.css"))
assets.register("site_js", Bundle("js/csrf.js", "js/ui-actions.js", "js/cookie-banner.js", "js/order-options.js",
                                  "js/order-modal.js", "js/assistant.js", filters="rjsmin", output="gen/site.%(version)s.js"))

_static_hashes = {}


@app.url_defaults
def static_cache_buster(endpoint, values):
    """Append a short content hash so long-lived static caching never serves a stale file."""
    if endpoint != "static" or "filename" not in values or "v" in values:
        return
    path = os.path.join(app.static_folder, values["filename"])
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return
    cached = _static_hashes.get(path)
    if not cached or cached[0] != stamp:
        import hashlib
        with open(path, "rb") as handle:
            cached = (stamp, hashlib.sha256(handle.read()).hexdigest()[:10])
        _static_hashes[path] = cached
    values["v"] = cached[1]


# ---- observability: Prometheus metrics (internal only) + GlitchTip error tracking (no personal data)
ORDERS_CREATED = None
MFA_EVENTS = None
if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
    from prometheus_client import Counter
    from prometheus_flask_exporter.multiprocess import GunicornInternalPrometheusMetrics

    metrics = GunicornInternalPrometheusMetrics(app, path="/metrics", group_by="endpoint",
                                                excluded_paths=["/static", "/healthz"])
    ORDERS_CREATED = Counter("glagol_orders_created_total", "Customer orders created", ["channel"])
    MFA_EVENTS = Counter("glagol_mfa_events_total", "Two-step login events", ["event"])

    @app.before_request
    def metrics_are_internal():
        if request.path == "/metrics" and (request.headers.get("X-Forwarded-For") or request.headers.get("X-Real-IP")):
            abort(404)

if os.environ.get("OFFICE_SENTRY_DSN"):
    import sentry_sdk

    def scrub_event(event_data, _hint):
        request_data = event_data.get("request") or {}
        for key in ("data", "cookies", "query_string", "env"):
            request_data.pop(key, None)
        if "/reset-password/" in (request_data.get("url") or ""):   # one-time token in the path
            request_data["url"] = request_data["url"].split("/reset-password/")[0] + "/reset-password/***"
        headers = request_data.get("headers") or {}
        for key in list(headers):
            if key.lower() in ("cookie", "authorization", "x-csrf-token", "x-forwarded-for", "x-real-ip"):
                headers.pop(key)
        event_data.pop("user", None)
        return event_data

    sentry_options = {
        "dsn": os.environ["OFFICE_SENTRY_DSN"], "before_send": scrub_event, "traces_sample_rate": 0.0,
        "environment": os.environ.get("OFFICE_ENVIRONMENT", "local"), "max_request_body_size": "never",
        "include_local_variables": False, "send_default_pii": False,
    }
    # options differ between SDK versions: drop the ones this SDK rejects; the scrubber always runs
    for _attempt in range(len(sentry_options)):
        try:
            sentry_sdk.init(**sentry_options)
            break
        except TypeError as error:
            rejected = re.search(r"'(\w+)'", str(error))
            if not rejected or rejected.group(1) not in sentry_options or rejected.group(1) in ("dsn", "before_send"):
                logging.error("error tracking disabled: %s", type(error).__name__)
                break
            sentry_options.pop(rejected.group(1))
        except Exception as error:
            logging.error("error tracking disabled: %s", type(error).__name__)
            break

if os.environ.get("OFFICE_WHITENOISE") == "1":
    from whitenoise import WhiteNoise
    app.wsgi_app = WhiteNoise(app.wsgi_app, root=app.static_folder, prefix="static/", max_age=31536000)

from flask_migrate import Migrate

migrate = Migrate(app, db, directory=os.path.join(os.path.dirname(BASE_DIR), "migrations"), compare_type=True)

SYSTEM_ENDPOINTS = {"payments.webhook", "payments.payment_return"}


def db_identity():
    """Who the database should see for row-level security: staff, customer <id>, anon or system."""
    if not has_request_context():
        return "system", ""
    if g.get("db_role"):
        return g.db_role, str(g.get("db_customer") or "")
    if g.get("api_request"):
        customer = g.get("api_customer_id")
        return ("customer", str(customer)) if customer else ("anon", "")
    if request.endpoint in SYSTEM_ENDPOINTS:
        return "system", ""
    if session.get("user"):
        return "staff", ""
    customer = session.get("customer_id") or session.get("guest_customer_id")
    return ("customer", str(customer)) if customer else ("anon", "")


@event.listens_for(db.session.__class__, "after_begin")
def set_row_security_context(_session, _transaction, connection):
    if connection.dialect.name == "postgresql":
        role, customer = db_identity()
        connection.exec_driver_sql(
            "SELECT set_config('app.role', %s, true), set_config('app.customer_id', %s, true)", (role, customer))


def use_db_identity(role, customer_id=None):
    """Switch the row-security identity for the rest of this request (e.g. a guest who just got an id)."""
    g.db_role, g.db_customer = role, customer_id
    if db.engine.dialect.name == "postgresql":
        db.session.execute(db.text("SELECT set_config('app.role', :role, true), set_config('app.customer_id', :customer, true)"),
                           {"role": role, "customer": str(customer_id or "")})

# تسجيل فلتر from_json لجينجا
@app.template_filter('from_json')
def from_json_filter(data):
    return json.loads(data)

# فلتر جديد لتحويل التاريخ
@app.template_filter('to_date')
def to_date_filter(date_str):
    try:
        return datetime.strptime(date_str, '%Y-%m-%d').date()
    except:
        return None

# إعداد نظام التسجيل للأخطاء
logging.basicConfig(
    filename=os.environ.get("OFFICE_LOG_FILE", os.path.join(BASE_DIR, "office_app.log")) or None,
    level=logging.ERROR,
    format='%(asctime)s - %(levelname)s - %(message)s'
)



# نماذج قاعدة البيانات
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default='user')  # user, manager, admin

class UserSecurity(db.Model):
    """Per-account session version (bumped to log the account out everywhere) and active flag."""
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True)
    session_version = db.Column(db.Integer, nullable=False, default=1)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


def user_security(user):
    record = db.session.get(UserSecurity, user.id)
    if record is None:
        record = UserSecurity(user_id=user.id, session_version=1, is_active=True)
        db.session.add(record)
        db.session.flush()
    return record


def end_user_sessions(user):
    user_security(user).session_version += 1


class CustomerSecurity(db.Model):
    """Customer session version: bumped when two-step login is turned on/off or reset, ending other sessions."""
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), primary_key=True)
    session_version = db.Column(db.Integer, nullable=False, default=1)


class MfaCredential(db.Model):
    """Second login factor of one account (staff user XOR customer). Secrets are stored encrypted."""
    __tablename__ = "mfa_credential"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), unique=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), unique=True)
    method = db.Column(db.String(8))                    # totp | email, set when confirmed
    secret_enc = db.Column(db.Text)                     # encrypted TOTP secret (totp only)
    confirmed_at = db.Column(db.DateTime)               # NULL = not enabled yet
    pending_method = db.Column(db.String(8))            # enrolment in progress
    pending_secret_enc = db.Column(db.Text)
    pending_created_at = db.Column(db.DateTime)
    last_used_step = db.Column(db.BigInteger, nullable=False, default=0)   # replay protection
    failed_count = db.Column(db.Integer, nullable=False, default=0)
    locked_until = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (
        db.CheckConstraint("(user_id IS NULL) <> (customer_id IS NULL)", name="ck_mfa_credential_one_owner"),
        db.CheckConstraint("method IS NULL OR method IN ('totp', 'email')", name="ck_mfa_credential_method"),
        db.CheckConstraint("pending_method IS NULL OR pending_method IN ('totp', 'email')", name="ck_mfa_credential_pending"),
        db.CheckConstraint("confirmed_at IS NULL OR method IS NOT NULL", name="ck_mfa_credential_enabled_method"),
        db.CheckConstraint("method <> 'totp' OR secret_enc IS NOT NULL", name="ck_mfa_credential_totp_secret"),
        db.CheckConstraint("failed_count >= 0", name="ck_mfa_credential_failed_count"),
    )


class MfaRecoveryCode(db.Model):
    """One-time recovery code; only a hash is stored and every code works once."""
    __tablename__ = "mfa_recovery_code"
    id = db.Column(db.Integer, primary_key=True)
    credential_id = db.Column(db.Integer, db.ForeignKey("mfa_credential.id", ondelete="CASCADE"), nullable=False, index=True)
    code_hash = db.Column(db.String(64), nullable=False)
    used_at = db.Column(db.DateTime)
    __table_args__ = (db.UniqueConstraint("credential_id", "code_hash", name="uq_mfa_recovery_code"),)


class MfaEmailCode(db.Model):
    """Short-lived e-mail code for a customer (login or enrolment); stored as a keyed hash."""
    __tablename__ = "mfa_email_code"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), nullable=False)
    purpose = db.Column(db.String(8), nullable=False)   # login | enroll
    code_hash = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    attempts = db.Column(db.Integer, nullable=False, default=0)
    used_at = db.Column(db.DateTime)
    __table_args__ = (
        db.Index("ix_mfa_email_code_customer_created", "customer_id", "created_at"),
        db.CheckConstraint("purpose IN ('login', 'enroll')", name="ck_mfa_email_code_purpose"),
        db.CheckConstraint("attempts >= 0", name="ck_mfa_email_code_attempts"),
    )


class ApiToken(db.Model):
    """Mobile-app session: short access token + rotating refresh token, both stored as hashes.
    A refresh token used twice revokes its whole family (sign of theft)."""
    __tablename__ = "api_token"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), nullable=False, index=True)
    family = db.Column(db.String(32), nullable=False, index=True)
    access_hash = db.Column(db.String(64), nullable=False, unique=True)
    refresh_hash = db.Column(db.String(64), nullable=False, unique=True)
    access_expires_at = db.Column(db.DateTime, nullable=False)
    refresh_expires_at = db.Column(db.DateTime, nullable=False)
    session_version = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    rotated_at = db.Column(db.DateTime)      # refresh token already exchanged
    revoked_at = db.Column(db.DateTime)


class ApiLoginTicket(db.Model):
    """Single-use ticket between the password step and the second step in the app (consumed in the database)."""
    __tablename__ = "api_login_ticket"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), nullable=False, index=True)
    ticket_hash = db.Column(db.String(64), nullable=False, unique=True)
    password_fingerprint = db.Column(db.String(16), nullable=False)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)


class WorkerHeartbeat(db.Model):
    """Last time a background worker finished a round; watched by /healthz/worker and Prometheus."""
    __tablename__ = "worker_heartbeat"
    name = db.Column(db.String(32), primary_key=True)
    beat_at = db.Column(db.DateTime, nullable=False)


WORKER_STALE_SECONDS = 180          # three missed rounds
OUTBOX_LATE_SECONDS = 15 * 60       # a customer message waiting this long means delivery is stuck


def record_worker_heartbeat(name="notifications"):
    row = db.session.get(WorkerHeartbeat, name)
    if row is None:
        db.session.add(WorkerHeartbeat(name=name, beat_at=datetime.utcnow()))
    else:
        row.beat_at = datetime.utcnow()
    db.session.commit()
    try:  # the container healthcheck reads this file's age
        with open(os.environ.get("OFFICE_WORKER_ALIVE_FILE", "/tmp/worker-alive"), "w") as handle:  # nosec B108 - liveness marker inside the container, holds no data
            handle.write("ok")
    except OSError:
        pass


class PasswordResetToken(db.Model):
    """Single-use password reset link for a customer; only a hash of the token is stored."""
    __tablename__ = "password_reset_token"
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = db.Column(db.String(64), nullable=False, unique=True)
    password_fingerprint = db.Column(db.String(16), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    expires_at = db.Column(db.DateTime, nullable=False)
    used_at = db.Column(db.DateTime)


class SecurityEvent(db.Model):
    """Account security history (two-step login on/off, recovery code used, reset by admin)."""
    __tablename__ = "security_event"
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    account_kind = db.Column(db.String(8), nullable=False)   # staff | customer
    account_id = db.Column(db.Integer, nullable=False)
    event = db.Column(db.String(24), nullable=False)
    actor = db.Column(db.String(60), nullable=False, default="")
    __table_args__ = (db.Index("ix_security_event_account", "account_kind", "account_id", "created_at"),)


class Notification(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    is_read = db.Column(db.Boolean, default=False)
    link = db.Column(db.String(200))  # رابط مرتبط بالإشعار

    user = db.relationship('User', backref=db.backref('notifications', lazy='dynamic'))

class Customer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False, unique=True)
    email = db.Column(db.String(100))
    password = db.Column(db.String(255))
    registration_date = db.Column(db.DateTime, default=datetime.utcnow)

class ServiceRequest(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey('customer.id'), nullable=False)
    service_type = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text)
    status = db.Column(db.String(40), default='جديد')  # جديد، قيد المعالجة، مكتمل، ملغي
    request_date = db.Column(db.DateTime, default=datetime.utcnow)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'))

    customer = db.relationship('Customer', backref=db.backref('requests', lazy=True))
    transaction = db.relationship('Transaction', backref=db.backref('service_request', uselist=False))
    __table_args__ = (
        db.Index("ix_service_request_status_date", "status", "request_date"),
        db.Index("ix_service_request_request_date", "request_date"),
        db.Index("ix_service_request_customer_date", "customer_id", "request_date"),
        db.Index("ix_service_request_transaction", "transaction_id"),
    )

class RequestLanguages(db.Model):
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), primary_key=True)
    source_codes = db.Column(db.JSON, nullable=False)
    target_codes = db.Column(db.JSON, nullable=False)

    request = db.relationship(
        "ServiceRequest",
        backref=db.backref("languages", uselist=False, cascade="all, delete-orphan"),
    )


@app.template_filter("language_names")
def language_names(codes):
    return ", ".join(translate(TRANSLATION_LANGUAGES.get(code, code)) for code in codes)


class RequestWorkflow(db.Model):
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), primary_key=True)
    contact_name = db.Column(db.String(100), nullable=False)
    contact_email = db.Column(db.String(100), nullable=False)
    contact_phone = db.Column(db.String(32), nullable=False)
    delivery = db.Column(db.String(16), nullable=False)
    delivery_address = db.Column(db.String(400), nullable=False, default="")
    accepted_at = db.Column(db.DateTime)
    request = db.relationship(
        "ServiceRequest",
        backref=db.backref("workflow", uselist=False, cascade="all, delete-orphan"),
    )


class RequestDetails(db.Model):
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), primary_key=True)
    variant = db.Column(db.String(32), nullable=False, default="")
    contact_method = db.Column(db.String(16), nullable=False, default="phone")
    contact_time = db.Column(db.String(80), nullable=False, default="")
    payment_after_work = db.Column(db.Boolean, nullable=False, default=False)
    prepared_at = db.Column(db.DateTime)
    tracking_number = db.Column(db.String(80), nullable=False, default="")
    result_path = db.Column(db.String(200))
    result_name = db.Column(db.String(150))
    request = db.relationship(
        "ServiceRequest",
        backref=db.backref("details", uselist=False, cascade="all, delete-orphan"),
    )


class HomepageBanner(db.Model):
    id = db.Column(db.Integer, primary_key=True, default=1)
    enabled = db.Column(db.Boolean, nullable=False, default=True)
    image = db.Column(db.LargeBinary)


def homepage_banner_settings():
    return db.session.execute(db.select(
        HomepageBanner.enabled,
        HomepageBanner.image.is_not(None).label("has_image"),
    ).where(HomepageBanner.id == 1)).one_or_none()


def current_staff_user():
    """The logged-in staff account, loaded once per request."""
    username = session.get("user")
    if not username:
        return None
    if "staff_user" not in g or getattr(g.staff_user, "username", None) != username:
        g.staff_user = User.query.filter_by(username=username).first()
    return g.staff_user


def current_user_is_admin():
    user = current_staff_user()
    return bool(user and user.role == "admin")


class RequestLocation(db.Model):
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), primary_key=True)
    city = db.Column(db.String(32), nullable=False)
    request = db.relationship(
        "ServiceRequest",
        backref=db.backref("location", uselist=False, cascade="all, delete-orphan"),
    )


CONSENT_POLICY_VERSION = "2026-11-30"
CONTACT_SLOTS = [f"{hour:02d}:{minute:02d}" for hour in range(9, 19) for minute in (0, 30) if (hour, minute) <= (18, 30)]



class ServiceGroup(db.Model):
    """Catalogue section editable by the admin."""
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(40), nullable=False, unique=True)
    name_ar = db.Column(db.String(120), nullable=False, unique=True)
    name_ru = db.Column(db.String(120), nullable=False, default="")
    name_en = db.Column(db.String(120), nullable=False, default="")
    position = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class CatalogService(db.Model):
    """Service editable by the admin. name_ar is the stable key stored in orders."""
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(60), nullable=False, unique=True)
    group_id = db.Column(db.Integer, db.ForeignKey("service_group.id"), nullable=False, index=True)
    name_ar = db.Column(db.String(120), nullable=False, unique=True)
    name_ru = db.Column(db.String(160), nullable=False, default="")
    name_en = db.Column(db.String(160), nullable=False, default="")
    description_ar = db.Column(db.Text, nullable=False, default="")
    description_ru = db.Column(db.Text, nullable=False, default="")
    description_en = db.Column(db.Text, nullable=False, default="")
    icon = db.Column(db.String(40), nullable=False, default="file-text")
    translation = db.Column(db.Boolean, nullable=False, default=True)
    kind = db.Column(db.String(10), nullable=False, default="other")
    price = db.Column(db.Integer, nullable=False, default=0)
    unit = db.Column(db.String(10), nullable=False, default="document")
    position = db.Column(db.Integer, nullable=False, default=0)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    group = db.relationship("ServiceGroup", backref=db.backref("services", lazy=True))
    __table_args__ = (
        db.CheckConstraint("price >= 0", name="ck_catalog_service_price"),
        db.Index("ix_catalog_service_active_position", "is_active", "position"),
    )


class SiteSetting(db.Model):
    key = db.Column(db.String(40), primary_key=True)
    value = db.Column(db.Text, nullable=False, default="")


SETTING_DEFAULTS = {
    "phone": os.environ.get("OFFICE_CONTACT_PHONE", ""),
    "email": os.environ.get("OFFICE_CONTACT_EMAIL", ""),
    "hours": os.environ.get("OFFICE_HOURS", "الإثنين–الجمعة 9:00–18:00"),
    "payee": "", "inn": "", "kpp": "", "bank": "", "bic": "", "account": "", "corr_account": "",
}


def payment_qr_svg(order):
    """GOST R 56042-2014 payment QR for the outstanding amount, or None when requisites are incomplete."""
    import segno
    settings = site_settings()
    required = ("payee", "inn", "bank", "bic", "account", "corr_account")
    if not order.transaction or not all(settings.get(key) for key in required):
        return None
    amount = payment_amount(order.transaction.remaining_amount)
    if amount is None:
        return None
    def clean(value):
        return str(value).replace("|", " ").strip()
    payload = "|".join([
        "ST00012", f"Name={clean(settings['payee'])}", f"PersonalAcc={clean(settings['account'])}",
        f"BankName={clean(settings['bank'])}", f"BIC={clean(settings['bic'])}",
        f"CorrespAcc={clean(settings['corr_account'])}", f"PayeeINN={clean(settings['inn'])}",
        f"KPP={clean(settings['kpp'])}", f"Sum={int(round(float(amount) * 100))}",
        f"Purpose=Оплата заявки № {order.id}",
    ])
    buffer = io.BytesIO()
    segno.make(payload, error="m", encoding="utf-8").save(
        buffer, kind="svg", scale=4, border=2, dark="#0f2a30", xmldecl=False, svgns=True, nl=False)
    return buffer.getvalue().decode("utf-8")


app.jinja_env.globals["payment_qr_svg"] = payment_qr_svg
app.jinja_env.globals["site_settings"] = lambda: site_settings()


def site_settings():
    cached = getattr(g, "site_settings", None)
    if cached is None:
        stored = {row.key: row.value for row in SiteSetting.query.all()}
        cached = {key: stored.get(key, default) for key, default in SETTING_DEFAULTS.items()}
        cached["catalog_version"] = stored.get("catalog_version", "0")
        g.site_settings = cached
    return cached


_redis_state = {"client": None, "down_until": 0.0}


def redis_client():
    """Shared Redis client with a 30-second circuit breaker; None when Redis is not configured or down."""
    url = os.environ.get("OFFICE_REDIS_URL")
    if not url or time.time() < _redis_state["down_until"]:
        return None
    if _redis_state["client"] is None:
        import redis
        _redis_state["client"] = redis.Redis.from_url(url, socket_connect_timeout=0.3, socket_timeout=0.3)
    return _redis_state["client"]


def redis_failed():
    _redis_state["down_until"] = time.time() + 30


def _fragment_signature(html_bytes):
    import hashlib
    import hmac
    return hmac.new(app.secret_key.encode(), html_bytes, hashlib.sha256).hexdigest().encode()


def cache_block(name, ttl=900, caller=None):
    """Cache a rendered page fragment that holds no personal data (keyed by language + catalogue version).

    Entries are HMAC-signed with the app secret: a value planted in Redis by someone else is ignored,
    so only HTML this app rendered (auto-escaped by Jinja) is ever marked safe.
    """
    from markupsafe import Markup
    client = redis_client()
    key = f"glagol:frag:{name}:{locale()}:{site_settings()['catalog_version']}"
    if client is not None:
        try:
            hit = client.get(key)
            if hit is not None:
                signature, _, body = hit.partition(b"\n")
                if signature and _fragment_signature(body) == signature:
                    return Markup(body.decode("utf-8"))  # nosec B704 - signed output of our own template
        except Exception:
            redis_failed()
            client = None
    html = caller()
    if client is not None:
        try:
            body = html.encode("utf-8")
            client.setex(key, ttl, _fragment_signature(body) + b"\n" + body)
        except Exception:
            redis_failed()
    return Markup(html)  # nosec B704 - caller() is Jinja output, already auto-escaped


app.jinja_env.globals["cache_block"] = cache_block


def bump_catalog_version():
    row = db.session.get(SiteSetting, "catalog_version")
    if row is None:
        db.session.add(SiteSetting(key="catalog_version", value="1"))
    else:
        row.value = str(int(row.value or 0) + 1)


def seed_catalog():
    """Copy the built-in catalogue into the database once (idempotent)."""
    if ServiceGroup.query.first() is not None:
        return
    def tr(language, text):
        return TRANSLATIONS.get(language, {}).get(text, text)
    group_of = {}
    for position, (key, (label, slugs)) in enumerate(SEED_GROUPS.items()):
        group = ServiceGroup(key=key, name_ar=label, name_ru=tr("ru", label), name_en=tr("en", label), position=position)
        db.session.add(group)
        for slug in slugs:
            group_of[slug] = group
    for position, (slug, service) in enumerate(SEED_SERVICES.items()):
        price, unit = SEED_PRICES.get(slug, (0, "document"))
        db.session.add(CatalogService(
            slug=slug, group=group_of[slug], name_ar=service.name,
            name_ru=tr("ru", service.name), name_en=tr("en", service.name),
            description_ar=service.description, description_ru=tr("ru", service.description),
            description_en=tr("en", service.description), icon=service.icon, translation=service.translation,
            kind=SEED_KIND.get(service.name, "other"), price=price, unit=unit, position=position,
        ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


_catalog_cache = {"key": None, "data": None}


def load_catalog():
    cached = getattr(g, "catalog", None) if has_app_context() else None
    if cached is not None:
        return cached
    if ServiceGroup.query.first() is None:
        seed_catalog()
    version = site_settings()["catalog_version"]
    cache_key = (db.engine.url.render_as_string(), version)
    if _catalog_cache["key"] != cache_key:
        groups = ServiceGroup.query.order_by(ServiceGroup.position, ServiceGroup.id).all()
        services = CatalogService.query.order_by(CatalogService.position, CatalogService.id).all()
        active_groups = {group.id for group in groups if group.is_active}
        data = {"services": {}, "all_by_name": {}, "by_name": {}, "groups": {}, "prices": {}, "kinds": {}}
        overlay = {"ru": {}, "en": {}, "ar": {}}
        for group in groups:
            overlay["ru"][group.name_ar] = group.name_ru or group.name_ar
            overlay["en"][group.name_ar] = group.name_en or group.name_ar
        slugs_by_group = {group.id: [] for group in groups}
        for service in services:
            group_key = next((group.key for group in groups if group.id == service.group_id), "")
            view = catalog.ServiceView(
                slug=service.slug, name=service.name_ar, description=service.description_ar, icon=service.icon,
                translation=service.translation, kind=service.kind, price=service.price, unit=service.unit,
                group=group_key,
            )
            data["all_by_name"][view.name] = view
            data["kinds"][view.name] = view.kind
            for language in ("ru", "en"):
                overlay[language][service.name_ar] = getattr(service, f"name_{language}") or service.name_ar
                if service.description_ar:
                    overlay[language][service.description_ar] = (
                        getattr(service, f"description_{language}") or service.description_ar)
            if service.is_active and service.group_id in active_groups:
                data["services"][service.slug] = view
                data["by_name"][view.name] = view
                data["prices"][service.slug] = (service.price, service.unit)
                slugs_by_group[service.group_id].append(service.slug)
        for group in groups:
            if group.is_active and slugs_by_group[group.id]:
                data["groups"][group.key] = (group.name_ar, tuple(slugs_by_group[group.id]))
        _catalog_cache.update(key=cache_key, data=data, overlay=overlay)
    for language, values in _catalog_cache["overlay"].items():
        OVERLAY[language] = values
    if has_app_context():
        g.catalog = _catalog_cache["data"]
    return _catalog_cache["data"]


catalog.configure(load_catalog)



class OrderEvent(db.Model):
    """Append-only trace of an order: every status change, who did it and when."""
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    actor_type = db.Column(db.String(10), nullable=False)
    actor = db.Column(db.String(60), nullable=False, default="")
    from_status = db.Column(db.String(40), nullable=False, default="")
    to_status = db.Column(db.String(40), nullable=False, default="")
    note = db.Column(db.String(120), nullable=False, default="")
    request = db.relationship("ServiceRequest", backref=db.backref(
        "events", lazy=True, order_by="OrderEvent.created_at", cascade="all, delete-orphan"))
    __table_args__ = (db.Index("ix_order_event_request_time", "request_id", "created_at"),)


class RequestAssignment(db.Model):
    """Which staff member (translator) works on an order, and by when."""
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id", ondelete="CASCADE"), primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), index=True)
    due_on = db.Column(db.Date, index=True)
    assigned_by = db.Column(db.String(50), nullable=False, default="")
    assigned_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    request = db.relationship("ServiceRequest", backref=db.backref("assignment", uselist=False, cascade="all, delete-orphan"))
    user = db.relationship("User")


class Company(db.Model):
    """B2B client: contract without prepayment, monthly consolidated invoice."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    inn = db.Column(db.String(12), nullable=False, unique=True)
    kpp = db.Column(db.String(9), nullable=False, default="")
    address = db.Column(db.String(300), nullable=False, default="")
    contract_number = db.Column(db.String(40), nullable=False, default="")
    contract_date = db.Column(db.Date)
    is_active = db.Column(db.Boolean, nullable=False, default=True)


class CompanyMember(db.Model):
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id", ondelete="CASCADE"), nullable=False, index=True)
    customer = db.relationship("Customer", backref=db.backref("company_link", uselist=False, cascade="all, delete-orphan"))
    company = db.relationship("Company", backref=db.backref("members", lazy=True, cascade="all, delete-orphan"))


class Lead(db.Model):
    """Someone who asked about a service but has not ordered yet."""
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), nullable=False, index=True)
    email = db.Column(db.String(100), nullable=False, default="")
    service = db.Column(db.String(120), nullable=False, default="")
    source = db.Column(db.String(12), nullable=False)
    status = db.Column(db.String(12), nullable=False, default="new", index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="SET NULL"), index=True)
    consent_version = db.Column(db.String(20), nullable=False)
    created_by = db.Column(db.String(50), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


class CustomerNote(db.Model):
    """Internal staff record (note, call, meeting, message) about a customer or a lead; never shown to them."""
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), index=True)
    lead_id = db.Column(db.Integer, db.ForeignKey("lead.id", ondelete="CASCADE"), index=True)
    kind = db.Column(db.String(10), nullable=False, default="note")
    author = db.Column(db.String(50), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    __table_args__ = (db.CheckConstraint("(customer_id IS NULL) <> (lead_id IS NULL)", name="ck_customer_note_target"),)


class FollowUp(db.Model):
    """Reminder to contact a customer or a lead again."""
    id = db.Column(db.Integer, primary_key=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), index=True)
    lead_id = db.Column(db.Integer, db.ForeignKey("lead.id", ondelete="CASCADE"), index=True)
    title = db.Column(db.String(200), nullable=False)
    due_on = db.Column(db.Date, nullable=False)
    assignee_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="SET NULL"), index=True)
    created_by = db.Column(db.String(50), nullable=False)
    done_at = db.Column(db.DateTime)
    done_by = db.Column(db.String(50), nullable=False, default="")
    customer = db.relationship("Customer")
    lead = db.relationship("Lead")
    assignee = db.relationship("User")
    __table_args__ = (
        db.CheckConstraint("(customer_id IS NULL) <> (lead_id IS NULL)", name="ck_follow_up_target"),
        db.Index("ix_follow_up_open", "done_at", "due_on"),
    )


class CustomerTag(db.Model):
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id", ondelete="CASCADE"), primary_key=True)
    name = db.Column(db.String(30), primary_key=True, index=True)


class Invoice(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    number = db.Column(db.String(30), nullable=False, unique=True)
    company_id = db.Column(db.Integer, db.ForeignKey("company.id"), nullable=False, index=True)
    period_start = db.Column(db.Date, nullable=False)
    period_end = db.Column(db.Date, nullable=False)
    total = db.Column(db.Numeric(12, 2), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    created_by = db.Column(db.String(50), nullable=False)
    is_paid = db.Column(db.Boolean, nullable=False, default=False)
    company = db.relationship("Company", backref=db.backref("invoices", lazy=True, order_by="Invoice.id.desc()"))
    __table_args__ = (db.CheckConstraint("total >= 0", name="ck_invoice_total"),)


class InvoiceLine(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoice.id", ondelete="CASCADE"), nullable=False, index=True)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), nullable=False, unique=True)
    amount = db.Column(db.Numeric(12, 2), nullable=False)
    invoice = db.relationship("Invoice", backref=db.backref("lines", lazy=True, cascade="all, delete-orphan"))
    request = db.relationship("ServiceRequest")


class QuoteVersion(db.Model):
    """Every quote sent to the customer; the accepted one is flagged."""
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id", ondelete="CASCADE"), nullable=False, index=True)
    total = db.Column(db.Numeric(12, 2), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    created_by = db.Column(db.String(50), nullable=False, default="")
    accepted = db.Column(db.Boolean, nullable=False, default=False)
    request = db.relationship("ServiceRequest", backref=db.backref(
        "quote_versions", lazy=True, order_by="QuoteVersion.id", cascade="all, delete-orphan"))
    __table_args__ = (db.CheckConstraint("total > 0", name="ck_quote_version_total"),)


class CustomerMessage(db.Model):
    """Outbox of customer notifications (email/SMS), written in the same transaction as the status change."""
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id", ondelete="CASCADE"), nullable=False, index=True)
    channel = db.Column(db.String(8), nullable=False)
    address = db.Column(db.String(120), nullable=False)
    kind = db.Column(db.String(16), nullable=False)
    status = db.Column(db.String(10), nullable=False, default="pending")
    attempts = db.Column(db.Integer, nullable=False, default=0)
    next_attempt_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    sent_at = db.Column(db.DateTime)
    error = db.Column(db.String(60), nullable=False, default="")
    body = db.Column(db.Text, nullable=False, default="")
    request = db.relationship("ServiceRequest")
    __table_args__ = (
        db.Index("ix_customer_message_queue", "status", "next_attempt_at"),
        db.UniqueConstraint("request_id", "channel", "kind", name="uq_customer_message_once"),
    )


CUSTOMER_NOTICES = {QUOTE: "quote", PAYMENT: "payment", READY: "ready", SHIPPED: "shipped", COMPLETE: "complete"}


def enqueue_customer_notices(flush_session, order):
    kind = CUSTOMER_NOTICES.get(order.status)
    if kind is None:
        return
    workflow = order.workflow
    email = (workflow.contact_email if workflow else "") or (order.customer.email if order.customer else "")
    phone = normalize_ru_phone((workflow.contact_phone if workflow else "") or (order.customer.phone if order.customer else ""))
    existing = {(m.channel, m.kind) for m in flush_session.query(CustomerMessage).filter_by(request_id=order.id)} if order.id else set()
    for channel, address in (("email", email), ("sms", phone)):
        if address and "@" in address if channel == "email" else address:
            if (channel, kind) not in existing:
                flush_session.add(CustomerMessage(request=order, channel=channel, address=address, kind=kind))


WORK_STAGES = {
    "translation": "الترجمة",
    "proofreading": "المراجعة والتحرير",
    "layout": "التنسيق عند الحاجة",
    "certification": "التصديق",
}


class RequestWorkStage(db.Model):
    """Visible sub-stage while the order is in production."""
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id", ondelete="CASCADE"), primary_key=True)
    stage = db.Column(db.String(16), nullable=False)
    updated_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
    request = db.relationship("ServiceRequest", backref=db.backref("work_stage", uselist=False, cascade="all, delete-orphan"))


class StaffAlert(db.Model):
    """In-app alert for a staff member about an order event (new order, accepted quote, payment)."""
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id", ondelete="CASCADE"), nullable=False)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id", ondelete="CASCADE"), nullable=False)
    kind = db.Column(db.String(16), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    is_read = db.Column(db.Boolean, nullable=False, default=False)
    request = db.relationship("ServiceRequest")
    __table_args__ = (db.Index("ix_staff_alert_user_unread", "user_id", "is_read", "id"),)

    @property
    def label(self):
        return STAFF_ALERTS.get(self.kind, self.kind)


class AuditLog(db.Model):
    """Who changed which site content, with before/after values."""
    id = db.Column(db.Integer, primary_key=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow, index=True)
    actor = db.Column(db.String(60), nullable=False)
    action = db.Column(db.String(12), nullable=False)
    entity = db.Column(db.String(40), nullable=False)
    entity_id = db.Column(db.String(60), nullable=False)
    changes = db.Column(db.JSON, nullable=False, default=dict)
    reverted = db.Column(db.Boolean, nullable=False, default=False)


def current_actor():
    if has_request_context():
        if session.get("user"):
            return "staff", session["user"]
        if session.get("customer_id") or session.get("guest_customer_id"):
            return "customer", str(session.get("customer_id") or session.get("guest_customer_id"))
    return "system", ""


STAFF_ALERTS = {
    "new": "طلب جديد",
    PRODUCTION: "وافق العميل على العرض",
    PAYMENT: "وافق العميل على العرض",
    "paid": "تم استلام الدفع",
    "change": "طلب العميل تعديل العرض",
    "rejected": "رفض العميل العرض",
    "refund": "تم استرداد مبلغ للعميل",
}


@event.listens_for(ServiceRequest.status, "set", active_history=True)
def remember_previous_status(target, value, oldvalue, initiator):
    if "_trace_from" not in target.__dict__ and isinstance(oldvalue, str):
        target.__dict__["_trace_from"] = oldvalue


@event.listens_for(db.session.__class__, "before_flush")
def trace_order_changes(flush_session, flush_context, instances):
    actor_type, actor = current_actor()
    alerts = []
    for obj in list(flush_session.new) + list(flush_session.dirty):
        if isinstance(obj, ServiceRequest):
            history = inspect(obj).attrs.status.history
            if obj in flush_session.new:
                obj.__dict__.pop("_trace_from", None)
                flush_session.add(OrderEvent(request=obj, actor_type=actor_type, actor=actor, to_status=obj.status or ""))
                alerts.append(("new", obj))
            elif history.has_changes():
                before = obj.__dict__.pop("_trace_from", None) or (history.deleted[0] if history.deleted else "")
                if before == obj.status:
                    continue
                flush_session.add(OrderEvent(
                    request=obj, actor_type=actor_type, actor=actor, from_status=before or "", to_status=obj.status or "",
                    note=obj.__dict__.pop("_trace_note", "")[:120]))
                enqueue_customer_notices(flush_session, obj)
                if before == QUOTE and obj.status in (PRODUCTION, PAYMENT):
                    alerts.append((obj.status, obj))
                elif before == PAYMENT and obj.status in (PRODUCTION, READY):
                    alerts.append(("paid", obj))
                elif before == QUOTE and obj.status == CHANGE_REQUESTED:
                    alerts.append(("change", obj))
                elif before == QUOTE and obj.status == CANCELLED:
                    alerts.append(("rejected", obj))
        elif isinstance(obj, RequestDetails) and obj not in flush_session.new:
            tracking = inspect(obj).attrs.tracking_number.history
            if tracking.has_changes() and obj.tracking_number:
                flush_session.add(OrderEvent(request_id=obj.request_id, actor_type=actor_type, actor=actor,
                                             note="tracking"))
    if alerts:
        staff = flush_session.query(User.id).all()
        for kind, order in alerts:
            for (user_id,) in staff:
                flush_session.add(StaffAlert(user_id=user_id, request=order, kind=kind))




class OfficeLocation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    city = db.Column(db.String(32), nullable=False, unique=True)
    address_ru = db.Column(db.String(200), nullable=False, default="")
    address_en = db.Column(db.String(200), nullable=False, default="")
    address_ar = db.Column(db.String(200), nullable=False, default="")
    directions_ru = db.Column(db.String(200), nullable=False, default="")
    directions_en = db.Column(db.String(200), nullable=False, default="")
    directions_ar = db.Column(db.String(200), nullable=False, default="")
    is_main = db.Column(db.Boolean, nullable=False, default=False)
    position = db.Column(db.Integer, nullable=False, default=0)


class Article(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(80), nullable=False, unique=True)
    published_on = db.Column(db.Date, nullable=False, index=True)
    title_ru = db.Column(db.String(200), nullable=False, default="")
    title_en = db.Column(db.String(200), nullable=False, default="")
    title_ar = db.Column(db.String(200), nullable=False, default="")
    body_ru = db.Column(db.Text, nullable=False, default="")
    body_en = db.Column(db.Text, nullable=False, default="")
    body_ar = db.Column(db.Text, nullable=False, default="")
    is_published = db.Column(db.Boolean, nullable=False, default=True)


class FaqItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    question_ru = db.Column(db.String(200), nullable=False, default="")
    question_en = db.Column(db.String(200), nullable=False, default="")
    question_ar = db.Column(db.String(200), nullable=False, default="")
    answer_ru = db.Column(db.Text, nullable=False, default="")
    answer_en = db.Column(db.Text, nullable=False, default="")
    answer_ar = db.Column(db.Text, nullable=False, default="")
    position = db.Column(db.Integer, nullable=False, default=0)
    is_published = db.Column(db.Boolean, nullable=False, default=True)


def localized_field(obj, field):
    """Value of field_<locale> with Russian as fallback."""
    return getattr(obj, f"{field}_{locale()}", "") or getattr(obj, f"{field}_ru", "")


app.jinja_env.globals["lf"] = localized_field


def seed_content():
    if OfficeLocation.query.first() is None:
        for position, (city, office) in enumerate(content.OFFICES.items()):
            db.session.add(OfficeLocation(
                city=city, position=position, is_main=office.get("main", False),
                **{f"address_{lang}": office["address"][lang] for lang in ("ru", "en", "ar")},
                **{f"directions_{lang}": office["metro"][lang] for lang in ("ru", "en", "ar")},
            ))
    if Article.query.first() is None:
        for item in content.ARTICLES:
            db.session.add(Article(
                slug=item["slug"], published_on=datetime.strptime(item["date"], "%Y-%m-%d").date(),
                **{f"title_{lang}": item["title"][lang] for lang in ("ru", "en", "ar")},
                **{f"body_{lang}": "\n\n".join(item["body"][lang]) for lang in ("ru", "en", "ar")},
            ))
    if FaqItem.query.first() is None:
        for position, (question, answer) in enumerate(content.FAQ):
            db.session.add(FaqItem(
                position=position,
                **{f"question_{lang}": question[lang] for lang in ("ru", "en", "ar")},
                **{f"answer_{lang}": answer[lang] for lang in ("ru", "en", "ar")},
            ))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()


def offices_by_city():
    if OfficeLocation.query.first() is None:
        seed_content()
    return {office.city: office for office in OfficeLocation.query.order_by(OfficeLocation.position).all()}

PAYMENT_PREFERENCES = {
    "online": "بطاقة أو نظام الدفع السريع عبر الإنترنت",
    "bank": "تحويل بنكي بالفاتورة أو رمز QR",
    "office": "نقدًا أو بالبطاقة في المكتب",
    "company": "فاتورة للشركات بعد التنفيذ",
}


class RequestPayment(db.Model):
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), primary_key=True)
    preference = db.Column(db.String(16), nullable=False)
    request = db.relationship(
        "ServiceRequest",
        backref=db.backref("payment_preference", uselist=False, cascade="all, delete-orphan"),
    )


class RequestOptions(db.Model):
    """Order details that shape the quote: certification target, term, destination, volume."""
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), primary_key=True)
    attach_to = db.Column(db.String(16), nullable=False, default="")
    readiness = db.Column(db.String(16), nullable=False, default="")
    destination_country = db.Column(db.String(80), nullable=False, default="")
    recertify_of = db.Column(db.Integer)
    document_count = db.Column(db.Integer, nullable=False, default=1)
    trial_requested = db.Column(db.Boolean, nullable=False, default=False)
    files_link = db.Column(db.String(400), nullable=False, default="")
    __table_args__ = (
        db.CheckConstraint("document_count BETWEEN 1 AND 500", name="ck_request_options_count"),
    )
    request = db.relationship(
        "ServiceRequest",
        backref=db.backref("options", uselist=False, cascade="all, delete-orphan"),
    )


def read_request_options(service_kind):
    """Validate the optional order fields; returns (options, error message or None)."""
    form = request.form
    attach_to = form.get("attach_to", "")
    readiness = form.get("readiness", "")
    country = form.get("destination_country", "").strip()
    files_link = form.get("files_link", "").strip()
    try:
        count = int(form.get("document_count") or 1)
        recertify_of = int(form["recertify_of"]) if form.get("recertify_of", "").strip() else None
    except ValueError:
        return None, "أدخل أرقامًا صحيحة"
    if attach_to and attach_to not in ATTACH_TO or readiness and readiness not in READINESS_TERMS:
        abort(400)
    if not 1 <= count <= 500 or (recertify_of is not None and not 1 <= recertify_of <= 10**9):
        return None, "أدخل أرقامًا صحيحة"
    if len(country) > 80:
        abort(400)
    if service_kind == "legal" and not country:
        return None, "حدّد البلد الذي ستُقدَّم فيه الوثيقة"
    if files_link and (len(files_link) > 400 or not files_link.lower().startswith(("https://", "http://"))):
        return None, "أدخل رابطًا يبدأ بـ https://"
    return RequestOptions(
        attach_to=attach_to if service_kind == "notary" else "",
        readiness=readiness if service_kind == "notary" else "",
        destination_country=country if service_kind == "legal" else "",
        recertify_of=recertify_of if service_kind == "notary" else None,
        document_count=count,
        trial_requested=service_kind == "written" and form.get("trial") == "on",
        files_link=files_link,
    ), None


class OrderSubmission(db.Model):
    """Idempotency key of an order form: a repeated submission returns the first order."""
    key = db.Column(db.String(32), primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id", ondelete="CASCADE"), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


SUBMISSION_KEY_RE = re.compile(r"^[0-9a-f]{32}$")
app.jinja_env.globals["submission_key"] = lambda: (
    request.form.get("submission_key") if SUBMISSION_KEY_RE.match(request.form.get("submission_key", "")) else secrets.token_hex(16))


class ConsentRecord(db.Model):
    """Proof of consent to personal-data processing (152-FZ), one row per accepted form."""
    id = db.Column(db.Integer, primary_key=True)
    form = db.Column(db.String(32), nullable=False)
    request_id = db.Column(db.Integer, db.ForeignKey("service_request.id"), index=True)
    customer_id = db.Column(db.Integer, db.ForeignKey("customer.id"), index=True)
    policy_version = db.Column(db.String(20), nullable=False)
    accepted_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)


def normalize_ru_phone(value):
    """Russian mobile/landline in E.164 (+7XXXXXXXXXX) or None when it is not a Russian number."""
    digits = re.sub(r"\D", "", value or "")
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    else:
        return None
    return "+" + digits


def format_ru_phone(value):
    normalized = normalize_ru_phone(value)
    if normalized is None:
        return None
    d = normalized[2:]
    return f"+7 ({d[:3]}) {d[3:6]}-{d[6:8]}-{d[8:]}"


app.jinja_env.filters["ru_phone"] = lambda value: format_ru_phone(value) or value


def canonical_phone(value):
    """One stored form for every phone: Russian numbers as +7 (XXX) XXX-XX-XX, others with collapsed spaces."""
    value = (value or "").strip()
    return format_ru_phone(value) or re.sub(r"\s+", " ", value)


REGISTRATION_DONE_MESSAGE = "اكتمل التسجيل. سجّل الدخول برقم هاتفك وكلمة المرور؛ إذا كان الرقم مسجلًا من قبل فاستخدم كلمة المرور السابقة"


def consent_given():
    return request.form.get("consent") == "on"


def active_city():
    city = session.get("order_city")
    return city if city in CITIES else DEFAULT_CITY


@app.context_processor
def order_template_context():
    return {
        "can_manage_banner": current_user_is_admin(),
        "is_admin": current_user_is_admin(),
        "active_customer_id": active_customer_id(),
        "cities": CITIES,
        "active_city": active_city(),
        "footer_services": {
            slug: PUBLIC_SERVICES[slug].name
            for slug in ("notarised-translation", "written-translation", "oral-interpreting", "apostille")
            if slug in PUBLIC_SERVICES
        },
        "office_contact_email": site_settings()["email"],
        "office_contact_phone": site_settings()["phone"],
        "delivery_options": DELIVERY_OPTIONS,
        "order_csrf_token": order_csrf_token,
        "stage_review": REVIEW,
        "work_stages": WORK_STAGES,
        "stage_change": CHANGE_REQUESTED,
        "stage_cancelled": CANCELLED,
        "stage_quote": QUOTE,
        "stage_payment": PAYMENT,
        "stage_production": PRODUCTION,
        "stage_ready": READY,
        "stage_shipped": SHIPPED,
        "stage_complete": COMPLETE,
        "contact_methods": CONTACT_METHODS,
        "service_variants": SERVICE_VARIANTS,
        "service_groups": SERVICE_GROUPS,
        "public_services": PUBLIC_SERVICES,
        "service_prices": SERVICE_PRICES,
        "price_units": PRICE_UNITS,
        "contact_slots": CONTACT_SLOTS,
        "office_hours": site_settings()["hours"],
        "payment_preferences": PAYMENT_PREFERENCES,
        "translation_languages": TRANSLATION_LANGUAGES,
        "language_tiers": LANGUAGE_TIERS,
        "service_kind": SERVICE_KIND,
        "attach_to_options": ATTACH_TO,
        "readiness_terms": READINESS_TERMS,
    }


class RequestFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    request_id = db.Column(db.Integer, db.ForeignKey('service_request.id'), index=True)
    file_path = db.Column(db.String(200))
    file_type = db.Column(db.String(20))

    request = db.relationship('ServiceRequest', backref=db.backref('files', lazy=True))

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.String(20), nullable=False, index=True)  # تاريخ المعاملة (YYYY-MM-DD) مع فهرس
    time = db.Column(db.String(10), nullable=False)  # وقت المعاملة (HH:MM)
    user = db.Column(db.String(50), nullable=False, index=True)
    client_name = db.Column(db.String(100), nullable=False, index=True)  # مع فهرس
    phone = db.Column(db.String(20), index=True)  # مع فهرس
    office_location = db.Column(db.String(50))
    services = db.Column(db.Text, nullable=False)  # تخزين كـ JSON مع حالة كل خدمة
    quantity = db.Column(db.Integer)
    total = db.Column(db.Numeric(12, 2, asdecimal=False))
    payment_status = db.Column(db.String(20), index=True)  # مع فهرس
    payment_method = db.Column(db.String(20), index=True)
    receiver_number = db.Column(db.String(20))
    paid_amount = db.Column(db.Numeric(12, 2, asdecimal=False), default=0.0)
    remaining_amount = db.Column(db.Numeric(12, 2, asdecimal=False), default=0.0)
    paid_by = db.Column(db.String(50))
    receive_date = db.Column(db.String(20), index=True)
    delivery_date = db.Column(db.String(20), index=True)
    notes = db.Column(db.Text)
    source_language = db.Column(db.String(50), index=True)  # اللغة المصدر مع فهرس
    target_language = db.Column(db.String(50), index=True)  # اللغة الهدف مع فهرس
    status = db.Column(db.String(20), default='قيد التنفيذ', index=True)  # حالة المعاملة العامة مع فهرس
    paid_date = db.Column(db.String(20), index=True)  # تاريخ الدفع الفعلي (الجديد)
    is_pending = db.Column(db.Boolean, default=True, index=True)  # حالة الدفع مع فهرس
    is_edit = db.Column(db.Boolean, default=False)  # True إذا كانت معاملة معدلة

    # فهارس مركبة لأداء أفضل
    __table_args__ = (
        Index('idx_date_client', 'date', 'client_name'),
        Index('idx_date_payment', 'date', 'payment_status'),
        Index('idx_date_status', 'date', 'status'),
        Index('idx_payment_status_method', 'payment_status', 'payment_method'),
        Index('idx_client_phone', 'client_name', 'phone'),
        db.CheckConstraint('total >= 0', name='ck_transaction_total'),
        db.CheckConstraint('paid_amount >= 0', name='ck_transaction_paid'),
        db.CheckConstraint('remaining_amount >= 0', name='ck_transaction_remaining'),
    )

class OnlineCheckout(db.Model):
    transaction_id = db.Column(db.Integer, db.ForeignKey("transaction.id"), primary_key=True)
    key = db.Column(db.String(64), default=checkout_key, nullable=False, unique=True)
    amount = db.Column(db.String(32), nullable=False)
    provider_id = db.Column(db.String(64), unique=True)
    state = db.Column(db.String(20), default="pending", nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


app.config["PAYMENT_GATEWAY"] = YooKassa(
    os.environ.get("YOOKASSA_SHOP_ID", ""),
    os.environ.get("YOOKASSA_SECRET_KEY", ""),
    os.environ.get("OFFICE_PUBLIC_URL", ""),
)
register_payments(app, db, ServiceRequest, Transaction, OnlineCheckout)


def checkout_blocks_changes(transaction_id):
    checkout = db.session.get(OnlineCheckout, transaction_id)
    return checkout is not None


class TransactionFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(db.Integer, db.ForeignKey('transaction.id'), index=True)
    file_path = db.Column(db.String(200))
    file_type = db.Column(db.String(20))  # image, pdf, word

class Expense(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date = db.Column(db.String(20), nullable=False, index=True)  # تاريخ الدفع
    amount = db.Column(db.Numeric(12, 2, asdecimal=False), nullable=False)     # المبلغ
    description = db.Column(db.String(200))          # وصف المصروف (مكتب، نيوتاريوس)
    paid_by = db.Column(db.String(50))               # اسم المستخدم الذي أضاف المصروف


UPLOAD_KINDS = {
    "pdf": ("pdf", {"application/pdf"}), "jpg": ("image", {"image/jpeg"}), "jpeg": ("image", {"image/jpeg"}),
    "png": ("image", {"image/png"}), "gif": ("image", {"image/gif"}),
    "docx": ("word", {"application/zip", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}),
    "doc": ("word", {"application/x-ole-storage", "application/msword", "application/CDFV2"}),
    "txt": ("text", None),
}
MAX_FILES_PER_REQUEST = 10
MAX_FILE_BYTES = 10 * 1024 * 1024
app.config["MAX_CONTENT_LENGTH"] = 26 * 1024 * 1024


class UploadRejected(ValueError):
    pass


def store_upload(file, *folder):
    """Validate an upload by its real content, save it under a random name; returns (relative path, kind, original)."""
    import filetype
    original = Path(file.filename or "").name
    extension = original.rsplit(".", 1)[-1].lower() if "." in original else ""
    if extension not in UPLOAD_KINDS:
        raise UploadRejected("type")
    head = file.stream.read(8192)
    file.stream.seek(0, os.SEEK_END)
    size = file.stream.tell()
    file.stream.seek(0)
    if size == 0 or size > MAX_FILE_BYTES:
        raise UploadRejected("size")
    kind, mimes = UPLOAD_KINDS[extension]
    if mimes is None:
        if b"\x00" in head:
            raise UploadRejected("content")
    else:
        guess = filetype.guess(head)
        detected = guess.mime if guess else ("application/x-ole-storage" if head.startswith(b"\xd0\xcf\x11\xe0") else None)
        if detected not in mimes:
            raise UploadRejected("content")
    name = f"{secrets.token_hex(16)}.{extension}"
    target = Path(app.config["UPLOAD_FOLDER"], *folder)
    target.mkdir(parents=True, exist_ok=True)
    file.save(target / name)
    g.setdefault("pending_uploads", []).append(str(target / name))
    display = "".join(c for c in original if c.isprintable())[:150] or name
    return "/".join(("transaction_files", *folder, name)), kind, display


def uploads_from_request(field):
    files = [f for f in request.files.getlist(field) if f and f.filename]
    if len(files) > MAX_FILES_PER_REQUEST:
        raise UploadRejected("count")
    return files


def delete_after_commit(path):
    """Remove a file from disk only once the database change that drops it is committed."""
    if has_app_context():
        g.setdefault("delete_on_commit", []).append(path)


@event.listens_for(db.session.__class__, "after_commit")
def files_after_commit(committed_session):
    if not has_app_context():
        return
    g.pop("pending_uploads", None)
    for path in g.pop("delete_on_commit", []):
        try:
            if os.path.isdir(path):
                shutil.rmtree(path)
            elif os.path.exists(path):
                os.remove(path)
        except OSError:
            logging.error("file cleanup failed")


@event.listens_for(db.session.__class__, "after_soft_rollback")
def files_after_rollback(rolled_session, previous_transaction):
    if not has_app_context() or not previous_transaction.parent is None:
        return
    g.pop("delete_on_commit", None)
    for path in g.pop("pending_uploads", []):
        try:
            os.remove(path)
        except OSError:
            pass


@app.errorhandler(413)
def upload_too_large(error):
    return render_template("error_page.html", title=translate("حجم الملفات أكبر من المسموح"), code=413), 413

# وظائف مساعدة
def allowed_file(filename):
    return '.' in filename and \
           filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

def money_input(text):
    """Amount typed in a form; float() alone would also accept «nan» and «inf»."""
    amount = float(text or 0)
    if not math.isfinite(amount):
        raise ValueError("not a number")
    return amount


def create_notification(username, message, link=None):
    """إنشاء إشعار جديد للمستخدم"""
    user = User.query.filter_by(username=username).first()
    if user:
        notification = Notification(
            user_id=user.id,
            message=message,
            link=link
        )
        db.session.add(notification)
        try:
            db.session.commit()
        except Exception as e:
            db.session.rollback()
            logging.error("خطأ في إنشاء إشعار: %s", type(e).__name__)

def auto_backup():
    """تنفيذ نسخ احتياطي يومي والحفاظ على آخر 7 نسخ"""
    with app.app_context():
        source_db = db.engine.url.database
    
    while True:
        try:
            # التحقق من وجود قاعدة البيانات
            if not os.path.exists(source_db):
                time.sleep(60)
                continue
                
            # إنشاء مجلد النسخ الاحتياطي إذا لم يكن موجوداً
            backup_dir = app.config['BACKUP_DIR']
            os.makedirs(backup_dir, exist_ok=True)
            
            timestamp = datetime.now().strftime("%Y%m%d")
            backup_file = os.path.join(backup_dir, f"office_backup_{timestamp}.db")
            
            # إذا كان هناك نسخة احتياطية لنفس اليوم، لا تقم بعمل نسخة جديدة
            if os.path.exists(backup_file):
                time.sleep(24 * 60 * 60)
                continue
            
            # نسخ قاعدة البيانات
            shutil.copy2(source_db, backup_file)
            
            # حذف النسخ القديمة
            backups = glob.glob(os.path.join(backup_dir, "office_backup_*.db"))
            backups.sort(key=os.path.getmtime, reverse=True)
            
            for old_backup in backups[7:]:
                try:
                    os.remove(old_backup)
                except Exception as e:
                    logging.error("فشل حذف نسخة احتياطية: %s", type(e).__name__)
            
            time.sleep(24 * 60 * 60)  # الانتظار 24 ساعة
            
        except Exception as e:
            logging.error("فشل النسخ الاحتياطي: %s", type(e).__name__)
            time.sleep(60 * 60)  # الانتظار ساعة ثم إعادة المحاولة

# بدء النسخ الاحتياطي في خيط منفصل
if __name__ == "__main__" and os.environ.get("OFFICE_AUTO_BACKUP", "1") == "1":
    backup_thread = threading.Thread(target=auto_backup)
    backup_thread.daemon = True
    backup_thread.start()
    app.backup_thread_started = True

# إنشاء مجلدات باستخدام المسارات المطلقة

for _folder in (app.config['UPLOAD_FOLDER'],):
    try:
        os.makedirs(_folder, exist_ok=True)
    except OSError:
        logging.error("cannot create upload folder")

# المسارات
@app.route('/')
def index():
    if 'user' in session or active_customer_id():
        if 'user' in session:
            return redirect(url_for('employee_requests'))
        else:
            return redirect(url_for('customer_dashboard'))
    return services_catalog()


@app.get("/services")
def services_catalog():
    return render_template(
        "services_catalog.html", services=PUBLIC_SERVICES,
        homepage_banner=homepage_banner_settings(),
    )


@app.route("/admin/homepage-banner", methods=["GET", "POST"])
def manage_homepage_banner():
    if not current_user_is_admin():
        abort(403)

    if request.method == "POST":
        if request.content_length and request.content_length > MAX_BANNER_BYTES + 64 * 1024:
            abort(413)
        verify_order_csrf()
        action = request.form.get("action", "save")
        if action not in {"save", "reset"}:
            abort(400)
        photo = request.files.get("image")
        updated_image = None
        if action == "save" and photo and photo.filename:
            try:
                updated_image = normalize_banner_image(photo)
            except ValueError:
                flash("اختر صورة JPG أو PNG أو WebP صالحة لا تتجاوز 5 ميغابايت", "danger")
                return redirect(url_for("manage_homepage_banner"), code=303)

        lock_checkout_changes(db)
        banner = db.session.get(HomepageBanner, 1)
        if banner is None:
            banner = HomepageBanner(id=1)
            db.session.add(banner)
        banner.enabled = request.form.get("enabled") == "on"
        if action == "reset":
            banner.image = None
        elif updated_image:
            banner.image = updated_image
        db.session.commit()
        flash("حُفظت إعدادات البانر", "success")
        return redirect(url_for("manage_homepage_banner"), code=303)

    return render_template("manage_homepage_banner.html", homepage_banner=homepage_banner_settings())


@app.get("/homepage-banner/image")
def homepage_banner_image():
    banner = db.session.get(HomepageBanner, 1)
    if not banner or not banner.image or (not banner.enabled and not current_user_is_admin()):
        abort(404)
    response = send_file(io.BytesIO(banner.image), mimetype="image/webp", max_age=0)
    if not banner.enabled:
        response.cache_control.private = True
        response.cache_control.no_store = True
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/services/<slug>")
def service_details(slug):
    service = PUBLIC_SERVICES.get(slug)
    if service is None:
        abort(404)
    return render_template("service_details.html", service=service, slug=slug)


@app.get("/cities/<slug>")
def city_details(slug):
    if slug not in CITIES:
        abort(404)
    session["order_city"] = slug
    return render_template(
        "city_details.html", city_label=CITIES[slug], services=PUBLIC_SERVICES,
        office=offices_by_city().get(slug),
    )


@app.get("/payment-delivery")
def payment_delivery():
    return render_template("payment_delivery.html")


@app.template_filter("loc")
def localized(value):
    return content.pick(value, locale())


@app.get("/about")
def about_page():
    return render_template("about.html")


@app.get("/business")
def business_page():
    return render_template("business.html")


@app.get("/news")
def news_list():
    seed_content()
    articles = Article.query.filter_by(is_published=True).order_by(Article.published_on.desc()).all()
    return render_template("news_list.html", articles=articles)


@app.get("/news/<slug>")
def news_article(slug):
    seed_content()
    article = Article.query.filter_by(slug=slug, is_published=True).first_or_404()
    return render_template("news_article.html", article=article)


@app.get("/faq")
def faq_page():
    seed_content()
    faq = FaqItem.query.filter_by(is_published=True).order_by(FaqItem.position, FaqItem.id).all()
    return render_template("faq.html", faq=faq)


@app.get("/search")
@limiter.limit("60 per minute")
def search_services():
    query = request.args.get("q", "").strip()[:80]
    results = []
    if len(query) >= 2:
        needle = query.casefold()
        for slug, service in PUBLIC_SERVICES.items():
            haystack = " ".join((translate(service.name), translate(service.description), service.name)).casefold()
            if needle in haystack:
                results.append(slug)
    return render_template("search.html", query=query, results=results)


@app.get("/prices")
def price_list():
    languages_by_tier = {}
    for code, (name, tier) in LANGUAGES.items():
        languages_by_tier.setdefault(tier, []).append(name)
    return render_template("prices.html", pricing=pricing, languages_by_tier=languages_by_tier)


@app.get("/privacy")
def privacy_policy():
    return render_template("privacy.html", policy_version=CONSENT_POLICY_VERSION)


@app.get("/contacts")
def contacts():
    return render_template("contacts.html", offices=offices_by_city())


def staff_service_choices():
    return [{"name": service.name, "price": 0} for service in PUBLIC_SERVICES.values()]


def selected_service_slug():
    slug = request.values.get("service")
    return slug if slug in PUBLIC_SERVICES else None

@app.route('/login', methods=['GET', 'POST'])
@limiter.limit("20 per minute", methods=["POST"])
@limiter.limit("10 per 15 minutes", methods=["POST"], key_func=login_identifier_key)
def login():
    slug = selected_service_slug()
    if request.method == 'POST':
        identifier = request.form.get(
            "identifier", request.form.get("username", request.form.get("phone", "")),
        ).strip()
        password = request.form.get("password", "")

        if identifier and password:
            staff = User.query.filter_by(username=identifier).first()
            customer = Customer.query.filter(Customer.phone.in_({identifier, canonical_phone(identifier)})).first()
            staff_matches = bool(staff and check_password_hash(staff.password, password))
            customer_matches = bool(
                customer and customer.password and check_password_hash(customer.password, password)
            )
            # A shared identifier can match either account, but cannot identify both.
            if staff_matches != customer_matches:
                session.pop("user", None)
                session.pop("user_mfa", None)
                session.pop("customer_id", None)
                session.pop("mfa_pending", None)
                session.pop("mfa_reauth", None)
                session.pop("checkout_csrf", None)
                session.pop("order_csrf", None)
                if staff_matches:
                    security = user_security(staff)
                    if not security.is_active:
                        db.session.rollback()
                        flash('بيانات الدخول غير صحيحة', 'danger')
                        return render_template('login.html', service_slug=slug)
                    # the password alone never logs in: the second step (or its setup) comes next
                    return TWOFACTOR["begin_login"]("staff", staff)
                return TWOFACTOR["begin_login"]("customer", customer, next_slug=slug)

        flash('بيانات الدخول غير صحيحة', 'danger')

    return render_template('login.html', service_slug=slug)


@app.route('/customer_login', methods=['GET', 'POST'])
def customer_login():
    if request.method == "POST":
        return login()
    return redirect(url_for("login", service=selected_service_slug()))


@app.route('/customer_register', methods=['GET', 'POST'])
@limiter.limit("5 per hour", methods=["POST"])
def customer_register():
    if request.method == 'POST':
        name = request.form['name']
        phone = canonical_phone(request.form.get('phone', ''))
        email = request.form['email']  # أصبح حقلًا إلزاميًا
        password = request.form['password']
        
        if not consent_given():
            flash('يجب الموافقة على معالجة البيانات الشخصية', 'danger')
            return redirect(url_for('customer_register', service=selected_service_slug()))

        # التحقق من صحة البريد الإلكتروني
        if not email or '@' not in email:
            flash('يرجى إدخال بريد إلكتروني صحيح', 'danger')
            return redirect(url_for('customer_register', service=selected_service_slug()))
        
        if not phone or len(phone) > 20 or not name.strip() or len(password or "") < 8:
            flash('تحقق من الاسم ورقم الهاتف، وكلمة المرور 8 أحرف على الأقل', 'danger')
            return redirect(url_for('customer_register', service=selected_service_slug()))
        existing = Customer.query.filter_by(phone=phone).first()
        if existing:
            # same response as a successful registration: do not reveal that the number is taken
            flash(REGISTRATION_DONE_MESSAGE, 'success')
            return redirect(url_for('login', service=selected_service_slug()))
        
        new_customer = Customer(
            name=name,
            phone=phone,
            email=email,
            password=generate_password_hash(password)
        )
        db.session.add(new_customer)
        try:
            db.session.flush()
        except IntegrityError:
            # two registrations with the same number at the same moment: the unique index decides,
            # the loser gets the same neutral answer as any duplicate
            db.session.rollback()
            flash(REGISTRATION_DONE_MESSAGE, 'success')
            return redirect(url_for('login', service=selected_service_slug()))
        # the session proved ownership of the guest orders; move them under the new account
        use_db_identity("system")
        db.session.add(ConsentRecord(
            form="register", customer_id=new_customer.id, policy_version=CONSENT_POLICY_VERSION,
        ))
        guest_id = session.get("guest_customer_id")
        if guest_id:
            guest = db.session.get(Customer, guest_id)
            if guest and guest.password is None:
                for order in guest.requests:
                    order.customer = new_customer
                for record in (CustomerNote, FollowUp, CustomerTag, Lead):
                    record.query.filter_by(customer_id=guest.id).update({"customer_id": new_customer.id})
        db.session.commit()
        
        session.pop("guest_customer_id", None)
        flash(REGISTRATION_DONE_MESSAGE, 'success')
        return redirect(url_for('login', service=selected_service_slug()))
    
    return render_template('customer_register.html')


@app.post('/logout')
def logout():
    session.pop('user', None)
    session.pop('user_session_version', None)
    session.pop('user_mfa', None)
    session.pop('mfa_pending', None)
    session.pop('mfa_reauth', None)
    session.pop('customer_search', None)
    return redirect(url_for('login'))

@app.post('/customer_logout')
def customer_logout():
    session.pop('customer_id', None)
    session.pop('customer_session_version', None)
    session.pop('mfa_pending', None)
    session.pop('mfa_reauth', None)
    session.pop('guest_customer_id', None)
    return redirect(url_for('index'))

@app.route('/main')
def main():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    today = datetime.now().strftime('%Y-%m-%d')
    return render_template('main.html', user=session['user'], today=today,
                          services=[{"name": service.name, "price": 0} for service in PUBLIC_SERVICES.values()])

def render_order_board(template, orders, filters, **context):
    active_filter = request.args.get("status", "")
    if active_filter not in filters:
        active_filter = ""
    visible_orders = orders
    if active_filter:
        visible_orders = [order for order in orders if order.status in filters[active_filter][1]]
    return render_template(
        template,
        requests=visible_orders,
        order_filters=filters,
        active_filter=active_filter,
        total_orders=len(orders),
        **context,
    )


@app.route('/customer_dashboard')
def customer_dashboard():
    customer = db.session.get(Customer, active_customer_id()) if active_customer_id() else None
    if customer is None:
        return redirect(url_for('index'))
    requests = ServiceRequest.query.options(selectinload(ServiceRequest.customer), selectinload(ServiceRequest.location), selectinload(ServiceRequest.workflow)).filter_by(customer_id=customer.id).order_by(ServiceRequest.request_date.desc()).all()
    
    return render_order_board(
        "customer_dashboard.html", requests, {
            "action": ("بانتظار إجراء منك", {QUOTE, PAYMENT}),
            "progress": ("قيد المتابعة", {"جديد", "قيد المعالجة", PRODUCTION, READY, SHIPPED}),
            "complete": ("مكتمل", {COMPLETE}),
        }, customer=customer, company=customer_company(),
        service_slug_by_name={service.name: slug for slug, service in PUBLIC_SERVICES.items()},
    )

class OrderOutcome:
    """Result of submit_order(): kind = created | duplicate | error | failed."""

    def __init__(self, kind, order=None, message=""):
        self.kind, self.order, self.message = kind, order, message


def submit_order(service, service_type, selected, city, customer_id, is_guest, channel, csrf_check=None):
    """Validate and save one customer order from request.form / request.files.
    Shared by the website form and the mobile API so both follow exactly the same rules."""
    if service is None:
        return OrderOutcome("error", message="اختر خدمة")
    if service.translation and any(
        not codes or any(code not in TRANSLATION_LANGUAGES for code in codes)
        for codes in selected.values()
    ):
        return OrderOutcome("error", message="اختر لغة مصدر ولغة هدف على الأقل من القائمة")
    if city not in CITIES:
        abort(400)
    if csrf_check is not None:
        csrf_check()
    if not consent_given():
        return OrderOutcome("error", message="يجب الموافقة على معالجة البيانات الشخصية")
    delivery = request.form.get("delivery", "pickup")
    if delivery not in DELIVERY_OPTIONS:
        abort(400)
    delivery_address = request.form.get("delivery_address", "").strip()
    if delivery in {"courier", "mail"} and not 3 <= len(delivery_address) <= 400:
        return OrderOutcome("error", message="أدخل عنوان التسليم")
    contact_name = request.form.get("name", "").strip()
    contact_email = request.form.get("email", "").strip()
    contact_phone = canonical_phone(request.form.get("phone", ""))
    if is_guest and (
        not contact_name or len(contact_name) > 100
        or not contact_phone or len(contact_phone) > 20
        or not 3 <= len(contact_email) <= 100 or "@" not in contact_email
    ):
        return OrderOutcome("error", message="أدخل اسمك وبريدك الإلكتروني ورقم هاتفك")

    variant = request.form.get("variant", "")
    contact_method = request.form.get("contact_method", "phone")
    contact_time = request.form.get("contact_time", "").strip()
    if ((variant and variant not in SERVICE_VARIANTS.get(service_type, {}))
            or contact_method not in CONTACT_METHODS or len(contact_time) > 80):
        abort(400)
    payment_preference = request.form.get("payment_preference", "online")
    if payment_preference not in PAYMENT_PREFERENCES:
        abort(400)
    options, options_error = read_request_options(SERVICE_KIND.get(service_type, "other"))
    if options_error:
        return OrderOutcome("error", message=options_error)

    submission = request.form.get("submission_key", "")
    if SUBMISSION_KEY_RE.match(submission) and db.session.get(OrderSubmission, submission):
        return OrderOutcome("duplicate")
    try:
        description = request.form.get('description', '')

        customer = db.session.get(Customer, customer_id) if customer_id else None
        if customer is None:
            customer = Customer(
                name=contact_name, email=contact_email, phone="guest:" + secrets.token_hex(7),
            )
            db.session.add(customer)
            db.session.flush()
            use_db_identity("customer", customer.id)
        new_request = ServiceRequest(
            customer=customer,
            service_type=service_type,
            description=description,
            status='جديد'
        )
        new_request.workflow = RequestWorkflow(
            contact_name=contact_name if is_guest else customer.name,
            contact_email=contact_email if is_guest else (customer.email or ""),
            contact_phone=contact_phone if is_guest else customer.phone,
            delivery=delivery,
            delivery_address=delivery_address if delivery in {"courier", "mail"} else "",
        )
        new_request.location = RequestLocation(city=city)
        new_request.details = RequestDetails(
            variant=variant, contact_method=contact_method, contact_time=contact_time,
        )
        new_request.payment_preference = RequestPayment(preference=payment_preference)
        new_request.options = options
        if service.translation:
            new_request.languages = RequestLanguages(**selected)
        db.session.add(new_request)
        db.session.flush()  # للحصول على ID
        db.session.add(ConsentRecord(
            form="order" if channel == "web" else "order-app", request_id=new_request.id, customer_id=customer.id,
            policy_version=CONSENT_POLICY_VERSION,
        ))
        if SUBMISSION_KEY_RE.match(submission):
            db.session.add(OrderSubmission(key=submission, request_id=new_request.id))

        # حفظ الملفات بعد التحقق من محتواها الفعلي
        for file in uploads_from_request('document_files'):
            relative_path, file_type, _display = store_upload(file, 'customer_requests', str(new_request.id))
            db.session.add(RequestFile(request_id=new_request.id, file_path=relative_path, file_type=file_type))

        db.session.commit()
        if ORDERS_CREATED is not None:
            ORDERS_CREATED.labels(channel=channel).inc()
        return OrderOutcome("created", order=new_request)

    except IntegrityError:
        db.session.rollback()
        if SUBMISSION_KEY_RE.match(submission) and db.session.get(OrderSubmission, submission):
            return OrderOutcome("duplicate")
        raise
    except UploadRejected:
        db.session.rollback()
        return OrderOutcome("error", message="ملف غير مقبول: PDF أو Word أو JPG أو PNG أو TXT حتى 10 ميغابايت، وحتى 10 ملفات")
    except HTTPException:
        raise
    except Exception as e:
        db.session.rollback()
        logging.error("order submit failed: %s", type(e).__name__)
        return OrderOutcome("failed")


@app.route('/new_service_request', methods=['GET', 'POST'])
@limiter.limit("15 per hour", methods=["POST"])
def new_service_request():
    if request.method == "POST" and request.content_length and request.content_length > 16 * 1024 * 1024:
        abort(413)
    slug = selected_service_slug()
    customer_id = active_customer_id()
    initial_service = PUBLIC_SERVICES.get(slug)
    service_type = request.form.get(
        "service_type", initial_service.name if initial_service else "",
    )
    service = ACTIVE_SERVICES_BY_NAME.get(service_type)
    selected = {
        field: list(dict.fromkeys(request.form.getlist(field)))
        for field in ("source_codes", "target_codes")
    }
    repeat_id = request.args.get("repeat", type=int)
    if request.method == "GET" and repeat_id and customer_id:
        previous = db.session.get(ServiceRequest, repeat_id)
        if previous and previous.customer_id == customer_id and previous.languages:
            selected = {"source_codes": list(previous.languages.source_codes),
                        "target_codes": list(previous.languages.target_codes)}
    city = request.form.get("city", active_city())
    is_guest = not session.get("customer_id")
    form_context = {
        "languages": TRANSLATION_LANGUAGES,
        "selected": selected,
        "service_type": service_type,
        "show_languages": service is not None and service.translation,
        "selected_city": city,
        "guest": is_guest,
    }

    if request.method == 'POST':
        outcome = submit_order(service, service_type, selected, city, customer_id, is_guest,
                               channel="web", csrf_check=verify_order_csrf)
        if outcome.kind == "error":
            flash(outcome.message, "danger")
            return render_template("new_request.html", **form_context), 400
        if outcome.kind == "duplicate":
            flash("تم استلام طلبك مسبقًا", "info")
            return redirect(url_for("customer_dashboard"))
        if outcome.kind == "created":
            session["order_city"] = city
            if customer_id is None:
                session["guest_customer_id"] = outcome.order.customer_id
            flash('تم تقديم طلبك بنجاح، سنقوم بالاتصال بك قريباً', 'success')
            return redirect(url_for('customer_dashboard'))
        flash('حدث خطأ أثناء تقديم الطلب', 'danger')
    
    # تمرير قائمة الخدمات للقالب
    return render_template('new_request.html', **form_context)


@app.route('/add_transaction', methods=['POST'])
def add_transaction():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    requested_services = set(request.form.getlist('services[]'))
    if requested_services.difference(ACTIVE_SERVICES_BY_NAME):
        abort(400)

    try:
        # جمع البيانات من النموذج بشكل صحيح
        services_list = []
        
        # إنشاء قائمة بالخدمات المختارة وأسعارها
        selected_services = {}
        for service_name in ACTIVE_SERVICES_BY_NAME:
            price_key = f'price_{service_name}'
            if service_name in requested_services:
                price_str = request.form.get(price_key, '0')
                try:
                    price = money_input(price_str)
                    if price <= 0:
                        flash(translate("سعر غير صالح للخدمة: {service}").format(service=translate(service_name)), 'warning')
                        return redirect(url_for('main'))
                except:
                    flash(translate("سعر غير صالح للخدمة: {service}").format(service=translate(service_name)), 'warning')
                    return redirect(url_for('main'))
                
                selected_services[service_name] = {
                    "price": price,
                    "status": "قيد التنفيذ"
                }
        
        # التحقق من وجود خدمات وأسعار صالحة
        if len(selected_services) == 0:
            flash('يرجى اختيار خدمة واحدة على الأقل', 'warning')
            return redirect(url_for('main'))
        
        # تحويل القاموس إلى قائمة
        for name, data in selected_services.items():
            services_list.append({
                "name": name, 
                "price": data["price"],
                "status": data["status"]
            })
        
        # حساب الإجمالي
        total_price = sum(item['price'] for item in services_list) * int(request.form['quantity'])
        
        if total_price <= 0:
            flash('السعر الإجمالي يجب أن يكون أكبر من صفر', 'warning')
            return redirect(url_for('main'))
        
        # الحصول على الوقت الحالي (ساعة ودقيقة)
        current_time = datetime.now().strftime('%H:%M')
        
        # تحديد تاريخ الدفع الفعلي وحقول الدفع
        payment_status = request.form['payment_status']
        is_pending = payment_status in ['لاحقاً', 'تقسيط']
        
        # تحديد حقول الدفع بناءً على حالة الدفع
        if payment_status == 'مدفوعة':
            paid_amount = total_price
            remaining_amount = 0.0
            paid_date = datetime.now().strftime('%Y-%m-%d')
        elif payment_status == 'لاحقاً':
            paid_amount = 0.0
            remaining_amount = total_price
            paid_date = None
        elif payment_status == 'تقسيط':
            paid_amount = money_input(request.form.get('paid_amount'))
            if not 0 <= paid_amount <= total_price:
                flash('المبلغ المدفوع يجب أن يكون بين صفر والسعر الإجمالي', 'danger')
                return redirect(request.referrer or url_for('main'))
            remaining_amount = total_price - paid_amount
            paid_date = datetime.now().strftime('%Y-%m-%d')  # تاريخ الدفع للجزء المدفوع
        
        data = {
            'date': datetime.now().strftime('%Y-%m-%d'),
            'time': current_time,
            'user': session['user'],
            'client_name': request.form['client_name'],
            'phone': canonical_phone(request.form.get('phone', '')),
            'office_location': request.form['office_location'],
            'services': json.dumps(services_list, ensure_ascii=False),
            'quantity': int(request.form['quantity']),
            'total': total_price,
            'payment_status': payment_status,
            'payment_method': request.form['payment_method'],
            'receiver_number': request.form.get('receiver_number', ''),
            'paid_amount': paid_amount,
            'remaining_amount': remaining_amount,
            'paid_by': '',
            'receive_date': request.form.get('receive_date', ''),
            'delivery_date': request.form.get('delivery_date', ''),
            'notes': request.form.get('notes', ''),
            'source_language': request.form.get('source_language', ''),
            'target_language': request.form.get('target_language', ''),
            'status': 'قيد التنفيذ',  # الحالة الافتراضية الجديدة
            'paid_date': paid_date,  # تاريخ الدفع الفعلي
            'is_pending': is_pending,  # حالة الدفع
            'is_edit': False  # ليست معاملة معدلة
        }
        
        # التحقق من البيانات
        if not data['client_name']:
            flash('يرجى إدخال اسم العميل', 'warning')
            return redirect(url_for('main'))
        
        if data['quantity'] <= 0:
            flash('العدد يجب أن يكون أكبر من صفر', 'warning')
            return redirect(url_for('main'))
        
        if total_price <= 0:
            flash('السعر الإجمالي يجب أن يكون أكبر من صفر', 'warning')
            return redirect(url_for('main'))
        
        # حفظ المعاملة
        transaction = Transaction(**data)
        db.session.add(transaction)
        db.session.flush()  # الحصول على ID قبل الـ commit
        
        # حفظ الملفات
        for file in uploads_from_request('document_files'):
            relative_path, file_type, _display = store_upload(file, str(transaction.id))
            db.session.add(TransactionFile(transaction_id=transaction.id, file_path=relative_path, file_type=file_type))
        
        db.session.commit()
        
        # إنشاء إشعار للمستخدم
        create_notification(
            session['user'], 
            f'تمت إضافة معاملة جديدة رقم #{transaction.id} للعميل {transaction.client_name}'
        )
        
        flash('تمت إضافة المعاملة بنجاح', 'success')
    
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في إضافة معاملة: %s", type(e).__name__)
        flash('حدث خطأ أثناء إضافة المعاملة', 'danger')
    
    return redirect(url_for('main'))

@app.route('/review_transactions')
def review_transactions():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    # تحديد الحقول المطلوبة فقط
    fields_to_load = [
        Transaction.id, 
        Transaction.date, 
        Transaction.time, 
        Transaction.user, 
        Transaction.client_name, 
        Transaction.phone, 
        Transaction.office_location,
        Transaction.services, 
        Transaction.quantity, 
        Transaction.total, 
        Transaction.payment_status,
        Transaction.payment_method, 
        Transaction.receiver_number, 
        Transaction.paid_amount, 
        Transaction.remaining_amount,
        Transaction.receive_date, 
        Transaction.delivery_date, 
        Transaction.notes, 
        Transaction.source_language, 
        Transaction.target_language,
        Transaction.status, 
        Transaction.paid_by, 
        Transaction.paid_date, 
        Transaction.is_pending,
        Transaction.is_edit
    ]
    
    # تطبيق الفلاتر مع تحديد الحقول
    query = Transaction.query.options(load_only(*fields_to_load)).filter(Transaction.status != 'ملغية (تم التعديل)')
    
    filter_pending = request.args.get('pending', 'false') == 'true'
    simplified = request.args.get('simplified', 'false') == 'true'
    status_filter = request.args.get('status_filter', '')  # الفلتر الجديد
    date_partition = request.args.get('date_partition', '')  # تجزئة التاريخ
    
    # فلترة المعاملات غير المدفوعة (لاحقاً أو تقسيط)
    if filter_pending or simplified:
        query = query.filter(Transaction.payment_status.in_(['لاحقاً', 'تقسيط']))
    
    # فلترة حسب حالة المعاملة
    if status_filter:
        query = query.filter(Transaction.status == status_filter)
    
    # فلاتر إضافية
    client_name = request.args.get('client_name')
    if client_name:
        query = query.filter(Transaction.client_name.like(f'%{client_name}%'))
    
    phone_filter = request.args.get('phone')
    if phone_filter:
        query = query.filter(Transaction.phone.like(f'%{phone_filter}%'))
    
    payment_status_filter = request.args.get('payment_status')
    if payment_status_filter and payment_status_filter != 'الكل':
        query = query.filter_by(payment_status=payment_status_filter)
    
    # فلتر جديد: طريقة الدفع (كاش أو أونلاين)
    payment_method_filter = request.args.get('payment_method')
    if payment_method_filter and payment_method_filter != 'الكل':
        query = query.filter(Transaction.payment_method == payment_method_filter)
    
    date_filter = request.args.get('date_filter')
    if date_filter:
        today = datetime.now().date()
        
        if date_filter == 'today':
            query = query.filter(Transaction.date == today.strftime('%Y-%m-%d'))
        elif date_filter == 'yesterday':
            yesterday = today - timedelta(days=1)
            query = query.filter(Transaction.date == yesterday.strftime('%Y-%m-%d'))
        elif date_filter == 'this_week':
            start_of_week = today - timedelta(days=today.weekday())
            end_of_week = start_of_week + timedelta(days=6)
            query = query.filter(Transaction.date.between(
                start_of_week.strftime('%Y-%m-%d'),
                end_of_week.strftime('%Y-%m-%d')
            ))
        elif date_filter == 'this_month':
            start_of_month = today.replace(day=1)
            end_of_month = (start_of_month + timedelta(days=32)).replace(day=1) - timedelta(days=1)
            query = query.filter(Transaction.date.between(
                start_of_month.strftime('%Y-%m-%d'),
                end_of_month.strftime('%Y-%m-%d')
            ))
        elif date_filter == 'last_month':
            first_day_current_month = today.replace(day=1)
            last_month_end = first_day_current_month - timedelta(days=1)
            last_month_start = last_month_end.replace(day=1)
            query = query.filter(Transaction.date.between(
                last_month_start.strftime('%Y-%m-%d'),
                last_month_end.strftime('%Y-%m-%d')
            ))
    
    # فلترة حسب النطاق الزمني
    start_date = request.args.get('start_date')
    end_date = request.args.get('end_date')
    if start_date and end_date:
        query = query.filter(Transaction.date.between(start_date, end_date))
    
    # فلترة حسب اللغة المصدر (نص حر)
    source_lang_filter = request.args.get('source_language')
    if source_lang_filter:
        query = query.filter(Transaction.source_language.like(f'%{source_lang_filter}%'))
    
    # فلترة حسب اللغة الهدف (نص حر)
    target_lang_filter = request.args.get('target_language')
    if target_lang_filter:
        query = query.filter(Transaction.target_language.like(f'%{target_lang_filter}%'))
    
    # فلترة حسب الخدمة (بحث جزئي)
    service_filter = request.args.get('service_filter')
    if service_filter and service_filter != 'الكل':
        query = query.filter(Transaction.services.like(f'%"{service_filter}"%'))
    
    # فلترة حسب الوقت
    start_time = request.args.get('start_time')
    end_time = request.args.get('end_time')
    if start_time and end_time:
        query = query.filter(Transaction.time >= start_time, Transaction.time <= end_time)
    
    # تجزئة البيانات حسب التاريخ
    if date_partition:
        partition_field = {
            'daily': Transaction.date,
            'weekly': func.strftime('%Y-%W', Transaction.date),
            'monthly': func.strftime('%Y-%m', Transaction.date)
        }.get(date_partition, Transaction.date)
        
        query = query.group_by(partition_field)
    
    # الترقيم
    page = request.args.get('page', 1, type=int)
    per_page = 10
    transactions_pagination = query.order_by(Transaction.date.desc(), Transaction.time.desc()).paginate(page=page, per_page=per_page)
    transactions = transactions_pagination.items
    
    # حساب الإحصائيات باستخدام استعلامات تجميعية
    stats = {
        'daily_gross_income': 0,  # الجديد: الدخل اليومي الإجمالي
        'daily_income': 0,        # الجديد: الدخل اليومي الصافي
        'monthly_gross_income': 0, # الجديد: الدخل الشهري الإجمالي
        'monthly_income': 0,      # الجديد: الدخل الشهري الصافي
        'daily_count': 0,
    }
    
    today = datetime.now().date()
    today_str = today.strftime('%Y-%m-%d')
    current_month = today.month
    current_year = today.year
    
    # حساب الدخل اليومي الإجمالي (جميع المدفوعات بتاريخ اليوم)
    daily_income_query = db.session.query(
        func.sum(Transaction.paid_amount)
    ).filter(
        Transaction.paid_date == today_str
    ).scalar() or 0
    
    stats['daily_gross_income'] = daily_income_query
    
    # حساب المعاملات اليومية (جميع المعاملات التي تم إنشاؤها اليوم)
    daily_created_transactions = db.session.query(
        func.count(Transaction.id)
    ).filter(
        Transaction.date == today_str
    ).scalar() or 0
    
    stats['daily_count'] = daily_created_transactions
    
    # حساب الدخل الشهري الإجمالي: جميع المدفوعات في الشهر الحالي
    monthly_income_query = db.session.query(
        func.sum(Transaction.paid_amount)
    ).filter(
        Transaction.paid_date.like(f"{current_year}-{current_month:02d}-%")
    ).scalar() or 0
    
    stats['monthly_gross_income'] = monthly_income_query
    
    # حساب إجمالي المصاريف
    total_expenses = db.session.query(
        func.sum(Expense.amount)
    ).scalar() or 0
    
    # حساب المصاريف اليومية
    daily_expenses = db.session.query(
        func.sum(Expense.amount)
    ).filter(
        Expense.date == today_str
    ).scalar() or 0
    
    # حساب المصاريف الشهرية (الشهر الحالي فقط)
    monthly_expenses = db.session.query(
        func.sum(Expense.amount)
    ).filter(
        Expense.date.like(f"{current_year}-{current_month:02d}-%")
    ).scalar() or 0
    
    # حساب الدخل اليومي الصافي
    stats['daily_income'] = stats['daily_gross_income'] - daily_expenses
    
    # حساب الدخل الشهري الصافي
    stats['monthly_income'] = stats['monthly_gross_income'] - monthly_expenses
    
    # حساب إجمالي الديون المستحقة باستخدام استعلام فعال
    pending_total = db.session.query(
        func.sum(
            case(
                (Transaction.payment_status == 'لاحقاً', Transaction.total),
                (Transaction.payment_status == 'تقسيط', Transaction.remaining_amount),
                else_=0
            )
        )
    ).filter(Transaction.is_pending == True).scalar() or 0
    
    # احسب مواعيد التسليم القريبة (خلال 3 أيام)
    today = datetime.now().date()
    three_days_later = today + timedelta(days=3)
    
    upcoming_deliveries = Transaction.query.filter(
        Transaction.delivery_date != None,
        Transaction.delivery_date <= three_days_later.strftime('%Y-%m-%d'),
        Transaction.delivery_date >= today.strftime('%Y-%m-%d'),
        Transaction.status != 'تم الإنجاز'
    ).options(load_only(Transaction.id, Transaction.client_name, Transaction.delivery_date)).all()
    
    # جلب الإشعارات للمستخدم الحالي
    user = User.query.filter_by(username=session['user']).first()
    notifications = []
    unread_count = 0
    if user:
        notifications = Notification.query.filter_by(user_id=user.id).order_by(Notification.timestamp.desc()).limit(5).all()
        unread_count = Notification.query.filter_by(user_id=user.id, is_read=False).count()
    
    # حساب الإحصائيات المالية للمعاملات المصفاة
    filtered_stats = {
        'total_sum': 0,
        'paid_sum': 0,
        'remaining_sum': 0,
        'count': len(transactions)
    }
    
    if transactions:
        # استخدام استعلام تجميعي بدلاً من معالجة في الذاكرة
        aggregated = db.session.query(
            func.sum(Transaction.total),
            func.sum(Transaction.paid_amount),
            func.sum(Transaction.remaining_amount)
        ).filter(Transaction.id.in_([t.id for t in transactions])).first()
        
        if aggregated:
            filtered_stats['total_sum'] = aggregated[0] or 0
            filtered_stats['paid_sum'] = aggregated[1] or 0
            filtered_stats['remaining_sum'] = aggregated[2] or 0
    
    # ترجمة المصطلحات للروسية
    russian_translations = {
        "مدفوعة": "Оплачено",
        "لاحقاً": "Позже",
        "تقسيط": "Рассрочка",
        "قيد التنفيذ": "В процессе",
        "تم الإنجاز": "Завершено",
        "كاش": "Наличные",
        "أونلاين": "Онлайн"
    }
    
    return render_template(
        'review_transactions.html',
        transactions=transactions,
        stats=stats,
        filtered_stats=filtered_stats,  # تمرير الإحصائيات المصفاة
        filter_pending=filter_pending,
        simplified=simplified,
        user=session['user'],
        service_names=SERVICES_BY_NAME,
        services=staff_service_choices(),
        expenses=Expense.query.all(),  # إضافة المصاريف للعرض
        total_expenses=total_expenses,
        daily_expenses=daily_expenses,
        pending_total=pending_total,  # الجديد: الديون المستحقة
        pagination=transactions_pagination,
        upcoming_deliveries=upcoming_deliveries,
        today=today,
        notifications=notifications,
        unread_count=unread_count,
        highlight_from_request=True,
        russian_translations=russian_translations
    )

@app.route('/update_to_paid/<int:transaction_id>', methods=['POST'])
def update_to_paid(transaction_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    lock_checkout_changes(db)
    if checkout_blocks_changes(transaction_id):
        flash("توجد دفعة إلكترونية مرتبطة بهذه المعاملة", "warning")
        return redirect(url_for("review_transactions"))

    try:
        transaction = Transaction.query.get(transaction_id)
        if transaction:
            order = transaction.service_request
            if order and order.workflow:
                verify_order_csrf()
            if order and not can_pay_order(order):
                abort(409)
            if order and order.status == PAYMENT:
                order.status = status_after_payment(order)
            transaction.payment_status = 'مدفوعة'
            transaction.paid_date = datetime.now().strftime('%Y-%m-%d')  # تحديث تاريخ الدفع الفعلي
            transaction.paid_by = session['user']
            transaction.paid_amount = transaction.total
            transaction.remaining_amount = 0
            transaction.is_pending = False  # تحديث الحالة
            db.session.commit()
            
            # إنشاء إشعار للمستخدم
            create_notification(
                session['user'], 
                f'تم دفع معاملة رقم #{transaction.id} للعميل {transaction.client_name}',
                url_for('review_transactions')
            )
            
            flash('تم تحديث حالة الدفع بنجاح', 'success')
        else:
            flash('المعاملة غير موجودة', 'danger')
    except HTTPException:
        raise
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في تحديث حالة الدفع: %s", type(e).__name__)
        flash('حدث خطأ أثناء تحديث حالة الدفع', 'danger')
    
    return redirect(request.referrer or url_for('review_transactions'))

@app.route('/complete_transaction/<int:transaction_id>', methods=['POST'])
def complete_transaction(transaction_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    try:
        transaction = Transaction.query.get(transaction_id)
        if transaction:
            services = json.loads(transaction.services) if transaction.services else []
            if any(service["name"] not in SERVICES_BY_NAME for service in services):
                return redirect(url_for("review_transactions"))
            transaction.status = 'تم الإنجاز'
            for service in services:
                if service.get('status') != 'تم الإنجاز':
                    service['status'] = 'تم الإنجاز'
            transaction.services = json.dumps(services, ensure_ascii=False)
            
            db.session.commit()
            
            # إنشاء إشعار للمستخدم
            create_notification(
                session['user'], 
                f'تم إنجاز معاملة رقم #{transaction.id} للعميل {transaction.client_name}',
                url_for('review_transactions')
            )
            
            flash('تم نقل المعاملة إلى حالة "تم الإنجاز" وإنجاز جميع الخدمات بنجاح', 'success')
        else:
            flash('المعاملة غير موجودة', 'danger')
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في نقل حالة المعاملة: %s", type(e).__name__)
        flash('حدث خطأ أثناء نقل حالة المعاملة', 'danger')
    
    return redirect(request.referrer or url_for('review_transactions'))

@app.route('/complete_service/<int:transaction_id>/<service_name>', methods=['POST'])
def complete_service(transaction_id, service_name):
    if 'user' not in session:
        flash('يجب تسجيل الدخول أولاً', 'danger')
        return redirect(url_for('login'))
    
    transaction = Transaction.query.get(transaction_id)
    if not transaction:
        flash('المعاملة غير موجودة', 'danger')
        return redirect(request.referrer or url_for('review_transactions'))
    
    try:
        services = json.loads(transaction.services) if transaction.services else []
        if any(service["name"] not in SERVICES_BY_NAME for service in services):
            return redirect(url_for("review_transactions"))
        updated = False
        
        # تحديث حالة الخدمة المحددة
        for service in services:
            if service['name'] == service_name:
                service['status'] = 'تم الإنجاز'
                updated = True
                break
        
        if updated:
            transaction.services = json.dumps(services, ensure_ascii=False)
            db.session.commit()
            
            # إنشاء إشعار للمستخدم
            create_notification(
                session['user'], 
                f'تم إنجاز خدمة {service_name} في معاملة رقم #{transaction.id}',
                url_for('review_transactions')
            )
            
            flash(translate("تم إنجاز خدمة {service} بنجاح").format(service=translate(service_name)), 'success')
        else:
            flash('لم يتم العثور على الخدمة', 'warning')
            
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في إنجاز الخدمة: %s", type(e).__name__)
        flash('حدث خطأ أثناء إنجاز الخدمة', 'danger')
    
    return redirect(request.referrer or url_for('review_transactions'))

@app.route('/edit_transaction/<int:transaction_id>', methods=['GET', 'POST'])
def edit_transaction(transaction_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    if request.method == "POST":
        lock_checkout_changes(db)
    original_transaction = Transaction.query.get_or_404(transaction_id)
    
    if request.method == "POST" and (
        checkout_blocks_changes(transaction_id)
        or (original_transaction.service_request and original_transaction.service_request.workflow)
    ):
        flash("توجد معاملة مرتبطة بطلب قائم", "warning")
        return redirect(url_for("review_transactions"))

    services_data = json.loads(original_transaction.services) if original_transaction.services else []
    
    if any(service["name"] not in SERVICES_BY_NAME for service in services_data):
        return redirect(url_for("review_transactions"))

    service_names = list(dict.fromkeys(request.form.getlist('services[]')))
    if request.method == "POST" and (not service_names or set(service_names).difference(SERVICES_BY_NAME)):
        abort(400)

    # إزالة التحقق من الصلاحية - أي مستخدم يمكنه تعديل أي معاملة
    if request.method == 'POST':
        try:
            # المرفقات الأصلية تنتقل إلى المعاملة المعدّلة ولا تُحذف
            kept_files = TransactionFile.query.filter_by(transaction_id=original_transaction.id).all()
            for file in kept_files:
                file.transaction_id = None
            db.session.flush()
            db.session.delete(original_transaction)
            db.session.flush()
            
            # إنشاء معاملة جديدة بالبيانات المعدلة
            services_list = []
            
            # إنشاء قائمة بالخدمات المختارة وأسعارها وحالاتها
            for service_name in service_names:
                if service_name:  # إذا كانت الخدمة مختارة
                    price_key = f'price_{service_name}'
                    status_key = f'status_{service_name}'
                    
                    price_str = request.form.get(price_key, '0')
                    status = request.form.get(status_key, 'قيد التنفيذ')
                    
                    try:
                        price = money_input(price_str)
                        if price <= 0:
                            flash(translate("سعر غير صالح للخدمة: {service}").format(service=translate(service_name)), 'danger')
                            return redirect(url_for('edit_transaction', transaction_id=transaction_id))
                    except:
                        flash(translate("سعر غير صالح للخدمة: {service}").format(service=translate(service_name)), 'danger')
                        return redirect(url_for('edit_transaction', transaction_id=transaction_id))
                    
                    services_list.append({
                        "name": service_name,
                        "price": price,
                        "status": status
                    })
            
            # التحقق من وجود خدمات وأسعار صالحة
            if len(services_list) == 0:
                flash('يرجى اختيار خدمة واحدة على الأقل', 'danger')
                return redirect(url_for('edit_transaction', transaction_id=transaction_id))
            
            # حساب الإجمالي
            total_price = sum(item['price'] for item in services_list)
            quantity = int(request.form['quantity'])
            if quantity <= 0:
                flash('العدد يجب أن يكون أكبر من صفر', 'warning')
                return redirect(url_for('edit_transaction', transaction_id=transaction_id))
            total_price = total_price * quantity
            
            # تحديد تاريخ الدفع الفعلي وحقول الدفع
            payment_status = request.form['payment_status']
            is_pending = payment_status in ['لاحقاً', 'تقسيط']
            
            # تحديد حقول الدفع بناءً على حالة الدفع
            if payment_status == 'مدفوعة':
                paid_amount = total_price
                remaining_amount = 0.0
                paid_date = datetime.now().strftime('%Y-%m-%d')
            elif payment_status == 'لاحقاً':
                paid_amount = 0.0
                remaining_amount = total_price
                paid_date = None
            elif payment_status == 'تقسيط':
                paid_amount = money_input(request.form.get('paid_amount'))
                if not 0 <= paid_amount <= total_price:
                    flash('المبلغ المدفوع يجب أن يكون بين صفر والسعر الإجمالي', 'danger')
                    return redirect(request.referrer or url_for('main'))
                remaining_amount = total_price - paid_amount
                paid_date = datetime.now().strftime('%Y-%m-%d')  # تاريخ الدفع للجزء المدفوع
            
            # إنشاء معاملة جديدة بالبيانات المعدلة
            edited_transaction = Transaction(
                date=datetime.now().strftime('%Y-%m-%d'),
                time=datetime.now().strftime('%H:%M'),
                user=session['user'],
                client_name=request.form['client_name'],
                phone=canonical_phone(request.form.get('phone', '')),
                office_location=request.form['office_location'],
                services=json.dumps(services_list, ensure_ascii=False),
                quantity=quantity,
                total=total_price,
                payment_status=payment_status,
                payment_method=request.form['payment_method'],
                receiver_number=request.form.get('receiver_number', ''),
                paid_amount=paid_amount,
                remaining_amount=remaining_amount,
                paid_by='',
                receive_date=request.form.get('receive_date', ''),
                delivery_date=request.form.get('delivery_date', ''),
                notes=f"تم التعديل على المعاملة الأصلية #{original_transaction.id}\n" + request.form.get('notes', ''),
                source_language=request.form.get('source_language', ''),
                target_language=request.form.get('target_language', ''),
                status=request.form.get('status', 'قيد التنفيذ'),
                paid_date=paid_date,
                is_pending=is_pending,
                is_edit=True  # علامة أن هذه معاملة معدلة
            )
            
            # حفظ المعاملة المعدلة
            db.session.add(edited_transaction)
            db.session.flush()
            for file in kept_files:
                file.transaction_id = edited_transaction.id
            
            # حفظ الملفات الجديدة للمعاملة المعدلة
            for file in uploads_from_request('document_files'):
                relative_path, file_type, _display = store_upload(file, str(edited_transaction.id))
                db.session.add(TransactionFile(transaction_id=edited_transaction.id, file_path=relative_path, file_type=file_type))
            
            db.session.commit()
            
            # إنشاء إشعار للمستخدم
            create_notification(
                session['user'], 
                f'تم تعديل معاملة رقم #{original_transaction.id} وإنشاء معاملة جديدة #{edited_transaction.id}',
                url_for('review_transactions')
            )
            
            flash('تم تحديث المعاملة بنجاح وإنشاء معاملة جديدة', 'success')
            return redirect(url_for('review_transactions'))
        except Exception as e:
            db.session.rollback()
            logging.error("خطأ في تعديل المعاملة: %s", type(e).__name__)
            flash('حدث خطأ أثناء تعديل المعاملة', 'danger')
            # إعادة تحميل الصفحة مع البيانات المدخلة
            services_data = services_list
    
    # جلب الملفات المرفقة
    files = TransactionFile.query.filter_by(transaction_id=transaction_id).all()
    
    # إنشاء قاموس للخدمات المختارة للبحث السريع
    selected_services_dict = {service['name']: service for service in services_data}
    
    return render_template(
        'edit_transaction.html',
        transaction=original_transaction,
        services=staff_service_choices(),
        selected_services=services_data,
        selected_services_dict=selected_services_dict,
        files=files,
        user=session['user']
    )


@app.route('/delete_transaction/<int:transaction_id>', methods=['POST'])
def delete_transaction(transaction_id):
    if 'user' not in session or not current_user_is_admin():
        flash('ليس لديك صلاحية لهذا الإجراء', 'danger')
        return redirect(url_for('review_transactions'))
    
    lock_checkout_changes(db)
    if checkout_blocks_changes(transaction_id):
        flash("توجد دفعة إلكترونية مرتبطة بهذه المعاملة", "warning")
        return redirect(url_for("review_transactions"))

    try:
        transaction = Transaction.query.get(transaction_id)
        if transaction and transaction.service_request and transaction.service_request.workflow:
            flash("توجد معاملة مرتبطة بطلب قائم", "warning")
            return redirect(url_for("review_transactions"))
        if transaction:
            # حذف الملفات المرتبطة
            files = TransactionFile.query.filter_by(transaction_id=transaction_id).all()
            for file in files:
                delete_after_commit(upload_path(file.file_path))
                db.session.delete(file)
            
            db.session.delete(transaction)
            db.session.commit()
            
            # إنشاء إشعار للمستخدم
            create_notification(
                session['user'], 
                f'تم حذف معاملة رقم #{transaction_id}',
                url_for('review_transactions')
            )
            
            flash('تم حذف المعاملة بنجاح', 'success')
        else:
            flash('المعاملة غير موجودة', 'danger')
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في حذف المعاملة: %s", type(e).__name__)
        flash('حدث خطأ أثناء حذف المعاملة', 'danger')
    
    return redirect(url_for('review_transactions')) 

@app.before_request
def block_public_office_files():
    if request.endpoint == "static":
        filename = posixpath.normpath(request.view_args["filename"])
        if filename.split("/", 1)[0] in {"transaction_files", "reports"}:
            abort(404)


def serve_office_attachment(file_path, download_name=None):
    prefix = "transaction_files/"
    if not file_path.startswith(prefix):
        abort(404)
    response = send_from_directory(
        app.config["UPLOAD_FOLDER"], file_path[len(prefix):],
        as_attachment=download_name is not None, download_name=download_name,
    )
    response.cache_control.private = True
    response.cache_control.no_store = True
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/request-attachments/<int:file_id>")
def request_attachment(file_id):
    if not session.get("user") and not active_customer_id():
        abort(404)
    attachment = db.get_or_404(RequestFile, file_id)
    if not session.get("user") and (
        attachment.request is None or attachment.request.customer_id != active_customer_id()
    ):
        abort(404)
    return serve_office_attachment(attachment.file_path)


@app.get("/transaction-attachments/<int:file_id>")
def transaction_attachment(file_id):
    if not session.get("user"):
        abort(404)
    attachment = db.get_or_404(TransactionFile, file_id)
    return serve_office_attachment(attachment.file_path)


@app.route('/transaction_files/<int:transaction_id>')
def transaction_files(transaction_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    transaction = Transaction.query.get(transaction_id)
    files = TransactionFile.query.filter_by(transaction_id=transaction_id).all()
    
    return render_template(
        'transaction_files.html',
        transaction=transaction,
        files=files,
        user=session['user']
    )

@app.route('/delete_file/<int:file_id>', methods=['POST'])
def delete_file(file_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    file_record = TransactionFile.query.get(file_id)
    if not file_record:
        flash('الملف غير موجود', 'danger')
        return redirect(request.referrer or url_for('review_transactions'))
    
    # التحقق من الصلاحية: إما المستخدم هو الذي أضاف المعاملة أو هو المدير
    transaction = Transaction.query.get(file_record.transaction_id)
    if session['user'] != transaction.user and not current_user_is_admin():
        flash('ليس لديك صلاحية لحذف هذا الملف', 'danger')
        return redirect(request.referrer or url_for('review_transactions'))
    
    try:
        # حذف الملف من النظام
        delete_after_commit(upload_path(file_record.file_path))
        
        # حذف السجل من قاعدة البيانات
        db.session.delete(file_record)
        db.session.commit()
        
        # إنشاء إشعار للمستخدم
        create_notification(
            session['user'], 
            f'تم حذف ملف من معاملة رقم #{transaction.id}',
            url_for('transaction_files', transaction_id=transaction.id)
        )
        
        flash('تم حذف الملف بنجاح', 'success')
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في حذف الملف: %s", type(e).__name__)
        flash('حدث خطأ أثناء حذف الملف', 'danger')
    
    return redirect(request.referrer or url_for('review_transactions'))

@app.route('/export_pdf')
def export_pdf():
    if 'user' not in session or not current_user_is_admin():
        flash('ليس لديك صلاحية لهذا الإجراء', 'danger')
        return redirect(url_for('review_transactions'))
    
    try:
        # جلب الحقول الضرورية فقط
        fields = [
            Transaction.id,
            Transaction.date,
            Transaction.time,
            Transaction.user,
            Transaction.client_name,
            Transaction.phone,
            Transaction.office_location,
            Transaction.services,
            Transaction.quantity,
            Transaction.total,
            Transaction.payment_status,
            Transaction.payment_method,
            Transaction.receiver_number,
            Transaction.paid_amount,
            Transaction.remaining_amount,
            Transaction.receive_date,
            Transaction.delivery_date,
            Transaction.source_language,
            Transaction.target_language,
            Transaction.status,
            Transaction.paid_date
        ]
        
        # جلب جميع المعاملات مع الحقول المحددة فقط
        transactions = Transaction.query.options(load_only(*fields)).order_by(
            Transaction.date.desc(), 
            Transaction.time.desc()
        ).all()
        
        font_path = os.environ.get(
            "OFFICE_REPORT_FONT", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
        )
        pdfmetrics.registerFont(TTFont("OfficeReport", font_path))
        rtl = locale() == "ar"
        style = ParagraphStyle(
            "ReportCell", fontName="OfficeReport", fontSize=8, leading=11,
            alignment=TA_RIGHT if rtl else TA_LEFT,
        )

        def cell(value, style=style):
            text = get_display(reshape(str(value if value is not None else "")))
            return Paragraph(escape(text).replace("\n", "<br/>"), style)

        headers = [
            "رقم", "التاريخ", "الوقت", "المستخدم", "اسم العميل", "الهاتف", "المكان",
            "الخدمة", "العدد", "الإجمالي", "حالة الدفع", "طريقة الدفع",
            "رقم المستلم", "المدفوع", "المتبقي", "تاريخ الاستلام", "تاريخ التسليم",
            "الحالة", "تاريخ الدفع الفعلي",
        ]
        rows = [[cell(translate(header)) for header in headers]]
        for trans in transactions:
            services_list = json.loads(trans.services) if trans.services else []
            services_text = "\n".join(
                f"{translate(service['name'])} ({service['price']}) - {translate(service['status'])}"
                for service in services_list
            )
            rows.append([cell(value) for value in (
                trans.id, trans.date, trans.time, trans.user, trans.client_name, trans.phone,
                translate(trans.office_location), services_text,
                trans.quantity, trans.total, translate(trans.payment_status),
                translate(trans.payment_method), trans.receiver_number, trans.paid_amount,
                trans.remaining_amount, trans.receive_date, trans.delivery_date,
                translate(trans.status), trans.paid_date,
            )])

        output = io.BytesIO()
        document = SimpleDocTemplate(
            output, pagesize=landscape(A3), leftMargin=24, rightMargin=24,
            topMargin=24, bottomMargin=24,
        )
        weights = [0.5, 1, 0.6, 1, 1.3, 1.1, 0.9, 2.5, 0.6, 0.85,
                   0.85, 0.85, 1.1, 0.8, 0.8, 1, 1, 0.8, 1]
        if rtl:
            weights.reverse()
            rows = [list(reversed(row)) for row in rows]
        table = LongTable(
            rows, colWidths=[(document.width - 12) * weight / sum(weights) for weight in weights],
            repeatRows=1, splitInRow=1,
        )
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#cbd5e1")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        title_style = ParagraphStyle("ReportTitle", parent=style, fontSize=16, leading=20)
        document.build([
            cell(translate("تقرير المعاملات"), title_style),
            cell(f"{translate('تاريخ التقرير:')} {datetime.now():%Y-%m-%d %H:%M}"),
            Spacer(1, 12),
            table,
        ])
        output.seek(0)
        return send_file(
            output, as_attachment=True, download_name="transactions_report.pdf",
            mimetype="application/pdf",
        )
    
    except Exception as e:
        logging.error("خطأ في تصدير PDF: %s", type(e).__name__)
        flash('حدث خطأ أثناء تصدير التقرير', 'danger')
        return redirect(url_for('review_transactions'))

@app.route('/export_excel')
def export_excel():
    if 'user' not in session or not current_user_is_admin():
        flash('ليس لديك صلاحية لهذا الإجراء', 'danger')
        return redirect(url_for('review_transactions'))
    
    try:
        # تحديد الحقول المطلوبة فقط
        fields = [
            Transaction.id,
            Transaction.date,
            Transaction.time,
            Transaction.user,
            Transaction.client_name,
            Transaction.phone,
            Transaction.office_location,
            Transaction.services,
            Transaction.quantity,
            Transaction.total,
            Transaction.payment_status,
            Transaction.payment_method,
            Transaction.receiver_number,
            Transaction.paid_amount,
            Transaction.remaining_amount,
            Transaction.receive_date,
            Transaction.delivery_date,
            Transaction.source_language,
            Transaction.target_language,
            Transaction.status,
            Transaction.paid_date
        ]
        
        # جلب البيانات مع الحقول المحددة فقط
        transactions = Transaction.query.options(load_only(*fields)).order_by(
            Transaction.date.desc(), 
            Transaction.time.desc()
        ).all()
        
        # تحضير البيانات لملف Excel
        data = []
        for trans in transactions:
            services_list = json.loads(trans.services) if trans.services else []
            services_text = ", ".join(
                f"{translate(service['name'])} ({service['price']}) - {translate(service['status'])}"
                for service in services_list
            )
            
            data.append({
                translate("رقم"): trans.id,
                translate("التاريخ"): trans.date,
                translate("الوقت"): trans.time,
                translate("المستخدم"): trans.user,
                translate("اسم العميل"): trans.client_name,
                translate("الهاتف"): trans.phone or "",
                translate("المكان"): translate(trans.office_location or ""),
                translate("الخدمة"): services_text,
                translate("العدد"): trans.quantity,
                translate("الإجمالي"): trans.total,
                translate("حالة الدفع"): translate(trans.payment_status or ""),
                translate("طريقة الدفع"): translate(trans.payment_method or ""),
                translate("رقم المستلم"): trans.receiver_number or "",
                translate("المدفوع"): trans.paid_amount,
                translate("المتبقي"): trans.remaining_amount,
                translate("تاريخ الاستلام"): trans.receive_date or "",
                translate("تاريخ التسليم"): trans.delivery_date or "",
                translate("اللغة المصدر"): trans.source_language or "",
                translate("اللغة الهدف"): trans.target_language or "",
                translate("الحالة"): translate(trans.status or ""),
                translate("تاريخ الدفع الفعلي"): trans.paid_date or ""  # الجديد
            })
        
        # إنشاء DataFrame
        df = pd.DataFrame(data)
        
        # إنشاء ملف Excel في الذاكرة
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            sheet_name = translate('المعاملات')
            df.to_excel(writer, sheet_name=sheet_name, index=False)
            
            # تنسيق الأعمدة
            worksheet = writer.sheets[sheet_name]
            worksheet.sheet_view.rightToLeft = locale() == 'ar'
            for idx, col in enumerate(df.columns):
                max_len = max(df[col].astype(str).map(len).max(), len(col)) + 2
                worksheet.column_dimensions[chr(65 + idx)].width = max_len
        
        output.seek(0)
        
        # إرسال الملف
        return send_file(
            output,
            as_attachment=True,
            download_name=f"transactions_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
    
    except Exception as e:
        logging.error("خطأ في تصدير Excel: %s", type(e).__name__)
        flash('حدث خطأ أثناء تصدير التقرير', 'danger')
        return redirect(url_for('review_transactions'))

@app.route('/print_transaction/<int:transaction_id>')
def print_transaction(transaction_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    transaction = Transaction.query.get_or_404(transaction_id)
    services_list = json.loads(transaction.services) if transaction.services else []
    
    return render_template(
        'print_transaction.html',
        transaction=transaction,
        services_list=services_list,
        datetime=datetime
    )

@app.route('/manage_users')
def manage_users():
    if 'user' not in session or not current_user_is_admin():
        flash('ليس لديك صلاحية لهذه الصفحة', 'danger')
        return redirect(url_for('main'))
    
    users = User.query.all()
    enabled_users = set(db.session.execute(
        db.select(MfaCredential.user_id).where(MfaCredential.user_id.is_not(None), MfaCredential.confirmed_at.is_not(None))
    ).scalars())
    names = {user.id: user.username for user in users}
    security_log = db.session.execute(
        db.select(SecurityEvent).order_by(SecurityEvent.created_at.desc()).limit(30)).scalars().all()
    return render_template('manage_users.html', users=users, mfa_enabled=enabled_users,
                           security_log=security_log, staff_names=names)

@app.route('/add_user', methods=['POST'])
def add_user():
    if 'user' not in session or not current_user_is_admin():
        return jsonify({'success': False, 'message': translate('غير مصرح')}), 403
    
    try:
        username = request.form['username']
        password = request.form['password']
        
        if not username or not password:
            return jsonify({'success': False, 'message': translate('يرجى ملء جميع الحقول')}), 400
        
        existing_user = User.query.filter_by(username=username).first()
        if existing_user:
            return jsonify({'success': False, 'message': translate('اسم المستخدم موجود مسبقاً')}), 400
        
        new_user = User(
            username=username,
            password=generate_password_hash(password)
        )
        db.session.add(new_user)
        db.session.commit()
        
        # إنشاء إشعار للمدير
        create_notification(
            session['user'], 
            f'تمت إضافة مستخدم جديد: {username}'
        )
        
        return jsonify({'success': True, 'message': translate('تمت إضافة المستخدم بنجاح')})
    
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في إضافة مستخدم: %s", type(e).__name__)
        return jsonify({'success': False, 'message': translate('حدث خطأ أثناء الإضافة')}), 500

@app.route('/update_user/<int:user_id>', methods=['POST'])
def update_user(user_id):
    if 'user' not in session or not current_user_is_admin():
        return jsonify({'success': False, 'message': translate('غير مصرح')}), 403
    
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': translate('المستخدم غير موجود')}), 404
        
        new_password = request.form.get('password', '')
        new_role = request.form.get('role', user.role)
        if new_role not in {'user', 'manager', 'admin'}:
            return jsonify({'success': False, 'message': translate('دور غير صالح')}), 400
        if not new_password and new_role == user.role and request.form.get("is_active") not in ("0", "1"):
            return jsonify({'success': False, 'message': translate('يرجى إدخال كلمة مرور')}), 400
        if user.role == 'admin' and new_role != 'admin' and (
            user.username == session['user'] or User.query.filter_by(role='admin').count() <= 1
        ):
            return jsonify({'success': False, 'message': translate('لا يمكن تخفيض دور حسابك أو آخر مدير عام')}), 400

        active_value = request.form.get("is_active")
        security = user_security(user)
        if active_value in ("0", "1"):
            wants_active = active_value == "1"
            if not wants_active and (user.username == session['user'] or (
                    user.role == 'admin' and User.query.filter_by(role='admin').count() <= 1)):
                return jsonify({'success': False, 'message': translate('لا يمكن تعطيل حسابك أو آخر مدير عام')}), 400
            if security.is_active != wants_active:
                security.is_active = wants_active
                end_user_sessions(user)
        if new_password:
            user.password = generate_password_hash(new_password)
            end_user_sessions(user)
        if new_role != user.role:
            end_user_sessions(user)
        user.role = new_role
        db.session.commit()
        
        # إنشاء إشعار للمدير
        create_notification(
            session['user'], 
            f'تم تحديث بيانات المستخدم: {user.username}'
        )
        
        return jsonify({'success': True, 'message': translate('تم تحديث بيانات المستخدم بنجاح')})
    
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في تحديث مستخدم: %s", type(e).__name__)
        return jsonify({'success': False, 'message': translate('حدث خطأ أثناء التحديث')}), 500

@app.route('/delete_user/<int:user_id>', methods=['POST'])
def delete_user(user_id):
    if 'user' not in session or not current_user_is_admin():
        return jsonify({'success': False, 'message': translate('غير مصرح')}), 403
    
    try:
        user = User.query.get(user_id)
        if not user:
            return jsonify({'success': False, 'message': translate('المستخدم غير موجود')}), 404
        
        if user.username == session['user'] or (
            user.role == 'admin' and User.query.filter_by(role='admin').count() <= 1
        ):
            return jsonify({'success': False, 'message': translate('لا يمكن حذف حسابك أو آخر مدير عام')}), 400
        
        Notification.query.filter_by(user_id=user.id).delete()
        db.session.delete(user)
        db.session.commit()
        
        # إنشاء إشعار للمدير
        create_notification(
            session['user'], 
            f'تم حذف المستخدم: {user.username}'
        )
        
        return jsonify({'success': True, 'message': translate('تم حذف المستخدم بنجاح')})
    
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في حذف مستخدم: %s", type(e).__name__)
        return jsonify({'success': False, 'message': translate('حدث خطأ أثناء الحذف')}), 500

# مسار إضافة/تعديل مصروف
@app.route('/save_expense', methods=['POST'])
def save_expense():
    if 'user' not in session or not current_user_is_admin():
        return jsonify({'success': False, 'message': translate('غير مصرح')}), 403
    
    try:
        expense_id = request.form.get('expense_id')
        if expense_id:  # تعديل مصروف موجود
            expense = Expense.query.get(expense_id)
            if not expense:
                return jsonify({'success': False, 'message': translate('المصروف غير موجود')}), 404
        else:  # إضافة جديد
            expense = Expense()
        
        # تحديث البيانات
        try:
            amount = money_input(request.form.get('amount'))
        except ValueError:
            amount = 0
        if amount <= 0:
            return jsonify({'success': False, 'message': translate('المبلغ يجب أن يكون أكبر من صفر')}), 400
        expense.date = request.form['date']
        expense.amount = amount
        expense.description = request.form['description']
        expense.paid_by = session['user']
        
        if not expense_id:
            db.session.add(expense)
        db.session.commit()
        
        # إنشاء إشعار للمدير
        create_notification(
            session['user'], 
            f'تمت إضافة مصروف جديد: {expense.description} بقيمة {expense.amount} روبل'
        )
        
        return jsonify({'success': True, 'message': translate('تم حفظ المصروف بنجاح')})
    
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في حفظ المصروف: %s", type(e).__name__)
        return jsonify({'success': False, 'message': translate('حدث خطأ أثناء الحفظ')}), 500

# مسار الحصول على بيانات مصروف
@app.route('/get_expense/<int:expense_id>', methods=['GET'])
def get_expense(expense_id):
    if 'user' not in session or not current_user_is_admin():
        return jsonify({'success': False, 'message': translate('غير مصرح')}), 403
    
    expense = Expense.query.get(expense_id)
    if not expense:
        return jsonify({'success': False, 'message': translate('المصروف غير موجود')}), 404
    
    return jsonify({
        'success': True,
        'expense': {
            'id': expense.id,
            'date': expense.date,
            'amount': expense.amount,
            'description': expense.description
        }
    })

# مسار حذف مصروف
@app.route('/delete_expense/<int:expense_id>', methods=['POST'])
def delete_expense(expense_id):
    if 'user' not in session or not current_user_is_admin():
        flash('ليس لديك صلاحية لهذا الإجراء', 'danger')
        return redirect(url_for('review_transactions'))
    
    try:
        expense = Expense.query.get(expense_id)
        if expense:
            db.session.delete(expense)
            db.session.commit()
            
            # إنشاء إشعار للمدير
            create_notification(
                session['user'], 
                f'تم حذف المصروف: {expense.description}'
            )
            
            flash('تم حذف المصروف بنجاح', 'success')
        else:
            flash('المصروف غير موجود', 'danger')
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في حذف مصروف: %s", type(e).__name__)
        flash('حدث خطأ أثناء حذف المصروف', 'danger')
    
    return redirect(url_for('review_transactions'))

@app.route('/mark_notification_read/<int:notification_id>', methods=['POST'])
def mark_notification_read(notification_id):
    if 'user' not in session:
        return jsonify({'success': False, 'message': translate('يجب تسجيل الدخول')}), 401
    
    notification = Notification.query.get(notification_id)
    if not notification:
        return jsonify({'success': False, 'message': translate('الإشعار غير موجود')}), 404
    
    # التحقق من أن المستخدم الحالي هو صاحب الإشعار
    user = User.query.filter_by(username=session['user']).first()
    if not user or notification.user_id != user.id:
        return jsonify({'success': False, 'message': translate('غير مصرح')}), 403
    
    notification.is_read = True
    db.session.commit()
    
    return jsonify({'success': True})

@app.route('/notifications')
def notifications():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    user = User.query.filter_by(username=session['user']).first()
    if not user:
        flash('المستخدم غير موجود', 'danger')
        return redirect(url_for('login'))
    
    # جلب جميع الإشعارات
    all_notifications = Notification.query.filter_by(user_id=user.id).order_by(Notification.timestamp.desc()).all()
    
    return render_template('notifications.html', 
                          all_notifications=all_notifications,
                          user=session['user'])
@app.route('/employee/requests')
def employee_requests():
    if 'user' not in session:
        return redirect(url_for('login'))
    
    requests = ServiceRequest.query.options(selectinload(ServiceRequest.customer), selectinload(ServiceRequest.location), selectinload(ServiceRequest.workflow)).filter(
        ServiceRequest.status.notin_(["ملغي", COMPLETE]),
        ServiceRequest.service_type.in_(tuple(SERVICES_BY_NAME)),
    ).order_by(ServiceRequest.request_date.desc()).all()
    
    return render_order_board(
        "employee_requests.html", requests, {
            "new": ("جديد", {"جديد"}),
            "waiting": ("بانتظار العميل", {QUOTE, PAYMENT}),
            "production": ("قيد التنفيذ", {PRODUCTION, "قيد المعالجة"}),
            "delivery": ("جاهز للتسليم", {READY, SHIPPED}),
        },
    )

@app.route('/view_request/<int:request_id>')
def view_request(request_id):
    if 'user' not in session and not active_customer_id():
        return redirect(url_for('index'))
    
    request = ServiceRequest.query.get_or_404(request_id)
    
    # التحقق من الصلاحية
    if 'user' not in session and request.customer_id != active_customer_id():
        flash('ليس لديك صلاحية لعرض هذا الطلب', 'danger')
        return redirect(url_for('customer_dashboard'))
    
    checkout_token = None
    if (app.config["PAYMENT_GATEWAY"].configured
            and active_customer_id() == request.customer_id
            and request.transaction
            and can_pay_order(request)
            and payment_amount(request.transaction.remaining_amount)):
        checkout_token = session.setdefault("checkout_csrf", secrets.token_hex(32))
    return render_template('view_request.html', request=request, checkout_token=checkout_token)

@app.route('/create_transaction_from_request/<int:request_id>')
def create_transaction_from_request(request_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    # جلب طلب الخدمة
    service_request = ServiceRequest.query.get_or_404(request_id)
    if service_request.service_type not in SERVICES_BY_NAME:
        abort(404)
    
    # جلب بيانات العميل المرتبط بالطلب
    customer = Customer.query.get(service_request.customer_id)
    
    # جلب الملفات المرفقة بالطلب
    files = RequestFile.query.filter_by(request_id=request_id).all()
    
    return render_template('create_transaction.html', 
                           request=service_request,
                           customer=customer,
                           files=files,
                           services=staff_service_choices())

@app.route('/save_transaction_from_request/<int:request_id>', methods=['POST'])
def save_transaction_from_request(request_id):
    if 'user' not in session:
        return redirect(url_for('login'))
    
    try:
        lock_checkout_changes(db)
        # جلب طلب الخدمة الأصلي
        service_request = ServiceRequest.query.get_or_404(request_id)
        if service_request.service_type not in SERVICES_BY_NAME:
            abort(404)
        if service_request.workflow:
            verify_order_csrf()
        if service_request.transaction_id is not None:
            return redirect(url_for("view_request", request_id=request_id))
        total = payment_amount(request.form.get("total"))
        if total is None:
            flash("السعر الإجمالي يجب أن يكون أكبر من صفر", "warning")
            return redirect(url_for("create_transaction_from_request", request_id=request_id))
        customer = Customer.query.get(service_request.customer_id)
        
        payment_timing = request.form.get("payment_timing", "before")
        if payment_timing not in {"before", "after"}:
            abort(400)
        if service_request.workflow:
            if service_request.details is None:
                service_request.details = RequestDetails()
            service_request.details.payment_after_work = payment_timing == "after"

        delivery_date = request.form.get("delivery_date", "").strip()
        if delivery_date and to_date_filter(delivery_date) is None:
            abort(400)

        # إنشاء المعاملة الجديدة
        transaction = Transaction(
            date=datetime.now().strftime('%Y-%m-%d'),
            time=datetime.now().strftime('%H:%M'),
            user=session['user'],
            client_name=service_request.workflow.contact_name if service_request.workflow else customer.name,
            phone=service_request.workflow.contact_phone if service_request.workflow else customer.phone,
            office_location=request.form['office_location'],
            services=json.dumps([{
                "name": service_request.service_type,
                "price": float(total),
                "status": "قيد التنفيذ"
            }], ensure_ascii=False),
            total=float(total),
            delivery_date=delivery_date or None,
            payment_status='لاحقاً',  # تذهب للديون تلقائياً
            payment_method='كاش',
            paid_amount=0.0,
            remaining_amount=float(total),
            status='قيد التنفيذ',
            notes=service_request.description or '',
            is_pending=service_request.workflow is None
        )
        db.session.add(transaction)
        db.session.flush()  # للحصول على ID
        
        # نسخ الملفات الأصلية من الطلب إلى المعاملة
        files = RequestFile.query.filter_by(request_id=request_id).all()
        for file in files:
            # بناء المسار الكامل للملف الأصلي
            src_path = upload_path(file.file_path)
            
            if os.path.exists(src_path):
                # اسم الملف فقط
                filename = os.path.basename(file.file_path)
                
                # إنشاء مجلد الوجهة إذا لم يكن موجوداً
                dest_folder = os.path.join(app.config['UPLOAD_FOLDER'], str(transaction.id))
                os.makedirs(dest_folder, exist_ok=True)
                
                # المسار الجديد للملف
                dest_path = os.path.join(dest_folder, filename)
                
                # نسخ الملف
                shutil.copy2(src_path, dest_path)
                
                # إنشاء سجل الملف الجديد
                new_file_path = os.path.join('transaction_files', str(transaction.id), filename).replace('\\', '/')
                file_record = TransactionFile(
                    transaction_id=transaction.id,
                    file_path=new_file_path,
                    file_type=file.file_type
                )
                db.session.add(file_record)
        
        # حفظ الملفات الجديدة المرفقة
        for file in uploads_from_request('document_files'):
            relative_path, file_type, _display = store_upload(file, str(transaction.id))
            db.session.add(TransactionFile(transaction_id=transaction.id, file_path=relative_path, file_type=file_type))
        
        # تحديث حالة الطلب الأصلي
        service_request.status = QUOTE if service_request.workflow else COMPLETE
        service_request.transaction_id = transaction.id
        db.session.commit()
        
        flash('أُرسل عرض السعر للعميل' if service_request.workflow else 'تم إنشاء المعاملة بنجاح وإضافة الطلب إلى ديون العميل', 'success')
        return redirect(url_for('employee_requests'))
    
    except HTTPException:
        raise
    except Exception as e:
        db.session.rollback()
        logging.error("خطأ في إنشاء المعاملة: %s", type(e).__name__)
        flash('حدث خطأ أثناء إنشاء المعاملة', 'danger')
        return redirect(url_for('create_transaction_from_request', request_id=request_id))

def accept_quote_for_customer(request_id, seen_total):
    """Customer accepts the quote they saw (website and mobile API). Returns None when the price has changed since."""
    lock_checkout_changes(db)
    order = db.get_or_404(ServiceRequest, request_id)
    if order.service_type not in SERVICES_BY_NAME:
        abort(404)
    if order.customer_id != active_customer_id():
        abort(404)
    if order.status != QUOTE or not order.workflow or not order.transaction:
        abort(409)
    try:
        if money_input(seen_total) != float(order.transaction.total):
            return None
    except (TypeError, ValueError):
        return None
    order.workflow.accepted_at = datetime.utcnow()
    record_quote_version(order, accepted=True)
    after_work = order.details and order.details.payment_after_work
    order.status = PRODUCTION if after_work else PAYMENT
    order.transaction.is_pending = not after_work
    db.session.commit()
    return order


@app.post("/requests/<int:request_id>/accept-quote")
def accept_quote(request_id):
    verify_order_csrf()
    if accept_quote_for_customer(request_id, request.form.get("seen_total")) is None:
        flash("تغيّر السعر. راجع العرض الجديد قبل قبوله.", "warning")
    return redirect(url_for("view_request", request_id=request_id), code=303)


def record_quote_version(order, accepted=False, by=""):
    """Keep the history of quotes; on acceptance flag the version the customer saw."""
    latest = order.quote_versions[-1] if order.quote_versions else None
    total = order.transaction.total if order.transaction else None
    if total is None or total <= 0:
        return
    if latest is None or float(latest.total) != float(total):
        latest = QuoteVersion(request=order, total=total, created_by=by or (order.transaction.user if order.transaction else ""))
        db.session.add(latest)
    if accepted:
        latest.accepted = True


def customer_quote_order(request_id, check_csrf=True):
    if check_csrf:
        verify_order_csrf()
    lock_checkout_changes(db)
    order = db.get_or_404(ServiceRequest, request_id)
    if order.customer_id != active_customer_id():
        abort(404)
    if order.status != QUOTE or not order.transaction:
        abort(409)
    return order


def reject_quote_for_customer(order):
    record_quote_version(order)
    order.__dict__["_trace_note"] = "rejected"
    order.status = CANCELLED
    order.transaction.is_pending = False
    order.transaction.remaining_amount = 0.0
    order.transaction.status = "ملغية"
    db.session.commit()


def change_quote_for_customer(order, comment):
    record_quote_version(order)
    order.description = ((order.description or "") + "\n\n" + translate("طلب تعديل العرض") + ": " + comment)[:5000]
    order.__dict__["_trace_note"] = comment
    order.status = CHANGE_REQUESTED
    db.session.commit()


@app.post("/requests/<int:request_id>/reject-quote")
@limiter.limit("20 per hour")
def reject_quote(request_id):
    reject_quote_for_customer(customer_quote_order(request_id))
    flash("تم رفض عرض السعر وإلغاء الطلب", "info")
    return redirect(url_for("view_request", request_id=request_id), code=303)


@app.post("/requests/<int:request_id>/request-change")
@limiter.limit("20 per hour")
def request_quote_change(request_id):
    order = customer_quote_order(request_id)
    comment = request.form.get("comment", "").strip()
    if not 3 <= len(comment) <= 500:
        flash("اكتب ما تريد تعديله في العرض", "danger")
        return redirect(url_for("view_request", request_id=request_id), code=303)
    change_quote_for_customer(order, comment)
    flash("أرسلنا طلب التعديل إلى المدير", "success")
    return redirect(url_for("view_request", request_id=request_id), code=303)


@app.post("/requests/<int:request_id>/revise-quote")
def revise_quote(request_id):
    if "user" not in session:
        return redirect(url_for("login"))
    verify_order_csrf()
    lock_checkout_changes(db)
    order = db.get_or_404(ServiceRequest, request_id)
    if order.status != CHANGE_REQUESTED or not order.transaction:
        abort(409)
    total = payment_amount(request.form.get("total"))
    if total is None:
        flash("السعر الإجمالي يجب أن يكون أكبر من صفر", "warning")
        return redirect(url_for("view_request", request_id=request_id), code=303)
    order.transaction.total = float(total)
    order.transaction.remaining_amount = float(total) - (order.transaction.paid_amount or 0)
    record_quote_version(order, by=session["user"])
    order.status = QUOTE
    db.session.commit()
    flash("أُرسل العرض المعدّل إلى العميل", "success")
    return redirect(url_for("view_request", request_id=request_id), code=303)


@app.template_filter("ru_service")
def russian_service_name(name):
    load_catalog()
    return OVERLAY["ru"].get(name) or TRANSLATIONS.get("ru", {}).get(name, name)


def customer_company():
    customer_id = session.get("customer_id")
    link = db.session.get(CompanyMember, customer_id) if customer_id else None
    return link.company if link else None


@app.get("/account/invoices")
def account_invoices():
    company = customer_company()
    if company is None:
        abort(404)
    return render_template("account_invoices.html", company=company)


@app.get("/account/invoices/<int:invoice_id>")
def account_invoice(invoice_id):
    company = customer_company()
    invoice = db.session.get(Invoice, invoice_id)
    if company is None or invoice is None or invoice.company_id != company.id:
        abort(404)
    return render_template("invoice_print.html", invoice=invoice, document=request.args.get("doc", "invoice"),
                           settings=site_settings(), back=url_for("account_invoices"))


@app.post("/requests/<int:request_id>/work-stage")
def set_work_stage(request_id):
    if "user" not in session:
        return redirect(url_for("login"))
    verify_order_csrf()
    order = db.get_or_404(ServiceRequest, request_id)
    stage = request.form.get("stage", "")
    if stage not in WORK_STAGES:
        abort(400)
    if order.status != PRODUCTION:
        abort(409)
    record = order.work_stage or RequestWorkStage(request=order, stage=stage)
    record.stage = stage
    db.session.add(record)
    actor_type, actor = current_actor()
    db.session.add(OrderEvent(request=order, actor_type=actor_type, actor=actor, note=f"stage:{stage}"))
    db.session.commit()
    return redirect(url_for("view_request", request_id=request_id), code=303)


@app.get("/requests/<int:request_id>/result")
def order_result(request_id):
    order = db.get_or_404(ServiceRequest, request_id)
    if not session.get("user") and order.customer_id != active_customer_id():
        abort(404)
    if (order.status not in {READY, SHIPPED, COMPLETE}
            or not order.details or not order.details.result_path):
        abort(404)
    return serve_office_attachment(
        order.details.result_path, download_name=order.details.result_name,
    )


@app.post("/employee/requests/<int:request_id>/advance")
def advance_order(request_id):
    if not session.get("user"):
        abort(404)
    if request.content_length and request.content_length > 16 * 1024 * 1024:
        abort(413)
    verify_order_csrf()
    lock_checkout_changes(db)
    order = db.get_or_404(ServiceRequest, request_id)
    if order.service_type not in SERVICES_BY_NAME:
        abort(404)
    if not order.transaction or not order.workflow:
        abort(409)

    details = order.details
    if details is None:
        details = order.details = RequestDetails()
    if order.status == PRODUCTION:
        if order.transaction.remaining_amount > 0 and not details.payment_after_work:
            abort(409)
        if order.workflow.delivery == "digital":
            result = request.files.get("result_file")
            try:
                if not result or not result.filename:
                    raise UploadRejected("missing")
                details.result_path, _kind, details.result_name = store_upload(result, "results", str(order.id))
            except UploadRejected:
                flash("أرفق الملف النهائي أولًا", "warning")
                return redirect(url_for("view_request", request_id=request_id), code=303)
        details.prepared_at = datetime.utcnow()
        order.transaction.is_pending = order.transaction.remaining_amount > 0
        order.status = PAYMENT if order.transaction.is_pending else READY
    elif order.status == READY and order.workflow.delivery in {"courier", "mail"}:
        tracking = request.form.get("tracking_number", "").strip()
        if not tracking or len(tracking) > 80:
            flash("أدخل رقم تتبع الشحنة", "warning")
            return redirect(url_for("view_request", request_id=request_id), code=303)
        details.tracking_number = tracking
        order.status = SHIPPED
    elif order.status in {READY, SHIPPED} and not order.transaction.is_pending:
        order.status = COMPLETE
        order.transaction.status = "تم الإنجاز"
    else:
        abort(409)
    db.session.commit()
    return redirect(url_for("view_request", request_id=request_id), code=303)


# وظيفة مساعدة لإنشاء إشعار للعميل
def create_notification_for_customer(customer_id, message, link=None):
    """إنشاء إشعار جديد للعميل"""
    # في هذا المثال، سنقوم بإرسال بريد إلكتروني أو رسالة نصية للعميل
    # يمكن تطويرها لاستخدام نظام الإشعارات الداخلي
    pass

@app.cli.command("init-db")
def init_db():
    db.create_all()


@app.cli.command("create-user")
@click.argument("username")
@click.option("--role", type=click.Choice(["user", "manager", "admin"]), default="user")
@click.password_option()
def create_user(username, role, password):
    if User.query.filter_by(username=username).first():
        raise click.ClickException("Username already exists.")
    db.session.add(User(username=username, password=generate_password_hash(password), role=role))
    db.session.commit()


def record_refund(transaction_id, amount):
    """Refund confirmed by the payment provider: visible in the order trace and alerted to staff."""
    order = ServiceRequest.query.filter_by(transaction_id=transaction_id).first()
    if order is None:
        return
    note = f"refund:{amount}"
    if OrderEvent.query.filter_by(request_id=order.id, note=note).first():
        return
    db.session.add(OrderEvent(request=order, actor_type="system", actor="ЮKassa", note=note))
    for (user_id,) in db.session.query(User.id).all():
        db.session.add(StaffAlert(user_id=user_id, request=order, kind="refund"))


app.config["PAYMENT_REFUND_HOOK"] = record_refund


@app.cli.command("reconcile-payments")
def reconcile_payments_command():
    """Finish or expire stuck online payments and re-check pending ones."""
    click.echo(f"updated {app.extensions['reconcile_payments']()}")


@app.cli.command("seed-demo")
def seed_demo_command():
    """Load fictitious demo data (portfolio/demo environments only)."""
    import sys
    sys.path.insert(0, os.path.dirname(BASE_DIR))
    from scripts.demo_data import seed_demo
    if Customer.query.filter_by(phone="+1 202 555 0143").first():
        click.echo("demo data already present")
        return
    password = generate_password_hash("portfolio-local")
    db.session.add_all([
        Customer(name="Клиент демо", phone="+1 202 555 0143", email="customer@example.org", password=password),
        User(username="office-admin", role="admin", password=password),
    ])
    db.session.commit()
    seed_demo(globals() | {"generate_password_hash": generate_password_hash})
    click.echo("demo data loaded")


@app.cli.command("seed-loadtest")
@click.option("--customers", default=200, show_default=True)
def seed_loadtest_command(customers):
    """Fictitious customers for a capacity test (password from LOADTEST_PASSWORD). Never on production data."""
    import sys
    sys.path.insert(0, os.path.dirname(BASE_DIR))
    from scripts.loadtest_data import seed_loadtest
    password = os.environ.get("LOADTEST_PASSWORD", "")
    if len(password) < 12:
        raise click.ClickException("set LOADTEST_PASSWORD (12+ characters)")
    use_db_identity("system")
    created = seed_loadtest(globals() | {"generate_password_hash": generate_password_hash}, password, customers)
    click.echo(f"load-test customers created: {created}")


@app.cli.command("send-notifications")
@click.option("--loop", is_flag=True, help="Keep running and poll the outbox every 30 seconds.")
def send_notifications(loop):
    """Send pending customer emails/SMS (test mode when no SMTP/SMS settings)."""
    rounds = 0
    while True:
        use_db_identity("system")
        sent = notify.process_outbox(db, CustomerMessage, ServiceRequest)
        click.echo(f"processed {sent}")
        try:
            record_worker_heartbeat()
        except Exception as error:
            db.session.rollback()
            logging.error("worker heartbeat failed: %s", type(error).__name__)
        if not loop:
            break
        try:
            app.extensions["assistant_index"]()   # new and changed services only; does nothing without a model server
        except Exception as error:
            db.session.rollback()
            logging.warning("assistant index not updated: %s", type(error).__name__)
        rounds += 1
        if rounds % 20 == 0:  # every ~10 minutes: payment reconciliation safety net
            try:
                app.extensions["reconcile_payments"]()
            except Exception as error:
                db.session.rollback()
                logging.error("payment reconciliation failed: %s", type(error).__name__)
        time.sleep(30)


@app.get("/healthz/worker")
def worker_health():
    """Internal probe: the background worker is alive and the customer outbox is moving."""
    if request.headers.get("X-Forwarded-For") or request.headers.get("X-Real-IP"):
        abort(404)   # not reachable through nginx
    use_db_identity("system")
    now = datetime.utcnow()
    beat = db.session.get(WorkerHeartbeat, "notifications")
    oldest = db.session.execute(db.select(db.func.min(CustomerMessage.created_at)).where(
        CustomerMessage.status == "pending", CustomerMessage.next_attempt_at <= now)).scalar()
    beat_age = (now - beat.beat_at).total_seconds() if beat else None
    backlog_age = (now - oldest).total_seconds() if oldest else 0
    healthy = beat_age is not None and beat_age < WORKER_STALE_SECONDS and backlog_age < OUTBOX_LATE_SECONDS
    body = {"status": "ok" if healthy else "stale", "heartbeat_age": beat_age, "backlog_age": backlog_age}
    return body, (200 if healthy else 503)


PRIVATE_PREFIXES = ("/admin", "/staff", "/employee", "/security", "/api/", "/customer_dashboard", "/view_request",
                    "/requests/", "/account", "/manage_", "/review_transactions", "/reset-password", "/forgot-password",
                    "/login", "/customer_login", "/customer_register", "/new_service_request", "/main", "/notifications")


def public_base_url():
    # absolute links only from configuration, never from the request Host header
    return (os.environ.get("OFFICE_PUBLIC_URL") or request.url_root).rstrip("/")


@app.get("/robots.txt")
def robots_txt():
    lines = ["User-agent: *"] + [f"Disallow: {prefix}" for prefix in PRIVATE_PREFIXES]
    lines += ["", f"Sitemap: {public_base_url()}/sitemap.xml", ""]
    return app.response_class("\n".join(lines), mimetype="text/plain")


@app.get("/sitemap.xml")
def sitemap_xml():
    """Public pages only: services, cities, articles and the information pages."""
    base = public_base_url()
    paths = [url_for(endpoint) for endpoint in (
        "index", "services_catalog", "price_list", "payment_delivery", "about_page", "business_page",
        "news_list", "faq_page", "contacts", "privacy_policy") if endpoint in app.view_functions]
    paths += [url_for("service_details", slug=slug) for slug in PUBLIC_SERVICES]
    paths += [url_for("city_details", slug=slug) for slug in CITIES]
    seed_content()
    paths += [url_for("news_article", slug=row.slug) for row in Article.query.filter_by(is_published=True).all()]
    body = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    body += [f"  <url><loc>{escape(base + path)}</loc></url>" for path in dict.fromkeys(paths)]
    body.append("</urlset>")
    return app.response_class("\n".join(body) + "\n", mimetype="application/xml")


@app.get("/healthz/spend")
def spend_health():
    """Internal probe for the spend alert: 503 once today's paid SMS reach 80 % of the daily cap."""
    if request.headers.get("X-Forwarded-For") or request.headers.get("X-Real-IP"):
        abort(404)
    use_db_identity("system")
    sent, limit = notify.sms_sent_today(CustomerMessage), notify.sms_daily_limit()
    healthy = sent < 0.8 * limit
    return {"status": "ok" if healthy else "near_limit", "sms_today": sent, "sms_daily_limit": limit}, (200 if healthy else 503)


@app.get("/healthz")
def health():
    try:
        db.session.execute(db.select(Customer.id).limit(1))
    except Exception:
        app.logger.exception("Database health check failed")
        return {"status": "unavailable"}, 503
    return {"status": "ok"}


if __package__:
    from .admin_panel import register_admin
    from .staff_panel import register_staff
    from .twofactor import register_twofactor
    from .account_recovery import register_recovery
    from .api import register_api
    from .assistant import register_assistant
else:
    from admin_panel import register_admin
    from staff_panel import register_staff
    from twofactor import register_twofactor
    from account_recovery import register_recovery
    from api import register_api
    from assistant import register_assistant
register_admin(app, globals())
register_staff(app, globals())
TWOFACTOR.update(register_twofactor(app, globals()))
register_recovery(app, globals())
register_api(app, globals())
register_assistant(app, globals())


if __name__ == "__main__":
    with app.app_context():
        init_db()
    app.run(host="127.0.0.1", port=5000)
