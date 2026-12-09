"""Serve a local portfolio demo backed by a disposable SQLite database."""

import argparse
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from werkzeug.security import generate_password_hash


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=5055)
    args = parser.parse_args()

    with TemporaryDirectory(prefix="office-portfolio-") as directory:
        root = Path(directory)
        os.environ["OFFICE_DATABASE_URI"] = f"sqlite:///{root / 'office.db'}"
        os.environ["OFFICE_LOG_FILE"] = ""
        os.environ.pop("OFFICE_SECRET_KEY", None)
        os.environ.pop("OFFICE_SECURE_COOKIES", None)
        # Demo requests must never reach a configured merchant account.
        os.environ.pop("YOOKASSA_SHOP_ID", None)
        os.environ.pop("YOOKASSA_SECRET_KEY", None)
        # Demo contacts are fictitious placeholders.
        os.environ.setdefault("OFFICE_CONTACT_PHONE", "+7 (495) 000-00-00")
        os.environ.setdefault("OFFICE_CONTACT_EMAIL", "info@glagol.example")

        from office_app_online.app import (
            Customer, RequestLanguages, RequestWorkflow, ServiceRequest, User, app, db,
        )

        shutil.copytree(app.static_folder, root / "static",
                        ignore=shutil.ignore_patterns("transaction_files", "reports", "*.map"))
        app.static_folder = str(root / "static")
        app.config["UPLOAD_FOLDER"] = str(root / "private_uploads" / "transaction_files")
        app.config["PORTFOLIO_DEMO"] = True

        with app.app_context():
            db.create_all()
            password = generate_password_hash("portfolio-local")
            customer = Customer(
                name="Клиент демо", phone="+1 202 555 0143",
                email="customer@example.org", password=password,
            )
            db.session.add_all([
                customer,
                User(username="office-admin", role="admin", password=password),
            ])
            examples = [
                ("ترجمة مستندات", "جديد", ["ar", "ru"], ["en", "fr"],
                 "Перевод справок и подтверждающих документов для учебной программы."),
                ("ترجمة دبلوم (بدون ختم طبق الأصل)", "قيد المعالجة", ["ru"], ["en"],
                 "Перевод диплома и приложения для подачи в учебное заведение."),
                ("ترجمة باسبور", "مكتمل", ["tr"], ["ru"],
                 "Перевод страницы с данными для оформления заявления."),
            ]
            for days_ago, (service, status, sources, targets, description) in enumerate(examples):
                db.session.add(ServiceRequest(
                    customer=customer, service_type=service, status=status,
                    description=description, request_date=datetime.now() - timedelta(days=days_ago),
                    languages=RequestLanguages(source_codes=sources, target_codes=targets),
                    workflow=RequestWorkflow(
                        contact_name=customer.name, contact_phone=customer.phone,
                        contact_email=customer.email, delivery="pickup",
                    ),
                ))
            db.session.commit()
            from office_app_online import app as app_module
            from scripts.demo_data import seed_demo
            seed_demo(vars(app_module) | {"generate_password_hash": generate_password_hash})

        app.run(host="127.0.0.1", port=args.port, debug=False)


if __name__ == "__main__":
    main()
