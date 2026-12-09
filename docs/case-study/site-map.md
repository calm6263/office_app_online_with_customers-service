# Карта страниц и маршрутов

Таблица получена **запросами к приложению**, а не вручную: каждая GET-страница открыта четырьмя ролями на временной базе (`guest` — посетитель, `customer` — клиент, `staff` — сотрудник, `admin` — администратор). Действия POST защищены теми же проверками, что и их страницы (покрыто тестами), и в таблице отмечены «·».

Обозначения: ✅ — страница открывается; ↪ — перенаправление на вход или в свой раздел; 401/403/404 — доступ закрыт; «·» — не GET или нужен особый параметр. API `/api/v1/*` работает по токену мобильного приложения (cookie сайта не принимаются — отсюда 401). `/healthz/*` и `/metrics` — внутренние: через nginx возвращают 404.

## Путь клиента

```mermaid
flowchart LR
    A[Главная / услуги / цены] --> B[Заявка: форма или окно заказа]
    B -->|согласие на обработку ПДн| C[Заявка получена]
    C --> D[Сотрудник: расчёт]
    D --> E{Клиент}
    E -->|принять| F[Оплата: онлайн / счёт / QR / офис]
    E -->|изменить| D
    E -->|отказаться| X[Отменён]
    F --> G[В работе: перевод, вычитка, верстка, заверение]
    G --> H[Готов] --> I[Выдача / доставка / скачивание]
```

## Работа офиса

```mermaid
flowchart LR
    S1[Вход сотрудника + код из приложения] --> S2[Доска заказов на планшете, обновление раз в 10 с]
    S2 --> S3[Назначение переводчика и срока]
    S3 --> S4[Расчёт по прайсу] --> S5[Этапы работы] --> S6[Готово, уведомление клиенту]
    A1[Администратор] --> A2[Отчёты, финансы, контент, пользователи, журнал безопасности]
```

## Все маршруты

| Path | Methods | guest | customer | staff | admin |
|---|---|---|---|---|---|
| `/` | GET | ✅ | ↪ | ↪ | ↪ |
| `/about` | GET | ✅ | ✅ | ✅ | ✅ |
| `/account/invoices` | GET | 404 | 404 | 404 | 404 |
| `/account/invoices/<int:invoice_id>` | GET | 404 | 404 | 404 | 404 |
| `/add_transaction` | POST | · | · | · | · |
| `/add_user` | POST | · | · | · | · |
| `/admin/` | GET | ↪ | ↪ | 403 | ✅ |
| `/admin/audit` | GET | ↪ | ↪ | 403 | ✅ |
| `/admin/audit/<int:entry_id>/undo` | POST | · | · | · | · |
| `/admin/companies/<int:company_id>/members` | GET,POST | ↪ | ↪ | 403 | 404 |
| `/admin/content/<entity>` | GET | · | · | · | · |
| `/admin/content/<entity>/<int:item_id>` | GET,POST | · | · | · | · |
| `/admin/content/<entity>/<int:item_id>/delete` | POST | · | · | · | · |
| `/admin/content/<entity>/new` | GET,POST | · | · | · | · |
| `/admin/homepage-banner` | GET,POST | 403 | 403 | 403 | ✅ |
| `/admin/invoices` | GET,POST | ↪ | ↪ | 403 | ✅ |
| `/admin/invoices/<int:invoice_id>` | GET | ↪ | ↪ | 403 | 404 |
| `/admin/invoices/<int:invoice_id>/paid` | POST | · | · | · | · |
| `/admin/messages` | GET,POST | ↪ | ↪ | 403 | ✅ |
| `/admin/orders` | GET | ↪ | ↪ | 403 | ✅ |
| `/admin/orders/<int:order_id>` | GET | ↪ | ↪ | 403 | ✅ |
| `/admin/reports` | GET | ↪ | ↪ | 403 | ✅ |
| `/admin/reports.csv` | GET | ↪ | ↪ | 403 | ✅ |
| `/admin/settings` | GET,POST | ↪ | ↪ | 403 | ✅ |
| `/api/v1/auth/2fa` | POST | · | · | · | · |
| `/api/v1/auth/2fa/resend` | POST | · | · | · | · |
| `/api/v1/auth/login` | POST | · | · | · | · |
| `/api/v1/auth/logout` | POST | · | · | · | · |
| `/api/v1/auth/refresh` | POST | · | · | · | · |
| `/api/v1/catalog` | GET | ✅ | ✅ | ✅ | ✅ |
| `/api/v1/me` | GET | 401 | 401 | 401 | 401 |
| `/api/v1/openapi.json` | GET | ✅ | ✅ | ✅ | ✅ |
| `/api/v1/orders` | GET | 401 | 401 | 401 | 401 |
| `/api/v1/orders` | POST | · | · | · | · |
| `/api/v1/orders/<int:order_id>` | GET | 401 | 401 | 401 | 401 |
| `/api/v1/orders/<int:order_id>/payment` | POST | · | · | · | · |
| `/api/v1/orders/<int:order_id>/payment/refresh` | POST | · | · | · | · |
| `/api/v1/orders/<int:order_id>/quote/accept` | POST | · | · | · | · |
| `/api/v1/orders/<int:order_id>/quote/change` | POST | · | · | · | · |
| `/api/v1/orders/<int:order_id>/quote/reject` | POST | · | · | · | · |
| `/api/v1/orders/<int:order_id>/result` | GET | 401 | 401 | 401 | 401 |
| `/business` | GET | ✅ | ✅ | ✅ | ✅ |
| `/cities/<slug>` | GET | ✅ | ✅ | ✅ | ✅ |
| `/complete_service/<int:transaction_id>/<service_name>` | POST | · | · | · | · |
| `/complete_transaction/<int:transaction_id>` | POST | · | · | · | · |
| `/contacts` | GET | ✅ | ✅ | ✅ | ✅ |
| `/create_transaction_from_request/<int:request_id>` | GET | ↪ | ↪ | ✅ | ✅ |
| `/customer_dashboard` | GET | ↪ | ✅ | ↪ | ↪ |
| `/customer_login` | GET,POST | ↪ | ↪ | ↪ | ↪ |
| `/customer_logout` | POST | · | · | · | · |
| `/customer_register` | GET,POST | ✅ | ✅ | ✅ | ✅ |
| `/delete_expense/<int:expense_id>` | POST | · | · | · | · |
| `/delete_file/<int:file_id>` | POST | · | · | · | · |
| `/delete_transaction/<int:transaction_id>` | POST | · | · | · | · |
| `/delete_user/<int:user_id>` | POST | · | · | · | · |
| `/edit_transaction/<int:transaction_id>` | GET,POST | ↪ | ↪ | 404 | 404 |
| `/employee/requests` | GET | ↪ | ↪ | ✅ | ✅ |
| `/employee/requests/<int:request_id>/advance` | POST | · | · | · | · |
| `/export_excel` | GET | ↪ | ↪ | ↪ | ✅ |
| `/export_pdf` | GET | ↪ | ↪ | ↪ | ✅ |
| `/faq` | GET | ✅ | ✅ | ✅ | ✅ |
| `/forgot-password` | GET,POST | ✅ | ✅ | ✅ | ✅ |
| `/get_expense/<int:expense_id>` | GET | 403 | 403 | 403 | 404 |
| `/healthz` | GET | ✅ | ✅ | ✅ | ✅ |
| `/healthz/spend` | GET | ✅ | ✅ | ✅ | ✅ |
| `/healthz/worker` | GET | 503 | 503 | 503 | 503 |
| `/homepage-banner/image` | GET | 404 | 404 | 404 | 404 |
| `/language` | POST | · | · | · | · |
| `/login` | GET,POST | ✅ | ✅ | ✅ | ✅ |
| `/logout` | POST | · | · | · | · |
| `/main` | GET | ↪ | ↪ | ✅ | ✅ |
| `/manage_users` | GET | ↪ | ↪ | ↪ | ✅ |
| `/mark_notification_read/<int:notification_id>` | POST | · | · | · | · |
| `/new_service_request` | GET,POST | ✅ | ✅ | ✅ | ✅ |
| `/news` | GET | ✅ | ✅ | ✅ | ✅ |
| `/news/<slug>` | GET | ✅ | ✅ | ✅ | ✅ |
| `/notifications` | GET | ↪ | ↪ | ✅ | ✅ |
| `/payment-delivery` | GET | ✅ | ✅ | ✅ | ✅ |
| `/payments/yookassa/webhook` | POST | · | · | · | · |
| `/prices` | GET | ✅ | ✅ | ✅ | ✅ |
| `/print_transaction/<int:transaction_id>` | GET | ↪ | ↪ | 404 | 404 |
| `/privacy` | GET | ✅ | ✅ | ✅ | ✅ |
| `/request-attachments/<int:file_id>` | GET | 404 | 404 | 404 | 404 |
| `/requests/<int:request_id>/accept-quote` | POST | · | · | · | · |
| `/requests/<int:request_id>/pay` | POST | · | · | · | · |
| `/requests/<int:request_id>/payment-return` | GET | 404 | 404 | 404 | 404 |
| `/requests/<int:request_id>/reject-quote` | POST | · | · | · | · |
| `/requests/<int:request_id>/request-change` | POST | · | · | · | · |
| `/requests/<int:request_id>/result` | GET | 404 | 404 | 404 | 404 |
| `/requests/<int:request_id>/revise-quote` | POST | · | · | · | · |
| `/requests/<int:request_id>/work-stage` | POST | · | · | · | · |
| `/reset-password` | GET,POST | ↪ | ↪ | ↪ | ↪ |
| `/reset-password/<token>` | GET | · | · | · | · |
| `/review_transactions` | GET | ↪ | ↪ | ✅ | ✅ |
| `/robots.txt` | GET | ✅ | ✅ | ✅ | ✅ |
| `/save_expense` | POST | · | · | · | · |
| `/save_transaction_from_request/<int:request_id>` | POST | · | · | · | · |
| `/search` | GET | ✅ | ✅ | ✅ | ✅ |
| `/security` | GET | ↪ | ✅ | ✅ | ✅ |
| `/security/admin/reset-customer` | POST | · | · | · | · |
| `/security/admin/reset/<int:user_id>` | POST | · | · | · | · |
| `/security/cancel` | POST | · | · | · | · |
| `/security/confirm` | POST | · | · | · | · |
| `/security/setup` | GET,POST | ↪ | ↪ | ↪ | ↪ |
| `/security/verify` | GET,POST | ↪ | ↪ | ↪ | ↪ |
| `/services` | GET | ✅ | ✅ | ✅ | ✅ |
| `/services/<slug>` | GET | ✅ | ✅ | ✅ | ✅ |
| `/sitemap.xml` | GET | ✅ | ✅ | ✅ | ✅ |
| `/staff/<any(customers, leads):target>/<int:target_id>/follow-ups` | POST | · | · | · | · |
| `/staff/<any(customers, leads):target>/<int:target_id>/notes` | POST | · | · | · | · |
| `/staff/alerts/read` | POST | · | · | · | · |
| `/staff/board.json` | GET | ↪ | ↪ | ✅ | ✅ |
| `/staff/board` | GET | ↪ | ↪ | ✅ | ✅ |
| `/staff/customers/<int:customer_id>/tags` | POST | · | · | · | · |
| `/staff/customers/<int:customer_id>` | GET | ↪ | ↪ | ✅ | ✅ |
| `/staff/customers` | GET,POST | ↪ | ↪ | ✅ | ✅ |
| `/staff/follow-ups/<int:follow_up_id>/done` | POST | · | · | · | · |
| `/staff/follow-ups` | GET | ↪ | ↪ | ✅ | ✅ |
| `/staff/leads/<int:lead_id>/delete` | POST | · | · | · | · |
| `/staff/leads/<int:lead_id>/status` | POST | · | · | · | · |
| `/staff/leads/<int:lead_id>` | GET | ↪ | ↪ | 404 | 404 |
| `/staff/leads/new` | POST | · | · | · | · |
| `/staff/leads` | GET,POST | ↪ | ↪ | ✅ | ✅ |
| `/staff/notes/<int:note_id>/delete` | POST | · | · | · | · |
| `/staff/orders/<int:order_id>/assign` | POST | · | · | · | · |
| `/staff/tasks` | GET | ↪ | ↪ | ✅ | ✅ |
| `/transaction-attachments/<int:file_id>` | GET | 404 | 404 | 404 | 404 |
| `/transaction_files/<int:transaction_id>` | GET | ↪ | ↪ | ✅ | ✅ |
| `/update_to_paid/<int:transaction_id>` | POST | · | · | · | · |
| `/update_user/<int:user_id>` | POST | · | · | · | · |
| `/view_request/<int:request_id>` | GET | ↪ | ✅ | ✅ | ✅ |
