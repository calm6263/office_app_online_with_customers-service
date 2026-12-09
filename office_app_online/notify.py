"""Customer notifications: outbox written with the status change, sent later by a worker (email + SMS)."""

import json
import logging
import os
import smtplib
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from email.message import EmailMessage

log = logging.getLogger("office.notify")
MAX_ATTEMPTS = 5
SMS_PER_NUMBER_PER_HOUR = 5


def sms_daily_limit():
    """Paid messages: a hard cap per UTC day so a bug or abuse cannot drain the provider balance."""
    return int(os.environ.get("OFFICE_SMS_DAILY_LIMIT", "200"))


def sms_sent_today(CustomerMessage, now=None):
    now = now or datetime.utcnow()
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return CustomerMessage.query.filter(
        CustomerMessage.channel == "sms", CustomerMessage.status.in_(("sent", "test")),
        CustomerMessage.sent_at >= midnight,
    ).count()

TEXTS = {
    "quote": "Глагол: расчёт по заявке № {id} готов — {total} ₽. Подтвердите его в личном кабинете.",
    "payment": "Глагол: заявка № {id} ожидает оплаты {remaining} ₽. Реквизиты и QR-код — в личном кабинете.",
    "ready": "Глагол: заявка № {id} готова.",
    "shipped": "Глагол: заявка № {id} отправлена. Трек-номер: {tracking}.",
    "complete": "Глагол: заявка № {id} выполнена. Спасибо, что выбрали нас!",
}


def render(message, order):
    transaction = order.transaction
    text = TEXTS[message.kind].format(
        id=order.id, total=f"{(transaction.total if transaction else 0):,.0f}".replace(",", " "),
        remaining=f"{(transaction.remaining_amount if transaction else 0):,.0f}".replace(",", " "),
        tracking=(order.details.tracking_number if order.details else "") or "—",
    )
    public_url = os.environ.get("OFFICE_PUBLIC_URL", "").rstrip("/")
    if message.channel == "email" and public_url:
        text += f"\n\n{public_url}/view_request/{order.id}"
    return text


def send_email(address, text, subject=None):
    host = os.environ.get("OFFICE_SMTP_HOST")
    if not host:
        return "test"
    mail = EmailMessage()
    mail["From"] = os.environ.get("OFFICE_SMTP_FROM", "no-reply@localhost")
    mail["To"] = address
    mail["Subject"] = subject or (text.split(":", 1)[0] + ": " + "статус заявки")
    mail.set_content(text)
    port = int(os.environ.get("OFFICE_SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=10) as smtp:
        # STARTTLS is always used except for a local test mailbox explicitly marked as such
        if os.environ.get("OFFICE_SMTP_STARTTLS", "1") != "0":
            smtp.starttls()
        if os.environ.get("OFFICE_SMTP_USER"):
            smtp.login(os.environ["OFFICE_SMTP_USER"], os.environ.get("OFFICE_SMTP_PASSWORD", ""))
        smtp.send_message(mail)
    return "sent"


def send_sms(phone, text):
    api_key = os.environ.get("OFFICE_SMS_API_KEY")
    if not api_key:
        return "test"
    query = urllib.parse.urlencode({"api_id": api_key, "to": phone.lstrip("+"), "msg": text, "json": 1})
    with urllib.request.urlopen(f"https://sms.ru/sms/send?{query}", timeout=10) as response:  # nosec B310 - fixed https://sms.ru URL
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("status") != "OK":
        raise RuntimeError(f"provider status {payload.get('status_code')}")
    return "sent"


def process_outbox(db, CustomerMessage, ServiceRequest, limit=50, now=None):
    now = now or datetime.utcnow()
    pending = CustomerMessage.query.filter(
        CustomerMessage.status == "pending", CustomerMessage.next_attempt_at <= now,
    ).order_by(CustomerMessage.id).limit(limit).all()
    done = 0
    for message in pending:
        order = db.session.get(ServiceRequest, message.request_id)
        if order is None:
            message.status = "skipped"
            continue
        if message.channel == "sms" and sms_sent_today(CustomerMessage, now) >= sms_daily_limit():
            message.status = "skipped"
            message.error = "daily cap"
            log.warning("SMS daily cap reached, message %s skipped", message.id)
            continue
        if message.channel == "sms":
            recent = CustomerMessage.query.filter(
                CustomerMessage.channel == "sms", CustomerMessage.address == message.address,
                CustomerMessage.status.in_(("sent", "test")), CustomerMessage.sent_at >= now - timedelta(hours=1),
            ).count()
            if recent >= SMS_PER_NUMBER_PER_HOUR:
                message.status = "skipped"
                message.error = "rate limit"
                continue
        try:
            text = render(message, order)
            sender = send_email if message.channel == "email" else send_sms
            message.status = sender(message.address, text)
            message.body = text
            message.sent_at = now
            done += 1
        except Exception as error:  # network/provider failure: retry later, never break the loop
            message.attempts += 1
            message.error = type(error).__name__
            if message.attempts >= MAX_ATTEMPTS:
                message.status = "failed"
            else:
                message.next_attempt_at = now + timedelta(minutes=2 ** message.attempts)
            log.warning("notification %s failed: %s", message.id, type(error).__name__)
        # saved right after each attempt: a crash mid-batch must not send the same message twice
        db.session.commit()
    db.session.commit()
    return done
