"""Staff workspace: tablet order board with sound alerts, today's tasks, assignment and quote estimate."""

from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, session, url_for
from sqlalchemy import func
from sqlalchemy.orm import joinedload

if __package__:
    from .crm import register_crm
else:
    from crm import register_crm

URGENCY_DISCOUNT_COUNT = 5


def register_staff(app, ns):
    db = ns["db"]
    ServiceRequest, StaffAlert, OrderEvent, User = ns["ServiceRequest"], ns["StaffAlert"], ns["OrderEvent"], ns["User"]
    RequestAssignment = ns["RequestAssignment"]
    verify_order_csrf, translate, pricing = ns["verify_order_csrf"], ns["translate"], ns["pricing"]
    SERVICES_BY_NAME = ns["SERVICES_BY_NAME"]
    columns = [ns["REVIEW"], ns["CHANGE_REQUESTED"], ns["QUOTE"], ns["PAYMENT"], ns["PRODUCTION"], ns["READY"], ns["SHIPPED"]]

    bp = Blueprint("staff", __name__, url_prefix="/staff")

    def current_staff():
        user = ns["current_staff_user"]()
        if user is None:
            abort(403)
        return user

    @bp.before_request
    def require_staff():
        if "user" not in session:
            return redirect(url_for("login"))
        current_staff()

    @bp.context_processor
    def staff_context():
        return {"workspace": "staff"}

    def open_orders(only_mine=False):
        query = ServiceRequest.query.options(
            joinedload(ServiceRequest.customer), joinedload(ServiceRequest.location),
            joinedload(ServiceRequest.options), joinedload(ServiceRequest.assignment).joinedload(RequestAssignment.user),
        ).filter(ServiceRequest.status.in_(columns))
        if only_mine:
            query = query.join(RequestAssignment).filter(RequestAssignment.user_id == current_staff().id)
        return query.order_by(ServiceRequest.request_date).limit(400).all()

    def board_version():
        return db.session.query(func.coalesce(func.max(OrderEvent.id), 0)).scalar()

    @bp.get("/board")
    def board():
        mine = request.args.get("mine") == "1"
        orders = open_orders(mine)
        grouped = {status: [o for o in orders if o.status == status] for status in columns}
        template = "staff/board_columns.html" if request.args.get("fragment") == "1" else "staff/board.html"
        last_alert = db.session.query(func.coalesce(func.max(StaffAlert.id), 0)).filter(
            StaffAlert.user_id == current_staff().id).scalar()
        return render_template(template, grouped=grouped, columns=columns, mine=mine, today=date.today(),
                               version=board_version(), last_alert=last_alert)

    @bp.get("/board.json")
    @ns["limiter"].limit("40 per minute")
    def board_state():
        user = current_staff()
        since = request.args.get("since", 0, type=int)
        alerts = StaffAlert.query.filter(StaffAlert.user_id == user.id, StaffAlert.id > since).order_by(
            StaffAlert.id).limit(20).all()
        unread = StaffAlert.query.filter_by(user_id=user.id, is_read=False).count()
        response = jsonify({
            "version": board_version(), "unread": unread,
            "alerts": [{"id": a.id, "order": a.request_id, "label": translate(a.label)} for a in alerts],
        })
        response.headers["Cache-Control"] = "no-store"
        return response

    @bp.post("/alerts/read")
    def alerts_read():
        verify_order_csrf()
        StaffAlert.query.filter_by(user_id=current_staff().id, is_read=False).update({"is_read": True})
        db.session.commit()
        return ("", 204)

    @bp.get("/tasks")
    def tasks():
        user = current_staff()
        today = date.today()
        orders = open_orders()
        mine = [o for o in orders if o.assignment and o.assignment.user_id == user.id]
        return render_template(
            "staff/tasks.html",
            quotes=[o for o in orders if o.status in (ns["REVIEW"], ns["CHANGE_REQUESTED"])],
            due_today=[o for o in orders if o.assignment and o.assignment.due_on and o.assignment.due_on <= today],
            to_deliver=[o for o in orders if o.status == ns["READY"]],
            mine=mine, today=today, follow_ups=due_follow_ups(),
        )

    @bp.post("/orders/<int:order_id>/assign")
    def assign(order_id):
        verify_order_csrf()
        user = current_staff()
        if user.role not in ("manager", "admin"):
            abort(403)
        order = db.get_or_404(ServiceRequest, order_id)
        assignee_id = request.form.get("user_id", type=int)
        assignee = db.session.get(User, assignee_id) if assignee_id else None
        if assignee_id and assignee is None:
            abort(400)
        due = request.form.get("due_on", "").strip()
        try:
            due_on = datetime.strptime(due, "%Y-%m-%d").date() if due else None
        except ValueError:
            abort(400)
        if due_on and not (date.today() - timedelta(days=1) <= due_on <= date.today() + timedelta(days=365)):
            abort(400)
        assignment = order.assignment or RequestAssignment(request=order)
        assignment.user_id = assignee.id if assignee else None
        assignment.due_on = due_on
        assignment.assigned_by = user.username
        assignment.assigned_at = datetime.utcnow()
        db.session.add(assignment)
        db.session.commit()
        flash(translate("تم الحفظ"), "success")
        return redirect(request.referrer or url_for("view_request", request_id=order.id), code=303)

    due_follow_ups = register_crm(bp, ns, current_staff)

    def estimate_quote(order):
        """Suggested quote from the public price list; staff can change it before sending."""
        service = SERVICES_BY_NAME.get(order.service_type)
        if service is None:
            return None
        options = order.options
        count = options.document_count if options else 1
        lines = []
        if not (options and options.recertify_of):
            lines.append((translate(service.name), service.price, count))
        if service.kind == "notary":
            readiness = (options.readiness if options and options.readiness else "standard")
            lines.append((translate("التوثيق لدى كاتب العدل"), pricing.NOTARY_FEES.get(readiness, 0), count))
        subtotal = sum(price * qty for _, price, qty in lines)
        discount = round(subtotal * 0.1) if service.kind == "notary" and count >= URGENCY_DISCOUNT_COUNT else 0
        return {"lines": lines, "discount": discount, "total": subtotal - discount}

    app.jinja_env.globals["quote_estimate"] = estimate_quote
    app.jinja_env.globals["assignable_staff"] = lambda: User.query.order_by(User.username).all()

    @app.context_processor
    def staff_alert_count():
        if not session.get("user"):
            return {}
        user = ns["current_staff_user"]()
        if user is None:
            return {}
        return {"staff_unread": StaffAlert.query.filter_by(user_id=user.id, is_read=False).count(),
                "staff_role": user.role}

    app.register_blueprint(bp)
