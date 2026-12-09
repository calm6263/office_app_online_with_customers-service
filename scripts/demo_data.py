"""Fictitious, reproducible demo data for the portfolio demo (no real people)."""

import json
import random
from datetime import datetime, time, timedelta

FIRST = ["Анна", "Иван", "Мария", "Алексей", "Елена", "Дмитрий", "Ольга", "Сергей", "Наталья", "Павел",
         "Татьяна", "Михаил", "Юлия", "Андрей", "Ксения", "Артём", "Виктория", "Роман", "Дарья", "Кирилл"]
LAST = ["Демидова", "Примеров", "Образцова", "Тестов", "Учебная", "Макетов", "Вымыслова", "Шаблонов", "Пробная", "Черновиков"]
STAFF = [("office-demo", "user"), ("office-manager", "manager"), ("translator-1", "user"), ("translator-2", "user")]
PATH = ["جديد", "بانتظار موافقة العميل", "بانتظار الدفع", "قيد التنفيذ", "جاهز للتسليم", "تم الشحن", "مكتمل"]
CITIES = ["moscow"] * 6 + ["saint-petersburg"] * 3 + ["tula", "nizhny-novgorod", "kazan", "yekaterinburg", "novosibirsk"]
PAIRS = [("ru", "en"), ("en", "ru"), ("ru", "de"), ("ar", "ru"), ("uz", "ru"), ("ru", "zh"), ("tr", "ru"),
         ("ru", "fr"), ("kk", "ru"), ("ru", "es"), ("fa", "ru"), ("ru", "it")]


def seed_demo(ns, months=14, orders=420, seed=7):
    db = ns["db"]
    rnd = random.Random(seed)
    password = ns["generate_password_hash"]("portfolio-local")
    for username, role in STAFF:
        if not ns["User"].query.filter_by(username=username).first():
            db.session.add(ns["User"](username=username, role=role, password=password))
    db.session.commit()

    services = list(ns["PUBLIC_SERVICES"].values())
    weights = [9 if s.kind == "notary" else 5 if s.kind == "written" else 3 if s.kind == "legal" else 2 for s in services]
    customers = []
    for index in range(70):
        name = f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
        customers.append(ns["Customer"](name=name, phone=f"+7 (900) 000-{index // 100:02d}-{index % 100:02d}",
                                        email=f"client{index}@example.org"))
    db.session.add_all(customers)
    db.session.flush()

    now = datetime.now()
    start = now - timedelta(days=30 * months)
    created_orders = []
    for _ in range(orders):
        # more recent months are busier
        age = rnd.triangular(0, 30 * months, 0)
        created = now - timedelta(days=age, hours=rnd.randint(0, 9))
        created = created.replace(hour=rnd.randint(9, 18), minute=rnd.randint(0, 59))
        service = rnd.choices(services, weights)[0]
        customer = rnd.choice(customers)
        if age > 21:
            reach = rnd.choices(range(len(PATH)), [0.4, 0.4, 0.3, 0.6, 0.5, 1.5, 96])[0]
        else:
            reach = rnd.choices(range(len(PATH)), [16, 14, 10, 20, 12, 8, 20])[0]
        order = ns["ServiceRequest"](customer=customer, service_type=service.name, status=PATH[reach],
                                     description="Демонстрационная заявка", request_date=created)
        delivery = rnd.choice(["pickup", "pickup", "digital", "courier", "mail"])
        order.workflow = ns["RequestWorkflow"](contact_name=customer.name, contact_email=customer.email,
                                               contact_phone=customer.phone, delivery=delivery,
                                               delivery_address="Демо-адрес, 1" if delivery in ("courier", "mail") else "")
        order.location = ns["RequestLocation"](city=rnd.choice(CITIES))
        order.details = ns["RequestDetails"](contact_method=rnd.choice(["phone", "whatsapp", "telegram", "email"]))
        if service.translation:
            source, target = rnd.choice(PAIRS)
            order.languages = ns["RequestLanguages"](source_codes=[source], target_codes=[target])
        db.session.add(order)
        created_orders.append((order, reach, created, service))
    db.session.flush()

    OrderEvent, Transaction = ns["OrderEvent"], ns["Transaction"]
    OrderEvent.query.filter(OrderEvent.request_id.in_([o.id for o, *_ in created_orders])).delete(
        synchronize_session=False)
    for order, reach, created, service in created_orders:
        moment = created
        staff = rnd.choice(STAFF)[0]
        for step in range(reach + 1):
            if step:
                moment += timedelta(hours=rnd.uniform(1, 30) if step != 3 else rnd.uniform(12, 72))
            actor_type = "customer" if step in (0, 2) else "system" if step == 3 and rnd.random() < .5 else "staff"
            db.session.add(OrderEvent(request_id=order.id, created_at=min(moment, now), actor_type=actor_type,
                                      actor=staff if actor_type == "staff" else "",
                                      from_status=PATH[step - 1] if step else "", to_status=PATH[step]))
        if reach >= 2:
            pages = rnd.randint(1, 6)
            total = float(service.price * (pages if service.unit == "page" else 1) + (
                rnd.choice([0, 1100, 1450, 2200]) if service.kind == "notary" else 0))
            paid = reach >= 3 or rnd.random() < .2
            paid_on = created + timedelta(days=rnd.randint(0, 3))
            transaction = Transaction(
                date=created.strftime("%Y-%m-%d"), time=created.strftime("%H:%M"), user=staff,
                client_name=order.customer.name, phone=order.customer.phone, office_location="داخل المكتب",
                services=json.dumps([{"name": service.name, "price": total, "status": "تم الإنجاز" if reach == 6 else "قيد التنفيذ"}],
                                    ensure_ascii=False),
                quantity=1, total=total, payment_status="مدفوعة" if paid else "لاحقاً",
                payment_method=rnd.choice(["أونلاين", "أونلاين", "كاش"]), paid_amount=total if paid else 0.0,
                remaining_amount=0.0 if paid else total, paid_by=staff if paid else None,
                paid_date=min(paid_on, now).strftime("%Y-%m-%d") if paid else None,
                status="تم الإنجاز" if reach == 6 else "قيد التنفيذ", is_pending=not paid,
            )
            db.session.add(transaction)
            order.transaction = transaction
    month = start.replace(day=5)
    while month < now:
        for description, amount in (("Аренда офиса", 28000), ("Услуги нотариуса", rnd.randint(6000, 14000)),
                                    ("Курьерская служба", rnd.randint(2000, 5000))):
            db.session.add(ns["Expense"](date=month.strftime("%Y-%m-%d"), amount=amount, description=description,
                                         paid_by="office-admin"))
        month = (month + timedelta(days=32)).replace(day=5)
    for key, value in {"payee": "ООО «Глагол» (демо)", "inn": "7700000000", "kpp": "770001001",
                       "bank": "АО «Демо-Банк»", "bic": "044500000", "account": "40702810000000000000",
                       "corr_account": "30101810000000000000"}.items():
        db.session.merge(ns["SiteSetting"](key=key, value=value))
    ns["StaffAlert"].query.update({"is_read": True})
    db.session.commit()
    seed_crm(ns)


def seed_crm(ns, seed=11):
    """Fictitious leads, contact history, reminders and tags."""
    db, rnd = ns["db"], random.Random(seed)
    Note, FollowUp, Lead, User = ns["CustomerNote"], ns["FollowUp"], ns["Lead"], ns["User"]
    now, staff = datetime.utcnow(), User.query.filter(User.username.in_([name for name, _ in STAFF])).all()
    notes = [("call", "Уточнили срок перевода, клиента устраивает четверг."), ("note", "Просит присылать расчёт на почту."),
             ("meeting", "Забрал готовые документы в офисе, нужны ещё две копии."), ("message", "Отправлен список документов для апостиля.")]
    tasks = ["Перезвонить по расчёту", "Напомнить об оплате", "Уточнить написание имени", "Предложить нотариальное заверение"]
    customers = ns["Customer"].query.filter(ns["Customer"].email.like("client%@example.org")).order_by(ns["Customer"].id).all()
    for index, customer in enumerate(customers[:24]):
        for kind, body in rnd.sample(notes, rnd.randint(1, 3)):
            db.session.add(Note(customer_id=customer.id, kind=kind, body=body, author=rnd.choice(staff).username,
                                created_at=now - timedelta(days=rnd.randint(1, 60))))
        db.session.add(ns["CustomerTag"](customer_id=customer.id, name=rnd.choice(["Постоянный", "Нотариат", "Срочные заказы", "Бизнес"])))
        if index < 9:
            db.session.add(FollowUp(customer_id=customer.id, title=rnd.choice(tasks), created_by="office-manager",
                                    due_on=now.date() + timedelta(days=rnd.randint(-1, 6)), assignee_id=rnd.choice(staff).id))
    services = [service.name for service in ns["PUBLIC_SERVICES"].values()]
    states = ["new"] * 4 + ["contacted"] * 3 + ["offer"] * 3 + ["won"] * 3 + ["lost"] * 2
    for index, status in enumerate(states):
        lead = Lead(name=f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", phone=f"+7 (900) 000-09-{index:02d}", email=f"lead{index}@example.org",
                    service=rnd.choice(services), consent_version=ns["CONSENT_POLICY_VERSION"], source=rnd.choice(["phone", "visit", "site", "referral", "ads"]), status=status,
                    created_by="office-manager", created_at=now - timedelta(days=rnd.randint(0, 40)),
                    customer_id=customers[40 + index].id if status == "won" else None)
        db.session.add(lead)
        db.session.flush()
        if status in ("contacted", "offer"):
            db.session.add(Note(lead_id=lead.id, kind="call", author="office-manager", body="Рассказали о сроках и стоимости, ждёт решения."))
            db.session.add(FollowUp(lead_id=lead.id, title="Узнать решение", created_by="office-manager",
                                    due_on=now.date() + timedelta(days=rnd.randint(0, 5)), assignee_id=rnd.choice(staff).id))
    db.session.commit()
