"""Public order identity, participant permissions and fulfilment states."""

from secrets import compare_digest, token_hex

from flask import abort, g, has_request_context, request, session


if __package__:
    from .catalog import SERVICES_BY_NAME
else:
    from catalog import SERVICES_BY_NAME


REVIEW = "جديد"
QUOTE = "بانتظار موافقة العميل"
PAYMENT = "بانتظار الدفع"
PRODUCTION = "قيد التنفيذ"
READY = "جاهز للتسليم"
SHIPPED = "تم الشحن"
COMPLETE = "مكتمل"
CHANGE_REQUESTED = "طلب العميل تعديل العرض"
CANCELLED = "ملغي"

DELIVERY_OPTIONS = {
    "pickup": "استلام من المكتب",
    "courier": "توصيل عبر مندوب",
    "mail": "إرسال بالبريد",
    "digital": "نسخة إلكترونية",
}


CONTACT_METHODS = {"phone": "مكالمة هاتفية", "whatsapp": "واتساب", "telegram": "تلغرام", "email": "البريد الإلكتروني"}


def active_customer_id():
    # a mobile-app request is identified by its bearer token (api.py sets g.api_customer_id), never by cookies
    if has_request_context() and g.get("api_request"):
        return g.get("api_customer_id")
    return session.get("customer_id") or session.get("guest_customer_id")


def order_csrf_token():
    return session.setdefault("order_csrf", token_hex(32))


def verify_order_csrf():
    token = session.get("order_csrf")
    if not token or not compare_digest(token, request.form.get("order_csrf", "")):
        abort(400)


def status_after_payment(order):
    return READY if order.details and order.details.prepared_at else PRODUCTION


def can_pay_order(service_request):
    return service_request.service_type in SERVICES_BY_NAME and (
        service_request.workflow is None or (
            service_request.workflow.accepted_at is not None
            and service_request.status == PAYMENT
        )
    )
