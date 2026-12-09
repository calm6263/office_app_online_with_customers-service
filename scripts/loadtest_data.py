"""Fictitious customers for capacity tests: phones +7 (999) 9xx-xx-xx, two orders each, no two-step login.
The password comes from LOADTEST_PASSWORD; never run this on a production database."""

import random


def seed_loadtest(ns, password, customers=200, seed=11):
    db, Customer, ServiceRequest = ns["db"], ns["Customer"], ns["ServiceRequest"]
    RequestWorkflow, RequestLocation = ns["RequestWorkflow"], ns["RequestLocation"]
    rnd = random.Random(seed)
    hashed = ns["generate_password_hash"](password)
    services = [s for s in ns["PUBLIC_SERVICES"].values() if not s.translation] or list(ns["PUBLIC_SERVICES"].values())
    created = 0
    for index in range(customers):
        phone = f"+7 (999) 9{index // 10000 % 10}{index // 1000 % 10}-{index // 100 % 10}{index // 10 % 10}-{index % 10}0"
        if Customer.query.filter_by(phone=phone).first():
            continue
        customer = Customer(name=f"Нагрузка {index}", phone=phone, email=f"load{index}@example.org", password=hashed)
        db.session.add(customer)
        for _ in range(2):
            order = ServiceRequest(customer=customer, service_type=rnd.choice(services).name, status="جديد")
            order.workflow = RequestWorkflow(contact_name=customer.name, contact_email=customer.email,
                                             contact_phone=phone, delivery="pickup")
            order.location = RequestLocation(city="moscow")
            db.session.add(order)
        created += 1
        if created % 50 == 0:
            db.session.commit()
    db.session.commit()
    return created
