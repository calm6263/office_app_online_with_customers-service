"""Administrator workspace: KPIs, reports, order trace and content management."""

import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, session, url_for
from sqlalchemy import extract, func

MONTHS = range(1, 13)
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,58}$")
OPEN_STATUSES_EXCLUDED = ("مكتمل", "ملغي")


def csv_safe(value):
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def period_bounds(period, today=None):
    today = today or date.today()
    if period == "7d":
        start = today - timedelta(days=6)
    elif period == "month":
        start = today.replace(day=1)
    elif period == "year":
        start = today.replace(month=1, day=1)
    else:
        period, start = "30d", today - timedelta(days=29)
    length = (today - start).days + 1
    return period, start, today, start - timedelta(days=length), start - timedelta(days=1)


def delta(current, previous):
    if not previous:
        return None
    return round((current - previous) * 100 / previous)


def register_admin(app, ns):
    db = ns["db"]
    ServiceRequest, Transaction, Expense = ns["ServiceRequest"], ns["Transaction"], ns["Expense"]
    OrderEvent, AuditLog, User = ns["OrderEvent"], ns["AuditLog"], ns["User"]
    RequestLocation, RequestWorkflow, RequestLanguages = ns["RequestLocation"], ns["RequestWorkflow"], ns["RequestLanguages"]
    ServiceGroup, CatalogService, SiteSetting = ns["ServiceGroup"], ns["CatalogService"], ns["SiteSetting"]
    OfficeLocation, Article, FaqItem = ns["OfficeLocation"], ns["Article"], ns["FaqItem"]
    Company, CompanyMember, Customer = ns["Company"], ns["CompanyMember"], ns["Customer"]
    Invoice, InvoiceLine = ns["Invoice"], ns["InvoiceLine"]
    translate, verify_order_csrf = ns["translate"], ns["verify_order_csrf"]
    current_user_is_admin, bump_catalog_version = ns["current_user_is_admin"], ns["bump_catalog_version"]
    CITIES, PRICE_UNITS = ns["CITIES"], ns["PRICE_UNITS"]
    statuses = [ns["REVIEW"], ns["QUOTE"], ns["PAYMENT"], ns["PRODUCTION"], ns["READY"], ns["SHIPPED"], ns["COMPLETE"]]
    DELIVERY_OPTIONS, language_names = ns["DELIVERY_OPTIONS"], ns["TRANSLATION_LANGUAGES"]

    bp = Blueprint("admin", __name__, url_prefix="/admin")

    @bp.before_request
    def require_admin():
        if "user" not in session:
            return redirect(url_for("login"))
        if not current_user_is_admin():
            abort(403)

    @bp.context_processor
    def admin_context():
        return {"workspace": "admin", "admin_sections": ENTITIES}

    # ---------- money & counts ----------
    def paid_between(start, end):
        return db.session.query(func.coalesce(func.sum(Transaction.paid_amount), 0)).filter(
            Transaction.paid_date >= start.isoformat(), Transaction.paid_date <= end.isoformat(),
            Transaction.status != "ملغية (تم التعديل)").scalar() or 0

    def expenses_between(start, end):
        return db.session.query(func.coalesce(func.sum(Expense.amount), 0)).filter(
            Expense.date >= start.isoformat(), Expense.date <= end.isoformat()).scalar() or 0

    def orders_between(start, end):
        return ServiceRequest.query.filter(
            ServiceRequest.request_date >= datetime.combine(start, datetime.min.time()),
            ServiceRequest.request_date < datetime.combine(end + timedelta(days=1), datetime.min.time()))

    def paid_count_between(start, end):
        return Transaction.query.filter(
            Transaction.paid_date >= start.isoformat(), Transaction.paid_date <= end.isoformat(),
            Transaction.paid_amount > 0).count()

    def kpis(start, end):
        orders = orders_between(start, end)
        total = orders.count()
        converted = orders.filter(ServiceRequest.status.in_(statuses[3:])).count()
        revenue = paid_between(start, end)
        paid_count = paid_count_between(start, end)
        expenses = expenses_between(start, end)
        return {
            "orders": total, "revenue": revenue, "expenses": expenses, "net": revenue - expenses,
            "avg_check": round(revenue / paid_count) if paid_count else 0,
            "conversion": round(converted * 100 / total) if total else 0,
        }

    @bp.get("/")
    def overview():
        period, start, end, prev_start, prev_end = period_bounds(request.args.get("period"))
        now, before = kpis(start, end), kpis(prev_start, prev_end)
        deltas = {key: delta(now[key], before[key]) for key in now}
        outstanding = db.session.query(func.coalesce(func.sum(Transaction.remaining_amount), 0)).filter(
            Transaction.is_pending.is_(True), Transaction.status != "ملغية (تم التعديل)").scalar() or 0
        funnel = dict(db.session.query(ServiceRequest.status, func.count(ServiceRequest.id))
                      .group_by(ServiceRequest.status).all())
        stale_before = datetime.utcnow() - timedelta(days=7)
        stale = ServiceRequest.query.filter(
            ServiceRequest.status.notin_(OPEN_STATUSES_EXCLUDED), ServiceRequest.request_date < stale_before).count()
        waiting_quote = ServiceRequest.query.filter(ServiceRequest.status == statuses[0]).count()

        days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
        revenue_rows = dict(db.session.query(Transaction.paid_date, func.sum(Transaction.paid_amount)).filter(
            Transaction.paid_date >= start.isoformat(), Transaction.paid_date <= end.isoformat()
        ).group_by(Transaction.paid_date).all())
        order_rows = Counter(
            created.date() for (created,) in orders_between(start, end).with_entities(ServiceRequest.request_date))
        series = [{"day": day, "revenue": float(revenue_rows.get(day.isoformat(), 0) or 0),
                   "orders": order_rows.get(day, 0)} for day in days]
        top_services = orders_between(start, end).with_entities(
            ServiceRequest.service_type, func.count(ServiceRequest.id)
        ).group_by(ServiceRequest.service_type).order_by(func.count(ServiceRequest.id).desc()).limit(8).all()
        staff = db.session.query(Transaction.user, func.count(Transaction.id), func.coalesce(func.sum(Transaction.paid_amount), 0)).filter(
            Transaction.date >= start.isoformat(), Transaction.date <= end.isoformat()
        ).group_by(Transaction.user).order_by(func.sum(Transaction.paid_amount).desc()).all()
        recent = OrderEvent.query.order_by(OrderEvent.created_at.desc(), OrderEvent.id.desc()).limit(12).all()
        return render_template(
            "admin/overview.html", period=period, start=start, end=end, k=now, deltas=deltas,
            outstanding=outstanding, funnel=funnel, statuses=statuses, stale=stale, waiting_quote=waiting_quote,
            series=series, max_revenue=max([row["revenue"] for row in series] + [1]),
            max_orders=max([row["orders"] for row in series] + [1]), top_services=top_services, staff=staff,
            recent=recent, stage_times=stage_times(),
        )

    def stage_times():
        """Average hours an order stays in each status, from the trace."""
        durations = defaultdict(list)
        last = {}
        for event in OrderEvent.query.filter(OrderEvent.to_status != "").order_by(
                OrderEvent.request_id, OrderEvent.created_at).limit(5000):
            previous = last.get(event.request_id)
            if previous:
                durations[previous.to_status].append((event.created_at - previous.created_at).total_seconds() / 3600)
            last[event.request_id] = event
        return {status: round(sum(values) / len(values), 1) for status, values in durations.items() if values}

    # ---------- reports ----------
    def grouped_money(column, date_column, prefix_len, like):
        """Sum of a money column grouped by the first prefix_len chars of a 'YYYY-MM-DD' text date."""
        key = func.substr(date_column, 1, prefix_len)
        query = db.session.query(key, func.coalesce(func.sum(column), 0)).filter(date_column.like(like))
        if column is Transaction.paid_amount:
            query = query.filter(Transaction.status != "ملغية (تم التعديل)")
        return {k: float(v or 0) for k, v in query.group_by(key).all()}

    def monthly_report(year):
        month_col = extract("month", ServiceRequest.request_date)
        year_filter = extract("year", ServiceRequest.request_date) == year
        orders = dict(db.session.query(month_col, func.count(ServiceRequest.id)).filter(year_filter).group_by(month_col).all())
        completed = dict(db.session.query(month_col, func.count(ServiceRequest.id)).filter(
            year_filter, ServiceRequest.status == statuses[-1]).group_by(month_col).all())
        revenue = grouped_money(Transaction.paid_amount, Transaction.paid_date, 7, f"{year}-%")
        expenses = grouped_money(Expense.amount, Expense.date, 7, f"{year}-%")
        rows = []
        for month in MONTHS:
            key = f"{year}-{month:02d}"
            income, spent = revenue.get(key, 0), expenses.get(key, 0)
            rows.append({"month": month, "orders": int(orders.get(month, 0) or 0), "completed": int(completed.get(month, 0) or 0),
                         "revenue": income, "expenses": spent, "net": income - spent})
        return rows

    def by_service_month(year):
        matrix = defaultdict(lambda: [0] * 12)
        for name, month, count in db.session.query(
                ServiceRequest.service_type, extract("month", ServiceRequest.request_date), func.count(ServiceRequest.id)
        ).filter(extract("year", ServiceRequest.request_date) == year).group_by(
                ServiceRequest.service_type, extract("month", ServiceRequest.request_date)):
            matrix[name][int(month) - 1] = count
        return sorted(matrix.items(), key=lambda item: -sum(item[1]))

    def yearly_report():
        year_col = extract("year", ServiceRequest.request_date)
        orders = {int(y): c for y, c in db.session.query(year_col, func.count(ServiceRequest.id)).group_by(year_col).all() if y}
        revenue = grouped_money(Transaction.paid_amount, Transaction.paid_date, 4, "%")
        expenses = grouped_money(Expense.amount, Expense.date, 4, "%")
        years = sorted(set(orders) | {int(y) for y in revenue if y and y.isdigit()} | {date.today().year})
        rows = []
        for year in years:
            income, spent = revenue.get(str(year), 0), expenses.get(str(year), 0)
            rows.append({"year": year, "orders": orders.get(year, 0), "revenue": income, "expenses": spent,
                         "net": income - spent})
        return rows

    def breakdowns(year):
        first, last = date(year, 1, 1), date(year, 12, 31)
        ids = orders_between(first, last).with_entities(ServiceRequest.id).subquery()
        cities = db.session.query(RequestLocation.city, func.count()).filter(
            RequestLocation.request_id.in_(db.select(ids))).group_by(RequestLocation.city).all()
        delivery = db.session.query(RequestWorkflow.delivery, func.count()).filter(
            RequestWorkflow.request_id.in_(db.select(ids))).group_by(RequestWorkflow.delivery).all()
        methods = db.session.query(Transaction.payment_method, func.coalesce(func.sum(Transaction.paid_amount), 0)).filter(
            Transaction.paid_date >= first.isoformat(), Transaction.paid_date <= last.isoformat()
        ).group_by(Transaction.payment_method).all()
        pairs = Counter()
        for languages in RequestLanguages.query.filter(RequestLanguages.request_id.in_(db.select(ids))).limit(20000):
            for source in languages.source_codes or []:
                for target in languages.target_codes or []:
                    pairs[(source, target)] += 1
        return {"cities": sorted(cities, key=lambda r: -r[1]), "delivery": sorted(delivery, key=lambda r: -r[1]),
                "methods": sorted(methods, key=lambda r: -r[1]), "pairs": pairs.most_common(10)}

    def selected_year():
        try:
            year = int(request.args.get("year", date.today().year))
        except ValueError:
            year = date.today().year
        return min(max(year, 2000), date.today().year + 1)

    @bp.get("/reports")
    def reports():
        year = selected_year()
        return render_template(
            "admin/reports.html", year=year, months=monthly_report(year), yearly=yearly_report(),
            service_matrix=by_service_month(year), b=breakdowns(year), cities=CITIES,
            delivery_options=DELIVERY_OPTIONS, language_names=language_names,
        )

    @bp.get("/reports.csv")
    def reports_csv():
        year, kind = selected_year(), request.args.get("kind", "monthly")
        out = io.StringIO()
        writer = csv.writer(out)
        if kind == "services":
            writer.writerow([translate("الخدمة")] + [str(m) for m in MONTHS] + [translate("المجموع")])
            for name, counts in by_service_month(year):
                writer.writerow([csv_safe(translate(name))] + counts + [sum(counts)])
        elif kind == "yearly":
            writer.writerow([translate("السنة"), translate("الطلبات"), translate("المحصّل"), translate("المصاريف"), translate("الصافي")])
            for row in yearly_report():
                writer.writerow([row["year"], row["orders"], row["revenue"], row["expenses"], row["net"]])
        else:
            kind = "monthly"
            writer.writerow([translate("الشهر"), translate("الطلبات"), translate("المكتملة"), translate("المحصّل"),
                             translate("المصاريف"), translate("الصافي")])
            for row in monthly_report(year):
                writer.writerow([row["month"], row["orders"], row["completed"], row["revenue"], row["expenses"], row["net"]])
        response = Response("﻿" + out.getvalue(), mimetype="text/csv")
        response.headers["Content-Disposition"] = f"attachment; filename=report-{kind}-{year}.csv"
        response.headers["Cache-Control"] = "no-store"
        return response

    # ---------- orders & trace ----------
    @bp.get("/orders")
    def orders():
        query = ServiceRequest.query
        status = request.args.get("status", "")
        if status in statuses:
            query = query.filter(ServiceRequest.status == status)
        service = request.args.get("service", "")
        if service:
            query = query.filter(ServiceRequest.service_type == service)
        number = request.args.get("q", "").strip()
        if number.isdigit():
            query = query.filter(ServiceRequest.id == int(number))
        page = query.options(db.joinedload(ServiceRequest.customer), db.joinedload(ServiceRequest.location)).order_by(
            ServiceRequest.id.desc()).paginate(page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
        return render_template("admin/orders.html", page=page, statuses=statuses, status=status, service=service,
                               q=number)

    @bp.get("/orders/<int:order_id>")
    def order_trace(order_id):
        order = db.get_or_404(ServiceRequest, order_id)
        return render_template("admin/order_trace.html", order=order, events=order.events)

    # ---------- content management ----------
    def group_choices():
        return [(str(group.id), translate(group.name_ar)) for group in ServiceGroup.query.order_by(ServiceGroup.position)]

    LANGS = ("ru", "en", "ar")

    def multilingual(field, label, kind="text", required_ru=False):
        return [(f"{field}_{lang}", f"{label} ({lang.upper()})", kind, required_ru and lang == "ru", None) for lang in LANGS]

    ENTITIES = {
        "groups": {
            "model": ServiceGroup, "title": "أقسام الخدمات", "order": (ServiceGroup.position, ServiceGroup.id),
            "columns": ["key", "name_ru", "position", "is_active"], "catalog": True,
            "fields": [("key", "المعرّف (لاتيني)", "slug", True, None), ("name_ar", "الاسم (AR، مفتاح داخلي)", "text", True, None),
                       ("name_ru", "الاسم (RU)", "text", True, None), ("name_en", "الاسم (EN)", "text", False, None),
                       ("position", "الترتيب", "int", False, None), ("is_active", "ظاهر", "bool", False, None)],
            "immutable": ("key", "name_ar"),
        },
        "services": {
            "model": CatalogService, "title": "الخدمات والأسعار", "order": (CatalogService.position, CatalogService.id),
            "columns": ["slug", "name_ru", "price", "unit", "is_active"], "catalog": True,
            "fields": [("slug", "المعرّف (لاتيني)", "slug", True, None), ("group_id", "القسم", "select", True, group_choices),
                       ("name_ar", "الاسم (AR، مفتاح داخلي)", "text", True, None),
                       ("name_ru", "الاسم (RU)", "text", True, None), ("name_en", "الاسم (EN)", "text", False, None),
                       *multilingual("description", "الوصف", "textarea"),
                       ("price", "السعر من، ₽", "int", True, None),
                       ("unit", "الوحدة", "select", True, lambda: [(k, translate(v)) for k, v in PRICE_UNITS.items()]),
                       ("kind", "نوع الحقول الإضافية", "select", True, lambda: [
                           ("notary", translate("ترجمة موثّقة")), ("legal", translate("الأبوستيل والتصديق")),
                           ("written", translate("الترجمة التحريرية")), ("other", translate("نوع آخر"))]),
                       ("translation", "تحتاج اختيار اللغات", "bool", False, None),
                       ("icon", "الأيقونة", "text", True, None), ("position", "الترتيب", "int", False, None),
                       ("is_active", "ظاهرة", "bool", False, None)],
            "immutable": ("slug", "name_ar"),
        },
        "offices": {
            "model": OfficeLocation, "title": "المكاتب", "order": (OfficeLocation.position, OfficeLocation.id),
            "columns": ["city", "address_ru", "is_main"],
            "fields": [("city", "المدينة", "select", True, lambda: [(k, translate(v)) for k, v in CITIES.items()]),
                       *multilingual("address", "العنوان", required_ru=True), *multilingual("directions", "كيف تصل"),
                       ("is_main", "المكتب الرئيسي", "bool", False, None), ("position", "الترتيب", "int", False, None)],
            "immutable": ("city",),
        },
        "articles": {
            "model": Article, "title": "الأخبار والمقالات", "order": (Article.published_on.desc(), Article.id.desc()),
            "columns": ["slug", "title_ru", "published_on", "is_published"],
            "fields": [("slug", "المعرّف (لاتيني)", "slug", True, None), ("published_on", "تاريخ النشر", "date", True, None),
                       *multilingual("title", "العنوان", required_ru=True), *multilingual("body", "النص", "textarea", True),
                       ("is_published", "منشور", "bool", False, None)],
            "immutable": (),
        },
        "companies": {
            "model": Company, "title": "الشركات", "order": (Company.name,),
            "columns": ["name", "inn", "contract_number", "is_active"],
            "fields": [("name", "اسم الشركة", "text", True, None), ("inn", "الرقم الضريبي INN", "digits", True, (10, 12)),
                       ("kpp", "KPP", "digits", False, (9, 9)), ("address", "العنوان", "text", False, None),
                       ("contract_number", "رقم العقد", "text", False, None), ("contract_date", "تاريخ العقد", "date", False, None),
                       ("is_active", "نشطة", "bool", False, None)],
            "immutable": (),
        },
        "faq": {
            "model": FaqItem, "title": "أسئلة شائعة", "order": (FaqItem.position, FaqItem.id),
            "columns": ["question_ru", "position", "is_published"],
            "fields": [*multilingual("question", "السؤال", required_ru=True), *multilingual("answer", "الإجابة", "textarea", True),
                       ("position", "الترتيب", "int", False, None), ("is_published", "منشور", "bool", False, None)],
            "immutable": (),
        },
    }

    def entity_or_404(name):
        spec = ENTITIES.get(name)
        if spec is None:
            abort(404)
        return spec

    def parse_form(spec, obj):
        values, errors = {}, []
        for name, label, kind, required, choices in spec["fields"]:
            if obj is not None and name in spec.get("immutable", ()):
                continue
            raw = request.form.get(name, "")
            if kind == "bool":
                values[name] = raw == "on"
                continue
            raw = raw.strip()
            if required and not raw:
                errors.append(translate(label))
                continue
            if kind == "int":
                try:
                    value = int(raw or 0)
                except ValueError:
                    errors.append(translate(label)); continue
                if value < 0 or value > 10_000_000:
                    errors.append(translate(label)); continue
                values[name] = value
            elif kind == "slug":
                if not SLUG_RE.match(raw):
                    errors.append(translate(label)); continue
                values[name] = raw
            elif kind == "digits":
                low, high = choices
                if raw and not (raw.isdigit() and low <= len(raw) <= high):
                    errors.append(translate(label)); continue
                values[name] = raw
            elif kind == "date":
                if not raw:
                    values[name] = None
                    continue
                try:
                    values[name] = datetime.strptime(raw, "%Y-%m-%d").date()
                except ValueError:
                    errors.append(translate(label)); continue
            elif kind == "select":
                allowed = {key for key, _ in choices()}
                if raw not in allowed:
                    errors.append(translate(label)); continue
                values[name] = int(raw) if name.endswith("_id") else raw
            else:
                limit = 20000 if kind == "textarea" else 200
                if len(raw) > limit:
                    errors.append(translate(label)); continue
                values[name] = raw
        return values, errors

    def jsonable(value):
        return value.isoformat() if isinstance(value, (date, datetime)) else value

    def audit(action, entity, obj, changes):
        db.session.add(AuditLog(actor=session["user"], action=action, entity=entity,
                                entity_id=str(getattr(obj, "id", "")), changes=changes))

    def after_change(spec):
        if spec.get("catalog"):
            bump_catalog_version()

    @bp.get("/content/<entity>")
    def content_list(entity):
        spec = entity_or_404(entity)
        rows = spec["model"].query.order_by(*spec["order"]).all()
        return render_template("admin/content_list.html", entity=entity, spec=spec, rows=rows)

    @bp.route("/content/<entity>/new", methods=["GET", "POST"])
    @bp.route("/content/<entity>/<int:item_id>", methods=["GET", "POST"])
    def content_edit(entity, item_id=None):
        spec = entity_or_404(entity)
        obj = db.get_or_404(spec["model"], item_id) if item_id else None
        if request.method == "POST":
            verify_order_csrf()
            values, errors = parse_form(spec, obj)
            if errors:
                flash(translate("تحقق من الحقول") + ": " + ", ".join(errors), "danger")
                return render_template("admin/content_form.html", entity=entity, spec=spec, obj=obj,
                                       form=request.form), 400
            if obj is None:
                obj = spec["model"](**values)
                db.session.add(obj)
                db.session.flush()
                audit("create", entity, obj, {k: [None, jsonable(v)] for k, v in values.items()})
            else:
                changes = {k: [jsonable(getattr(obj, k)), jsonable(v)] for k, v in values.items() if getattr(obj, k) != v}
                for key, value in values.items():
                    setattr(obj, key, value)
                if changes:
                    audit("update", entity, obj, changes)
            after_change(spec)
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                flash(translate("القيمة مستخدمة مسبقًا أو غير صالحة"), "danger")
                return render_template("admin/content_form.html", entity=entity, spec=spec, obj=obj,
                                       form=request.form), 400
            flash(translate("تم الحفظ"), "success")
            return redirect(url_for("admin.content_list", entity=entity), code=303)
        return render_template("admin/content_form.html", entity=entity, spec=spec, obj=obj, form=None)

    @bp.post("/content/<entity>/<int:item_id>/delete")
    def content_delete(entity, item_id):
        verify_order_csrf()
        spec = entity_or_404(entity)
        obj = db.get_or_404(spec["model"], item_id)
        if entity == "services" and (
            ServiceRequest.query.filter_by(service_type=obj.name_ar).first()
            or Transaction.query.filter(Transaction.services.contains(f'"{obj.name_ar}"')).first()
        ):
            flash(translate("للخدمة طلبات سابقة؛ أخفِها بدل حذفها"), "warning")
            return redirect(url_for("admin.content_list", entity=entity), code=303)
        if entity == "groups" and CatalogService.query.filter_by(group_id=obj.id).first():
            flash(translate("انقل خدمات القسم أو احذفها أولًا"), "warning")
            return redirect(url_for("admin.content_list", entity=entity), code=303)
        snapshot = {name: [jsonable(getattr(obj, name)), None] for name, *_ in spec["fields"]}
        audit("delete", entity, obj, snapshot)
        db.session.delete(obj)
        after_change(spec)
        db.session.commit()
        flash(translate("تم الحذف"), "success")
        return redirect(url_for("admin.content_list", entity=entity), code=303)

    # ---------- site settings ----------
    SETTINGS = [("phone", "رقم الهاتف", 40), ("email", "البريد الإلكتروني", 120), ("hours", "ساعات العمل", 120),
                ("payee", "المستفيد (اسم الشركة)", 160), ("inn", "الرقم الضريبي INN", 12), ("kpp", "KPP", 9),
                ("bank", "البنك", 160), ("bic", "BIC", 9), ("account", "الحساب الجاري", 20),
                ("corr_account", "الحساب المراسل", 20)]
    DIGITS = {"inn": (10, 12), "kpp": (9, 9), "bic": (9, 9), "account": (20, 20), "corr_account": (20, 20)}

    @bp.route("/settings", methods=["GET", "POST"])
    def settings():
        current = ns["site_settings"]()
        if request.method == "POST":
            verify_order_csrf()
            changes = {}
            for key, _, limit in SETTINGS:
                value = request.form.get(key, "").strip()[:limit]
                if key == "email" and value and "@" not in value:
                    flash(translate("يرجى إدخال بريد إلكتروني صحيح"), "danger")
                    return redirect(url_for("admin.settings"), code=303)
                if key in DIGITS and value and not (value.isdigit() and DIGITS[key][0] <= len(value) <= DIGITS[key][1]):
                    flash(translate("تحقق من الحقول") + ": " + translate(dict((k, l) for k, l, _ in SETTINGS)[key]), "danger")
                    return redirect(url_for("admin.settings"), code=303)
                if key == "phone" and value:
                    value = ns["format_ru_phone"](value) or value
                if value != current[key]:
                    changes[key] = [current[key], value]
                row = db.session.get(SiteSetting, key)
                if row is None:
                    db.session.add(SiteSetting(key=key, value=value))
                else:
                    row.value = value
            if changes:
                db.session.add(AuditLog(actor=session["user"], action="update", entity="settings", entity_id="site",
                                        changes=changes))
            db.session.commit()
            flash(translate("تم الحفظ"), "success")
            return redirect(url_for("admin.settings"), code=303)
        return render_template("admin/settings.html", settings=SETTINGS, current=current)

    # ---------- audit + undo ----------
    @bp.get("/audit")
    def audit_log():
        page = AuditLog.query.order_by(AuditLog.id.desc()).paginate(
            page=request.args.get("page", 1, type=int), per_page=30, error_out=False)
        return render_template("admin/audit.html", page=page)

    @bp.post("/audit/<int:entry_id>/undo")
    def audit_undo(entry_id):
        verify_order_csrf()
        entry = db.get_or_404(AuditLog, entry_id)
        spec = ENTITIES.get(entry.entity)
        if entry.reverted or entry.action != "update" or spec is None:
            abort(400)
        obj = db.session.get(spec["model"], int(entry.entity_id))
        if obj is None:
            abort(404)
        newer = AuditLog.query.filter(AuditLog.entity == entry.entity, AuditLog.entity_id == entry.entity_id,
                                      AuditLog.id > entry.id, AuditLog.reverted.is_(False)).first()
        if newer:
            flash(translate("يوجد تعديل أحدث على العنصر نفسه؛ تراجع عنه أولًا"), "warning")
            return redirect(url_for("admin.audit_log"), code=303)
        date_fields = {name for name, _, kind, *_ in spec["fields"] if kind == "date"}
        for key, (old, _new) in entry.changes.items():
            setattr(obj, key, datetime.strptime(old, "%Y-%m-%d").date() if key in date_fields and old else old)
        entry.reverted = True
        db.session.add(AuditLog(actor=session["user"], action="undo", entity=entry.entity, entity_id=entry.entity_id,
                                changes={k: [v[1], v[0]] for k, v in entry.changes.items()}))
        after_change(spec)
        db.session.commit()
        flash(translate("تم التراجع عن التعديل"), "success")
        return redirect(url_for("admin.audit_log"), code=303)

    # ---------- companies: members & consolidated invoices ----------
    @bp.route("/companies/<int:company_id>/members", methods=["GET", "POST"])
    def company_members(company_id):
        company = db.get_or_404(Company, company_id)
        if request.method == "POST":
            verify_order_csrf()
            if request.form.get("remove"):
                link = db.session.get(CompanyMember, request.form.get("remove", type=int))
                if link and link.company_id == company.id:
                    db.session.delete(link)
            else:
                phone = request.form.get("phone", "").strip()
                candidates = {phone, ns["format_ru_phone"](phone) or phone}
                customer = Customer.query.filter(Customer.phone.in_(candidates)).first()
                if customer is None:
                    flash(translate("لا يوجد عميل مسجّل بهذا الرقم"), "warning")
                    return redirect(url_for("admin.company_members", company_id=company.id), code=303)
                link = db.session.get(CompanyMember, customer.id) or CompanyMember(customer=customer)
                link.company = company
                db.session.add(link)
            db.session.add(AuditLog(actor=session["user"], action="update", entity="company_members",
                                    entity_id=str(company.id), changes={"members": [None, request.form.get("phone") or "removed"]}))
            db.session.commit()
            flash(translate("تم الحفظ"), "success")
            return redirect(url_for("admin.company_members", company_id=company.id), code=303)
        return render_template("admin/company_members.html", company=company)

    def month_bounds(value):
        try:
            first = datetime.strptime(value, "%Y-%m").date().replace(day=1)
        except (TypeError, ValueError):
            abort(400)
        last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        return first, last

    def billable_orders(company, first, last):
        member_ids = [m.customer_id for m in company.members]
        if not member_ids:
            return []
        invoiced = db.select(InvoiceLine.request_id)
        orders = ServiceRequest.query.options(db.joinedload(ServiceRequest.transaction)).filter(
            ServiceRequest.customer_id.in_(member_ids),
            ServiceRequest.status.in_(statuses[3:]),
            ServiceRequest.request_date >= datetime.combine(first, datetime.min.time()),
            ServiceRequest.request_date < datetime.combine(last + timedelta(days=1), datetime.min.time()),
            ServiceRequest.id.notin_(invoiced),
        ).all()
        return [o for o in orders if o.transaction and (o.transaction.remaining_amount or 0) > 0]

    @bp.route("/invoices", methods=["GET", "POST"])
    def invoices():
        if request.method == "POST":
            verify_order_csrf()
            company = db.get_or_404(Company, request.form.get("company_id", type=int))
            first, last = month_bounds(request.form.get("month"))
            orders = billable_orders(company, first, last)
            if not orders:
                flash(translate("لا توجد طلبات غير مفوترة لهذه الشركة في الشهر المحدد"), "warning")
                return redirect(url_for("admin.invoices"), code=303)
            sequence = Invoice.query.filter(Invoice.number.like(f"{first:%Y%m}-%")).count() + 1
            invoice = Invoice(number=f"{first:%Y%m}-{sequence:03d}", company=company, period_start=first,
                              period_end=last, total=0, created_by=session["user"])
            total = 0
            for order in orders:
                amount = round(float(order.transaction.remaining_amount), 2)
                total += amount
                invoice.lines.append(InvoiceLine(request=order, amount=amount))
            invoice.total = round(total, 2)
            db.session.add(invoice)
            db.session.add(AuditLog(actor=session["user"], action="create", entity="invoices",
                                    entity_id=invoice.number, changes={"total": [None, invoice.total]}))
            db.session.commit()
            flash(translate("أُنشئت الفاتورة") + f" № {invoice.number}", "success")
            return redirect(url_for("admin.invoice_view", invoice_id=invoice.id), code=303)
        page = Invoice.query.options(db.joinedload(Invoice.company)).order_by(Invoice.id.desc()).paginate(
            page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
        companies = Company.query.filter_by(is_active=True).order_by(Company.name).all()
        return render_template("admin/invoices.html", page=page, companies=companies,
                               default_month=(date.today().replace(day=1) - timedelta(days=1)).strftime("%Y-%m"))

    @bp.get("/invoices/<int:invoice_id>")
    def invoice_view(invoice_id):
        invoice = db.get_or_404(Invoice, invoice_id)
        return render_template("invoice_print.html", invoice=invoice, document=request.args.get("doc", "invoice"),
                               settings=ns["site_settings"](), back=url_for("admin.invoices"))

    @bp.post("/invoices/<int:invoice_id>/paid")
    def invoice_paid(invoice_id):
        verify_order_csrf()
        ns["lock_checkout_changes"](db)
        invoice = db.get_or_404(Invoice, invoice_id)
        if invoice.is_paid:
            abort(409)
        today = date.today().isoformat()
        for line in invoice.lines:
            transaction = line.request.transaction
            transaction.paid_amount = round((transaction.paid_amount or 0) + float(line.amount), 2)
            transaction.remaining_amount = max(round((transaction.remaining_amount or 0) - float(line.amount), 2), 0)
            transaction.is_pending = transaction.remaining_amount > 0
            transaction.payment_status = "مدفوعة" if not transaction.is_pending else "تقسيط"
            transaction.paid_date, transaction.paid_by = today, session["user"]
            transaction.payment_method = "فاتورة"
        invoice.is_paid = True
        db.session.add(AuditLog(actor=session["user"], action="update", entity="invoices", entity_id=invoice.number,
                                changes={"is_paid": [False, True]}))
        db.session.commit()
        flash(translate("سُجّل دفع الفاتورة"), "success")
        return redirect(url_for("admin.invoice_view", invoice_id=invoice.id), code=303)

    @bp.route("/messages", methods=["GET", "POST"])
    def messages():
        CustomerMessage = ns["CustomerMessage"]
        if request.method == "POST":
            verify_order_csrf()
            sent = ns["notify"].process_outbox(db, CustomerMessage, ServiceRequest)
            flash(translate("تمت معالجة الرسائل") + f": {sent}", "success")
            return redirect(url_for("admin.messages"), code=303)
        page = CustomerMessage.query.order_by(CustomerMessage.id.desc()).paginate(
            page=request.args.get("page", 1, type=int), per_page=30, error_out=False)
        counts = dict(db.session.query(CustomerMessage.status, func.count()).group_by(CustomerMessage.status).all())
        return render_template("admin/messages.html", page=page, counts=counts)

    app.register_blueprint(bp)
