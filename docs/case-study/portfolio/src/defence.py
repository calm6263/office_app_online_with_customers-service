"""Decisions write-up (defence file) in RU / EN / AR, one language per document. Usage: python defence.py <out dir>"""
import os, sys
import docx
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

from content import AI
from facts import COVERAGE, MEDIAN, P95, REQUESTS, TABLES, TESTS, USERS, strip_dates

OUTDIR = (sys.argv[1] if len(sys.argv) > 1 else os.path.expanduser('~/Desktop/portfoil/glagol')) + '/decisions'
TEAL, GREY, SHADE = RGBColor(0x0F, 0x76, 0x6E), RGBColor(0x47, 0x5D, 0x52), 'ecf6f0'

# Each decision: (title, why, trade-off, proof)
RU = dict(
 file='glagol-decisions-ru', font='Times New Roman', rtl=False, name='Глагол',
 title='Глагол — почему проект устроен именно так', sub='Пояснение к карточке проекта: ключевые решения, компромиссы и доказательства. Без кода.',
 ai_h='Использование ИИ', ai=AI['ru'],
 dec_h='Ключевые решения', labels=('Почему', 'Цена решения', 'Доказательство'),
 dec=[
  ('1. Одни правила заказа для сайта и приложения', 'Согласие, цена, оплата и доступ к файлам не могут разойтись между клиентами.', 'Общий слой функций сложнее, чем логика на каждой странице.', 'Сайт и API вызывают одни функции; тесты покрывают оба пути.'),
  ('2. CRM внутри системы, а не отдельный сервис', 'Клиенты, обращения, история общения, напоминания и заказы лежат в одной базе. Нет второй копии персональных данных.', 'Нет встроенной телефонии, как в больших CRM.', 'Заметки видят только сотрудники: это правило есть и в базе данных. Число запросов к базе проверяет отдельный тест.'),
  ('3. PostgreSQL вместо SQLite', 'Блокировки строк, ограничения CHECK, изоляция строк.', 'Нужен отдельный сервер базы (решено Docker).', 'Те же тесты на PostgreSQL сразу нашли четыре ошибки, которые SQLite скрывала.'),
  ('4. Row-level security для данных клиентов', 'Второй рубеж: ошибка в будущем коде не откроет чужой паспорт или диплом.', 'Роль пользователя передаётся базе с каждым запросом.', f'{TABLES} таблиц под защитой; отдельный набор тестов работает под ограниченной ролью.'),
  ('5. Работа только после согласия с ценой', 'Клиент видит расчёт и принимает его, просит изменить или отказывается. Споров о сумме меньше.', 'Один дополнительный шаг до начала работы.', 'Каждая версия расчёта сохраняется; если цена изменилась, принять прежнюю нельзя.'),
  ('6. Уведомление ЮKassa — только сигнал', 'Уведомление можно подделать, поэтому сервер читает статус платежа из API.', 'Один дополнительный запрос.', 'Проверено тестами с имитацией ЮKassa; потерянные уведомления находит фоновая сверка.'),
  ('7. Двухфакторный вход', 'Сотрудник видит документы всех клиентов: одного пароля мало. Для клиентов — по желанию.', 'Вход занимает на несколько секунд больше.', 'Код принимается один раз; блокировка хранится в базе, и новая сессия её не сбрасывает.'),
  ('8. Redis с запасным путём', 'Кэш ускорил страницу услуг с 400 до 28 мс, но его сбой не должен останавливать бюро.', 'Фрагменты страниц нужно подписывать.', 'Подменённый в Redis фрагмент не отображается (тест); без Redis-кэша сайт работает.'),
  ('9. Kubernetes и порядок релиза', 'Сначала миграции, затем права базы, затем приложение: новая версия не запускается на старой схеме.', 'kind — локальный кластер, а не production.', 'Релиз в кластере: 2 копии сайта, nginx, обработчик писем и резервные копии по расписанию; сайт отвечает 200.'),
  ('10. Резервные копии только шифрованные', 'В копии лежат документы клиентов.', 'Ключ нужно хранить отдельно.', 'Без ключа копия не создаётся; учебное восстановление вернуло те же данные.'),
  ('11. Мониторинг и нагрузка до запуска', 'Узкие места лучше найти самому, чем узнать о них от клиентов.', 'Дополнительные контейнеры на сервере.', f'{USERS} пользователей: {REQUESTS["ru"]} запросов без ошибок, медиана {MEDIAN} мс, 95% быстрее {P95} мс.'),
  ('12. LLM поясняет, каталог решает', 'Посетитель описывает задачу своими словами. Услуги и цены берутся из каталога, модель пишет только пояснение.', 'Модели нужна память сервера, поэтому она включается отдельно.', 'Предложения с выдуманной ценой или ссылкой удаляются; без модели работает поиск по словам.')],
 prob_h='Главные проблемы → решения', prob_cols=('Проблема', 'Решение', 'Результат'),
 prob=[('История клиента разбросана по заказам', 'CRM: карточка клиента', 'Всё на одной странице'),
       ('Цена «nan» проходила проверку и портила итог', 'Единая проверка сумм во всех формах', 'Такая сумма отклоняется'),
       ('Ссылка восстановления пароля попадала в журналы', 'Маскировка в журналах, токен убирается из адреса', '0 совпадений в журналах'),
       ('Иностранный номер превращался в неверный российский', 'Маска не трогает номера с «+»', '7 сценариев в браузере верны'),
       ('Обработчик писем мог остановиться незаметно', '«Пульс», проверка здоровья, алерт', 'Сбой виден сразу'),
       ('Резервная копия могла остаться открытой', 'Отказ без ключа, удаление при сбое', 'Только шифрованные файлы')],
 lim_h='Честные ограничения и следующие шаги',
 lim=['Нагрузка измерена на ноутбуке; цифры для сервера будут получены на сервере.',
      'Оплата ЮKassa проверена тестами с имитацией; перед запуском нужен прогон с ключами тестового магазина.',
      'LLM-ассистент проверен с имитацией сервера модели; скорость и качество настоящей модели ещё не измерены.',
      'Android-приложение проверено в виде веб-сборки, а не на телефоне.'],
)

EN = dict(
 file='glagol-decisions-en', font='Times New Roman', rtl=False, name='Glagol',
 title='Glagol — why the project is built this way', sub='Companion to the project card: key decisions, trade-offs and evidence. No code.',
 ai_h='Use of AI', ai=AI['en'],
 dec_h='Key decisions', labels=('Why', 'Cost', 'Evidence'),
 dec=[
  ('1. One set of order rules for the website and the app', 'Consent, price, payment and file access cannot differ between clients.', 'A shared layer of functions is harder to build than logic on each page.', 'The website and the API call the same functions; tests cover both paths.'),
  ('2. A CRM inside the system, not a separate service', 'Customers, leads, contact history, reminders and orders share one database. There is no second copy of personal data.', 'No built-in telephony, unlike large CRMs.', 'Only staff can see the notes: the database enforces this rule too. A separate test limits the number of queries.'),
  ('3. PostgreSQL instead of SQLite', 'Row locks, CHECK constraints, row isolation.', 'A separate database server is needed (solved with Docker).', 'The same tests on PostgreSQL at once found four errors that SQLite had hidden.'),
  ('4. Row-level security for customer data', 'A second line of defence: a future coding mistake will not expose someone else’s passport or diploma.', 'The user’s role is passed to the database with every request.', f'{TABLES} protected tables; a separate test suite runs under the restricted role.'),
  ('5. Work starts only after the price is approved', 'The customer sees the quote and accepts it, asks for a change or declines. Fewer disputes about money.', 'One extra step before the work starts.', 'Every quote version is kept; if the price has changed, the old one cannot be accepted.'),
  ('6. A YooKassa notification is only a signal', 'A notification can be forged, so the server reads the payment status from the API.', 'One extra request.', 'Covered by tests with a simulated YooKassa; a background check finds lost notifications.'),
  ('7. Two-factor login', 'Staff can see every customer’s documents: a password alone is not enough. Optional for customers.', 'Signing in takes a few seconds longer.', 'A code works once; the lockout is kept in the database, so a new session does not reset it.'),
  ('8. Redis with a fallback', 'The cache cut the services page from 400 to 28 ms, but its failure must not stop the office.', 'Page fragments have to be signed.', 'A fragment altered in Redis is not shown (tested); the website works without the Redis cache.'),
  ('9. Kubernetes and the release order', 'Migrations first, then database rights, then the app: a new version never starts on an old schema.', 'kind is a local cluster, not production.', 'A release in the cluster: 2 copies of the website, nginx, the e-mail worker and scheduled backups; the website answers 200.'),
  ('10. Backups are always encrypted', 'Backups contain customers’ documents.', 'The key has to be stored separately.', 'No key, no backup; a practice restore returned the same data.'),
  ('11. Monitoring and load testing before launch', 'It is better to find bottlenecks yourself than to hear about them from customers.', 'Extra containers on the server.', f'{USERS} users: {REQUESTS["en"]} requests with no errors, {MEDIAN} ms median, 95% under {P95} ms.'),
  ('12. The LLM explains, the catalogue decides', 'A visitor describes the task in plain words. Services and prices come from the catalogue; the model only writes the explanation.', 'The model needs server memory, so it is switched on separately.', 'Sentences with an invented price or a link are removed; without the model, plain-word search works.')],
 prob_h='Main problems → solutions', prob_cols=('Problem', 'Solution', 'Result'),
 prob=[('Customer history scattered across orders', 'CRM: a customer card', 'Everything on one page'),
       ('A price of “nan” passed the check and broke the total', 'One amount check for all forms', 'Such an amount is rejected'),
       ('The password-reset link got into the logs', 'Masked in logs, token removed from the address', '0 matches in the logs'),
       ('A foreign number turned into a wrong Russian one', 'The input mask leaves “+” numbers alone', '7 browser scenarios correct'),
       ('The e-mail worker could stop unnoticed', 'Heartbeat, health check, alert', 'A failure is visible at once'),
       ('A backup could be left unencrypted', 'Refused without a key, removed on failure', 'Encrypted files only')],
 lim_h='Honest limits and next steps',
 lim=['The load was measured on a laptop; server figures will be measured on a server.',
      'YooKassa payments are covered by tests with a simulated gateway; a run with test-shop keys is needed before launch.',
      'The LLM assistant was tested with a simulated model server; the speed and quality of a real model are not measured yet.',
      'The Android app was checked as a web build, not on a phone.'],
)

AR = dict(
 file='glagol-decisions-ar', font='Noto Naskh Arabic', rtl=True, name='غلاغول',
 title='غلاغول — لماذا بُني المشروع بهذا الشكل', sub='ملحق ببطاقة المشروع: القرارات الأساسية وثمنها ودليلها. بدون كود.',
 ai_h='استخدام الذكاء الاصطناعي', ai=AI['ar'],
 dec_h='القرارات الأساسية', labels=('لماذا', 'ثمن القرار', 'الدليل'),
 dec=[
  ('1. قواعد طلب واحدة للموقع والتطبيق', 'الموافقة والسعر والدفع والوصول إلى الملفات لا يمكن أن تختلف بين الواجهات.', 'طبقة مشتركة أصعب من وضع المنطق داخل كل صفحة.', 'الموقع وواجهة التطبيق يستدعيان الدوال نفسها، والاختبارات تغطي الطريقين.'),
  ('2. إدارة العملاء (CRM) داخل النظام وليست خدمة منفصلة', 'العملاء والمهتمون وسجل التواصل والتذكيرات والطلبات في قاعدة واحدة، فلا توجد نسخة ثانية من البيانات الشخصية.', 'لا يوجد هاتف مدمج كما في الأنظمة الكبيرة.', 'الملاحظات يراها الموظفون فقط، وقاعدة البيانات نفسها تفرض ذلك. واختبار خاص يراقب عدد الاستعلامات.'),
  ('3. قاعدة PostgreSQL بدل SQLite', 'قفل الصفوف، وقيود التحقق، وعزل الصفوف.', 'تحتاج خادم قاعدة بيانات مستقلاً (حُلّ بالحاويات).', 'الاختبارات نفسها على القاعدة الجديدة كشفت فوراً أربعة أخطاء كانت مخفية.'),
  ('4. عزل الصفوف لبيانات العملاء', 'خط دفاع ثانٍ: خطأ في كود مستقبلي لن يكشف جواز سفر أو شهادة شخص آخر.', 'دور المستخدم يُمرَّر إلى القاعدة مع كل طلب.', f'{TABLES} جدولاً محمياً، ومجموعة اختبارات مستقلة تعمل بدور محدود الصلاحيات.'),
  ('5. لا عمل قبل موافقة العميل على السعر', 'يرى العميل عرض السعر فيقبله أو يطلب تعديله أو يرفضه، فتقلّ الخلافات على المبلغ.', 'خطوة إضافية قبل بدء العمل.', 'كل نسخة من العرض محفوظة، وإذا تغيّر السعر فلا يمكن قبول السعر القديم.'),
  ('6. إشعار الدفع مجرد إشارة', 'الإشعار يمكن تزويره، لذلك يقرأ الخادم حالة الدفع من YooKassa مباشرة.', 'طلب إضافي واحد.', 'مغطى باختبارات تحاكي بوابة الدفع، ومراجعة في الخلفية تكتشف الإشعارات الضائعة.'),
  ('7. الدخول بخطوتين', 'الموظف يرى وثائق كل العملاء، فكلمة السر وحدها لا تكفي. وهو اختياري للعملاء.', 'الدخول أطول ببضع ثوانٍ.', 'الرمز يعمل مرة واحدة، والقفل محفوظ في القاعدة فلا تلغيه جلسة جديدة.'),
  ('8. ذاكرة Redis مع طريق احتياطي', 'خفّضت زمن صفحة الخدمات من 400 إلى 28 جزءاً من الألف من الثانية، لكن تعطلها يجب ألا يوقف المكتب.', 'أجزاء الصفحات تحتاج توقيعاً.', 'جزء معدَّل داخل الذاكرة لا يظهر (مختبر)، والموقع يعمل بدونها.'),
  ('9. كوبرنيتيس وترتيب الإطلاق', 'ترحيل القاعدة أولاً ثم صلاحياتها ثم التطبيق، فلا تعمل نسخة جديدة على قاعدة قديمة.', 'العنقود محلي وليس بيئة إنتاج.', 'إطلاق داخل العنقود: نسختان من الموقع ومعالج الرسائل ونسخ احتياطية مجدولة، والموقع يجيب بنجاح.'),
  ('10. نسخ احتياطية مشفّرة دائماً', 'النسخة تحتوي وثائق العملاء.', 'المفتاح يُحفظ في مكان منفصل.', 'بلا مفتاح لا تُنشأ نسخة، والاسترجاع التجريبي أعاد البيانات نفسها.'),
  ('11. المراقبة واختبار الضغط قبل الإطلاق', 'الأفضل أن نكتشف الاختناقات بأنفسنا لا من شكاوى العملاء.', 'حاويات إضافية على الخادم.', f'{USERS} مستخدماً: {REQUESTS["ar"]} طلباً بلا أخطاء، والزمن الوسطي {MEDIAN} جزءاً من الألف من الثانية، و95% أسرع من {P95}.'),
  ('12. النموذج اللغوي يشرح والكتالوج يقرر', 'الزائر يصف حاجته بكلماته. الخدمات والأسعار من الكتالوج، والنموذج يكتب الشرح فقط.', 'النموذج يحتاج ذاكرة على الخادم، لذلك يُشغَّل بشكل منفصل.', 'الجملة التي فيها سعر مخترع أو رابط تُحذف، وبدون النموذج يعمل البحث بالكلمات.')],
 prob_h='أهم المشاكل والحلول', prob_cols=('المشكلة', 'الحل', 'النتيجة'),
 prob=[('تاريخ العميل موزّع بين الطلبات', 'بطاقة العميل', 'كل شيء في صفحة واحدة'),
       ('سعر غير رقمي كان يمر من الفحص ويفسد المجموع', 'فحص موحّد للمبالغ في كل النماذج', 'هذا المبلغ يُرفض'),
       ('رابط استعادة كلمة السر كان يظهر في السجلات', 'إخفاؤه في السجلات وحذفه من العنوان', 'صفر تطابق في السجلات'),
       ('رقم أجنبي كان يتحول إلى رقم روسي خاطئ', 'القناع لا يغيّر الأرقام الدولية', '7 سيناريوهات صحيحة في المتصفح'),
       ('معالج الرسائل قد يتوقف دون أن يلاحظ أحد', 'نبض وفحص سلامة وتنبيه', 'العطل يظهر فوراً'),
       ('النسخة الاحتياطية قد تبقى غير مشفّرة', 'رفض بلا مفتاح، وحذف عند الفشل', 'ملفات مشفّرة فقط')],
 lim_h='حدود صريحة وخطوات قادمة',
 lim=['الضغط قيس على لابتوب، وأرقام الخادم ستُقاس على الخادم.',
      'الدفع مغطى باختبارات تحاكي البوابة، وقبل الإطلاق يلزم تشغيل بمفاتيح متجر تجريبي.',
      'المساعد الذكي اختُبر مع خادم نموذج محاكى، وسرعة النموذج الحقيقي وجودته لم تُقاسا بعد.',
      'تطبيق أندرويد فُحص كنسخة ويب وليس على هاتف.'],
)


def shade(cell, fill=SHADE):
    tcPr = cell._tc.get_or_add_tcPr(); s = OxmlElement('w:shd')
    s.set(qn('w:val'), 'clear'); s.set(qn('w:color'), 'auto'); s.set(qn('w:fill'), fill); tcPr.append(s)


def rtl_par(p, on):
    if on:
        pPr = p._p.get_or_add_pPr(); b = OxmlElement('w:bidi'); pPr.insert(0, b)


def run(p, text, L, size=10, bold=False, color=None, italic=False):
    if L['rtl'] and text:
        text = '\u200f' + text
    r = p.add_run(text); r.bold = bold; r.italic = italic; r.font.size = Pt(size); r.font.name = L['font']
    rPr = r._r.get_or_add_rPr(); fonts = rPr.find(qn('w:rFonts'))
    if fonts is None:
        fonts = OxmlElement('w:rFonts'); rPr.append(fonts)
    for a in ('w:ascii', 'w:hAnsi', 'w:cs'):
        fonts.set(qn(a), L['font'])
    if L['rtl']:
        rPr.append(OxmlElement('w:rtl'))
        cs = OxmlElement('w:szCs'); cs.set(qn('w:val'), str(size * 2)); rPr.append(cs)
        if bold:
            rPr.append(OxmlElement('w:bCs'))
    if color is not None:
        r.font.color.rgb = color
    return r


def para(doc_or_cell, text, L, **kw):
    p = doc_or_cell.add_paragraph(); rtl_par(p, L['rtl']); run(p, text, L, **kw)
    p.paragraph_format.space_after = Pt(kw.pop('after', 3)) if False else Pt(3)
    return p


def table(d, rows, L, widths, header=None, keep=False):
    t = d.add_table(rows=0, cols=len(widths)); t.style = 'Table Grid'
    if L['rtl']:
        tblPr = t._tbl.tblPr; b = OxmlElement('w:bidiVisual'); tblPr.append(b)
    if header:
        cells = t.add_row().cells
        for c, h in zip(cells, header):
            c.paragraphs[0].text = ''; rtl_par(c.paragraphs[0], L['rtl']); run(c.paragraphs[0], h, L, size=9.5, bold=True); shade(c)
    for r in rows:
        cells = t.add_row().cells
        for i, (c, v) in enumerate(zip(cells, r)):
            rtl_par(c.paragraphs[0], L['rtl']); run(c.paragraphs[0], v, L, size=9.5, bold=(i == 0 and not header))
            if i == 0 and not header:
                shade(c)
    t.autofit = False
    lay = OxmlElement('w:tblLayout'); lay.set(qn('w:type'), 'fixed'); t._tbl.tblPr.append(lay)
    for gc, w in zip(t._tbl.tblGrid.findall(qn('w:gridCol')), widths):
        gc.set(qn('w:w'), str(int(w * 567)))
    for i, row in enumerate(t.rows):
        trPr = row._tr.get_or_add_trPr(); trPr.append(OxmlElement('w:cantSplit'))
        for c, w in zip(row.cells, widths):
            c.width = Cm(w)
            if keep and i < len(t.rows) - 1:
                for pp in c.paragraphs:
                    pp.paragraph_format.keep_with_next = True
    return t


def heading(d, text, L, size=14):
    p = d.add_paragraph(); rtl_par(p, L['rtl']); p.paragraph_format.space_before = Pt(12); p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.keep_with_next = True
    run(p, text, L, size=size, bold=True, color=TEAL)


def build(L):
    d = docx.Document()
    s = d.sections[0]; s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2); s.top_margin = s.bottom_margin = Cm(1.8)
    if L['rtl']:
        sectPr = s._sectPr; b = OxmlElement('w:bidi'); sectPr.append(b)
    st = d.styles['Normal']; st.font.name = L['font']; st.font.size = Pt(10)
    p = d.add_paragraph(); rtl_par(p, L['rtl']); run(p, L['title'], L, size=18, bold=True)
    para(d, L['sub'], L, size=10, color=GREY, italic=not L['rtl'])
    heading(d, L['ai_h'], L)
    para(d, L['ai'], L, size=10)
    heading(d, L['dec_h'], L)
    for title, why, cost, proof in L['dec']:
        p = d.add_paragraph(); rtl_par(p, L['rtl']); p.paragraph_format.space_before = Pt(6); p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.keep_with_next = True
        run(p, title, L, size=10.5, bold=True)
        table(d, [(L['labels'][0], why), (L['labels'][1], cost), (L['labels'][2], proof)], L, [3.2, 13.8], keep=True)
    heading(d, L['prob_h'], L)
    table(d, L['prob'], L, [6, 6.5, 4.5], header=L['prob_cols'], keep=True)
    heading(d, L['lim_h'], L)
    for x in L['lim']:
        para(d, '— ' + x, L, size=10)
    d.core_properties.author = ''; d.core_properties.last_modified_by = ''; d.core_properties.title = L['name']
    path = f"{OUTDIR}/{L['file']}.docx"; d.save(path); strip_dates(path); return path


if __name__ == '__main__':
    os.makedirs(OUTDIR, exist_ok=True)
    for L in (RU, EN, AR):
        print(build(L))
