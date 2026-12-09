"""Customer relations for staff: customers, leads, internal notes, follow-ups and tags."""

from datetime import date, datetime, timedelta

from flask import abort, flash, redirect, render_template, request, session, url_for
from sqlalchemy import func
from sqlalchemy.orm import joinedload

CUSTOMER_KINDS = {"": "كل العملاء", "registered": "لديهم حساب", "guest": "ضيوف", "company": "عملاء الشركات",
                  "repeat": "عملاء متكررون", "inactive": "بلا طلب منذ 6 أشهر", "debt": "عليهم مبلغ متبقٍ"}
NOTE_KINDS = {"note": "ملاحظة", "call": "مكالمة", "meeting": "لقاء", "message": "رسالة"}
LEAD_STATUSES = {"new": "مهتم جديد", "contacted": "تم التواصل", "offer": "أُرسل عرض", "won": "أصبح عميلًا", "lost": "لم يكتمل"}
LEAD_OPEN = ("new", "contacted", "offer")
LEAD_SOURCES = {"phone": "اتصال هاتفي", "visit": "زيارة المكتب", "site": "الموقع", "referral": "توصية", "ads": "إعلان", "other": "مصدر آخر"}
NOTE_LIMIT = 2000


def register_crm(bp, ns, current_staff):
    db = ns["db"]
    ServiceRequest, Transaction, RequestWorkflow = ns["ServiceRequest"], ns["Transaction"], ns["RequestWorkflow"]
    Customer, CompanyMember, CustomerMessage, User = ns["Customer"], ns["CompanyMember"], ns["CustomerMessage"], ns["User"]
    CustomerNote, FollowUp, CustomerTag, Lead = ns["CustomerNote"], ns["FollowUp"], ns["CustomerTag"], ns["Lead"]
    AuditLog = ns["AuditLog"]
    verify_order_csrf, translate = ns["verify_order_csrf"], ns["translate"]

    is_guest = Customer.phone.like("guest:%")
    live_transaction = db.and_(Transaction.id == ServiceRequest.transaction_id, Transaction.status != "ملغية (تم التعديل)")

    def phone_digits(column):
        for char in " ()-+":
            column = func.replace(column, char, "")
        return column

    def matching(text):
        conditions = [Customer.name.icontains(text, autoescape=True), Customer.email.icontains(text, autoescape=True)]
        digits = (ns["normalize_ru_phone"](text) or "")[2:] or "".join(c for c in text if c in "0123456789")
        if len(digits) >= 3:
            conditions.append(db.and_(db.not_(is_guest), phone_digits(Customer.phone).contains(digits)))
            conditions.append(Customer.requests.any(ServiceRequest.workflow.has(
                phone_digits(RequestWorkflow.contact_phone).contains(digits))))
        return db.or_(*conditions)

    def customer_totals(ids):
        """Orders, last order date, paid and remaining money per customer, in one query."""
        rows = db.session.query(
            ServiceRequest.customer_id, func.count(ServiceRequest.id).label("orders"),
            func.max(ServiceRequest.request_date).label("last"),
            func.coalesce(func.sum(Transaction.paid_amount), 0).label("paid"),
            func.coalesce(func.sum(Transaction.remaining_amount), 0).label("remaining"),
        ).outerjoin(Transaction, live_transaction).filter(ServiceRequest.customer_id.in_(ids)).group_by(ServiceRequest.customer_id)
        return {row.customer_id: row for row in rows}

    def customer_phones(customers):
        """Guests have no phone of their own: use the one left with their latest order."""
        phones = {c.id: c.phone for c in customers if not c.phone.startswith("guest:")}
        guests = [c.id for c in customers if c.id not in phones]
        if guests:
            phones.update(db.session.query(ServiceRequest.customer_id, RequestWorkflow.contact_phone).join(
                RequestWorkflow, RequestWorkflow.request_id == ServiceRequest.id).filter(
                ServiceRequest.customer_id.in_(guests)).order_by(ServiceRequest.id).all())
        return phones

    def audit(action, entity, entity_id):
        db.session.add(AuditLog(actor=current_staff().username, action=action, entity=entity,
                                entity_id=str(entity_id), changes={}))   # never personal data

    def saved(target_url, message="تم الحفظ", category="success"):
        flash(translate(message), category)
        return redirect(target_url, code=303)

    def remember_search():
        """Names and phones must not end up in URLs (server logs, browser history)."""
        session["customer_search"] = [request.endpoint, request.form.get("q", "").strip()[:80]]

    def current_search():
        """Each list keeps its own search: a customer's phone must not empty the leads page."""
        page, text = session.get("customer_search") or ("", "")
        return text if page == request.endpoint else ""

    def due_follow_ups():
        return FollowUp.query.options(joinedload(FollowUp.customer), joinedload(FollowUp.lead), joinedload(FollowUp.assignee)).filter(
            FollowUp.done_at.is_(None), FollowUp.due_on <= date.today(),
            db.or_(FollowUp.assignee_id == current_staff().id, FollowUp.assignee_id.is_(None)),
        ).order_by(FollowUp.due_on, FollowUp.id).limit(50).all()

    def activity(**target):
        """Notes and open follow-ups shown on both the customer card and the lead page."""
        return {
            "notes": CustomerNote.query.filter_by(**target).order_by(CustomerNote.id.desc()).all(),
            "follow_ups": FollowUp.query.options(joinedload(FollowUp.assignee)).filter_by(done_at=None, **target).order_by(
                FollowUp.due_on).all(),
            "note_kinds": NOTE_KINDS, "note_limit": NOTE_LIMIT, "me": current_staff(), "today": date.today(),
        }

    def resolve(target, target_id):
        """Foreign key and page address of the customer or lead a record belongs to."""
        if target == "customers":
            db.get_or_404(Customer, target_id)
            return {"customer_id": target_id}, url_for("staff.customer_card", customer_id=target_id)
        db.get_or_404(Lead, target_id)
        return {"lead_id": target_id}, url_for("staff.lead_card", lead_id=target_id)

    def owner_url(record):
        if record.customer_id:
            return url_for("staff.customer_card", customer_id=record.customer_id)
        return url_for("staff.lead_card", lead_id=record.lead_id)

    # ---------- customers ----------
    @bp.route("/customers", methods=["GET", "POST"])
    def customers():
        kind, tag = request.args.get("kind", ""), request.args.get("tag", "")
        if kind not in CUSTOMER_KINDS:
            kind = ""
        if request.method == "POST":
            verify_order_csrf()
            remember_search()
            return redirect(url_for("staff.customers", kind=kind or None, tag=tag or None), code=303)
        q = current_search()
        # a guest whose orders moved to a real account is an empty leftover
        query = Customer.query.filter(db.or_(db.not_(is_guest), Customer.requests.any()))
        if q:
            query = query.filter(matching(q))
        if tag:
            query = query.filter(Customer.id.in_(db.select(CustomerTag.customer_id).where(CustomerTag.name == tag)))
        by_customer = db.select(ServiceRequest.customer_id).group_by(ServiceRequest.customer_id)
        if kind == "registered":
            query = query.filter(db.not_(is_guest))
        elif kind == "guest":
            query = query.filter(is_guest)
        elif kind == "company":
            query = query.filter(Customer.id.in_(db.select(CompanyMember.customer_id)))
        elif kind == "repeat":
            query = query.filter(Customer.id.in_(by_customer.having(func.count(ServiceRequest.id) > 1)))
        elif kind == "inactive":
            query = query.filter(Customer.id.in_(by_customer.having(
                func.max(ServiceRequest.request_date) < datetime.utcnow() - timedelta(days=182))))
        elif kind == "debt":
            query = query.filter(Customer.id.in_(db.select(ServiceRequest.customer_id).join(
                Transaction, live_transaction).where(Transaction.remaining_amount > 0)))
        page = query.order_by(Customer.id.desc()).paginate(
            page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
        ids = [c.id for c in page.items]
        tags = {}
        for row in CustomerTag.query.filter(CustomerTag.customer_id.in_(ids)).order_by(CustomerTag.name):
            tags.setdefault(row.customer_id, []).append(row.name)
        return render_template("staff/customers.html", page=page, q=q, kind=kind, tag=tag, kinds=CUSTOMER_KINDS, tags=tags,
                               totals=customer_totals(ids), phones=customer_phones(page.items))

    @bp.get("/customers/<int:customer_id>")
    def customer_card(customer_id):
        customer = db.get_or_404(Customer, customer_id)
        page = ServiceRequest.query.options(joinedload(ServiceRequest.transaction)).filter_by(
            customer_id=customer.id).order_by(ServiceRequest.id.desc()).paginate(
            page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
        messages = CustomerMessage.query.join(ServiceRequest, ServiceRequest.id == CustomerMessage.request_id).filter(
            ServiceRequest.customer_id == customer.id).order_by(CustomerMessage.id.desc()).limit(20).all()
        tags = [t.name for t in CustomerTag.query.filter_by(customer_id=customer.id).order_by(CustomerTag.name)]
        known_tags = [name for (name,) in db.session.query(CustomerTag.name).distinct().order_by(CustomerTag.name).limit(50)]
        return render_template("staff/customer_card.html", customer=customer, page=page, messages=messages, tags=tags,
                               known_tags=known_tags, totals=customer_totals([customer.id]).get(customer.id),
                               phone=customer_phones([customer]).get(customer.id, ""), **activity(customer_id=customer.id))

    @bp.post("/customers/<int:customer_id>/tags")
    def customer_tags(customer_id):
        verify_order_csrf()
        db.get_or_404(Customer, customer_id)
        name = " ".join(request.form.get("name", "").split())
        if not name or len(name) > 30:
            abort(400)
        existing = db.session.get(CustomerTag, (customer_id, name))
        if request.form.get("remove"):
            if existing:
                db.session.delete(existing)
        elif existing is None:
            db.session.add(CustomerTag(customer_id=customer_id, name=name))
        db.session.commit()
        return saved(url_for("staff.customer_card", customer_id=customer_id))

    # ---------- notes & follow-ups ----------
    @bp.post("/<any(customers, leads):target>/<int:target_id>/notes")
    def note_add(target, target_id):
        verify_order_csrf()
        key, back = resolve(target, target_id)
        body, kind = request.form.get("body", "").strip(), request.form.get("kind", "note")
        if kind not in NOTE_KINDS:
            abort(400)
        if not body or len(body) > NOTE_LIMIT:
            return saved(back, "اكتب ملاحظة لا تزيد على 2000 حرف", "warning")
        db.session.add(CustomerNote(author=current_staff().username, body=body, kind=kind, **key))
        db.session.commit()
        return saved(back)

    @bp.post("/notes/<int:note_id>/delete")
    def note_delete(note_id):
        verify_order_csrf()
        note = db.get_or_404(CustomerNote, note_id)
        user, back = current_staff(), owner_url(note)
        if user.role != "admin" and note.author != user.username:
            abort(403)
        audit("delete", "customer_notes", note.id)
        db.session.delete(note)
        db.session.commit()
        return saved(back, "حُذفت الملاحظة")

    @bp.post("/<any(customers, leads):target>/<int:target_id>/follow-ups")
    def follow_up_add(target, target_id):
        verify_order_csrf()
        key, back = resolve(target, target_id)
        title = request.form.get("title", "").strip()
        try:
            due_on = datetime.strptime(request.form.get("due_on", ""), "%Y-%m-%d").date()
        except ValueError:
            due_on = None
        if not title or len(title) > 200 or not due_on or not date.today() <= due_on <= date.today() + timedelta(days=365):
            return saved(back, "اكتب المطلوب واختر موعدًا خلال سنة من اليوم", "warning")
        assignee = db.session.get(User, request.form.get("assignee_id", type=int) or current_staff().id)
        if assignee is None:
            abort(400)
        db.session.add(FollowUp(title=title, due_on=due_on, assignee_id=assignee.id, created_by=current_staff().username, **key))
        db.session.commit()
        return saved(back)

    @bp.post("/follow-ups/<int:follow_up_id>/done")
    def follow_up_done(follow_up_id):
        verify_order_csrf()
        item = db.get_or_404(FollowUp, follow_up_id)
        if item.done_at is None:
            item.done_at, item.done_by = datetime.utcnow(), current_staff().username
            db.session.commit()
        return saved(url_for("staff.follow_ups") if request.form.get("back") == "list" else owner_url(item))

    @bp.get("/follow-ups")
    def follow_ups():
        everyone = request.args.get("all") == "1"
        query = FollowUp.query.options(joinedload(FollowUp.customer), joinedload(FollowUp.lead), joinedload(FollowUp.assignee)).filter(
            FollowUp.done_at.is_(None))
        if not everyone:
            query = query.filter(FollowUp.assignee_id == current_staff().id)
        page = query.order_by(FollowUp.due_on, FollowUp.id).paginate(
            page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
        return render_template("staff/follow_ups.html", page=page, everyone=everyone, today=date.today())

    # ---------- leads ----------
    @bp.route("/leads", methods=["GET", "POST"])
    def leads():
        status = request.args.get("status", "")
        if request.method == "POST":
            verify_order_csrf()
            remember_search()
            return redirect(url_for("staff.leads", status=status or None), code=303)
        q, query = current_search(), Lead.query
        if q:
            digits = (ns["normalize_ru_phone"](q) or "")[2:] or "".join(c for c in q if c in "0123456789")
            conditions = [Lead.name.icontains(q, autoescape=True), Lead.email.icontains(q, autoescape=True)]
            if len(digits) >= 3:
                conditions.append(phone_digits(Lead.phone).contains(digits))
            query = query.filter(db.or_(*conditions))
        if status in LEAD_STATUSES:
            query = query.filter(Lead.status == status)
        page = query.order_by(Lead.id.desc()).paginate(
            page=request.args.get("page", 1, type=int), per_page=25, error_out=False)
        counts, sources = dict.fromkeys(LEAD_STATUSES, 0), {}
        for source, state, count in db.session.query(Lead.source, Lead.status, func.count(Lead.id)).group_by(Lead.source, Lead.status):
            counts[state] += count
            total, won = sources.get(source, (0, 0))
            sources[source] = (total + count, won + (count if state == "won" else 0))
        closed = counts["won"] + counts["lost"]
        return render_template(
            "staff/leads.html", page=page, q=q, status=status, statuses=LEAD_STATUSES, source_names=LEAD_SOURCES, counts=counts,
            sources=sorted(sources.items(), key=lambda item: -item[1][0]), open_count=sum(counts[s] for s in LEAD_OPEN),
            conversion=round(counts["won"] * 100 / closed) if closed else 0)

    def customer_by_phone(phone):
        """Registered customer with this phone, or the guest who left it with an order."""
        return Customer.query.filter_by(phone=phone).first() or Customer.query.join(ServiceRequest).join(RequestWorkflow).filter(
            RequestWorkflow.contact_phone == phone).order_by(ServiceRequest.id.desc()).first()

    @bp.post("/leads/new")
    def lead_add():
        verify_order_csrf()
        back = url_for("staff.leads")
        form = {key: request.form.get(key, "").strip() for key in ("name", "email", "service", "source")}
        phone = ns["canonical_phone"](request.form.get("phone", ""))
        if not ns["consent_given"]():
            return saved(back, "يجب أن يوافق الشخص على معالجة بياناته", "warning")
        if (not form["name"] or len(form["name"]) > 100 or not 5 <= len(phone) <= 20 or len(form["email"]) > 100
                or (form["email"] and "@" not in form["email"]) or form["source"] not in LEAD_SOURCES
                or (form["service"] and form["service"] not in ns["SERVICES_BY_NAME"])):
            return saved(back, "تحقق من الاسم والهاتف والبريد", "warning")
        customer = customer_by_phone(phone)
        if customer:
            return saved(url_for("staff.customer_card", customer_id=customer.id), "هذا الرقم لعميل موجود", "warning")
        duplicate = Lead.query.filter(Lead.phone == phone, Lead.status.in_(LEAD_OPEN)).first()
        if duplicate:
            return saved(url_for("staff.lead_card", lead_id=duplicate.id), "هذا الرقم مسجّل لدى المهتمين", "warning")
        lead = Lead(phone=phone, created_by=current_staff().username, consent_version=ns["CONSENT_POLICY_VERSION"], **form)
        db.session.add(lead)
        db.session.commit()
        return saved(url_for("staff.lead_card", lead_id=lead.id))

    @bp.get("/leads/<int:lead_id>")
    def lead_card(lead_id):
        lead = db.get_or_404(Lead, lead_id)
        return render_template("staff/lead_card.html", lead=lead, statuses=LEAD_STATUSES, source_names=LEAD_SOURCES,
                               **activity(lead_id=lead.id))

    @bp.post("/leads/<int:lead_id>/status")
    def lead_status(lead_id):
        verify_order_csrf()
        lead = db.get_or_404(Lead, lead_id)
        status, back = request.form.get("status"), url_for("staff.lead_card", lead_id=lead.id)
        if status not in LEAD_STATUSES or lead.status == "won":
            abort(400)
        if status == "won":
            customer = customer_by_phone(lead.phone)
            if customer is None:
                return saved(back, "لا يوجد حساب أو طلب بهذا الرقم بعد", "warning")
            lead.customer_id = customer.id
            for record in (CustomerNote, FollowUp):   # the history continues on the customer card
                record.query.filter_by(lead_id=lead.id).update({"lead_id": None, "customer_id": customer.id})
            back = url_for("staff.customer_card", customer_id=customer.id)
        lead.status = status
        db.session.commit()
        return saved(back)

    @bp.post("/leads/<int:lead_id>/delete")
    def lead_delete(lead_id):
        verify_order_csrf()
        if current_staff().role != "admin":
            abort(403)
        lead = db.get_or_404(Lead, lead_id)
        for record in (CustomerNote, FollowUp):
            record.query.filter_by(lead_id=lead.id).delete()
        audit("delete", "leads", lead.id)
        db.session.delete(lead)
        db.session.commit()
        return saved(url_for("staff.leads"), "حُذفت بيانات المهتم")

    return due_follow_ups
