"""Full defence in RU / EN / AR: likely interview questions with answers. Usage: python interview.py <out dir>"""
import os

import docx
from docx.shared import Cm, Pt
from docx.oxml import OxmlElement

from defence import AR, EN, OUTDIR, RU, heading, para, rtl_par, run
from facts import MEDIAN, P95, REQUESTS, TABLES, USERS, strip_dates

# Each group: title (ru, en, ar) and questions: (question, answer) in the same three languages
QA = [
 (('О проекте', 'The project', 'عن المشروع'), [
  (('Расскажите о проекте за минуту.', 'Describe the project in one minute.', 'صف المشروع في دقيقة.'),
   ('Это система для бюро переводов. Клиент оставляет заявку с документами, получает расчёт, соглашается с ценой, платит и видит этапы работы. Офис в той же системе ведёт заказы, клиентов и деньги. Есть сайт на трёх языках и Android-приложение.',
    'It is a system for a translation office. A customer sends an order with documents, gets a quote, accepts the price, pays and follows the stages. The office runs its orders, customers and money in the same system. There is a website in three languages and an Android app.',
    'نظام لمكتب ترجمة. يرسل العميل طلباً مع وثائقه، ويصله عرض السعر فيوافق عليه ويدفع ويتابع المراحل. والمكتب يدير الطلبات والعملاء والمال في النظام نفسه. وله موقع بثلاث لغات وتطبيق أندرويد.')),
  (('Почему Flask, а не Django?', 'Why Flask and not Django?', 'لماذا Flask وليس Django؟'),
   ('Прототип уже был на Flask. Я решил улучшать его по частям, а не переписывать всё заново. Цена решения: панель администратора, защиту форм и роли пришлось делать самим, в Django многое из этого готово.',
    'The prototype was already in Flask. I chose to improve it step by step instead of rewriting everything. The cost: the admin panel, form protection and roles had to be built, while Django has much of this ready.',
    'النموذج الأول كان مكتوباً بـ Flask، فقررت تحسينه خطوة خطوة بدل إعادة كتابته من الصفر. وثمن ذلك أن لوحة الإدارة وحماية النماذج والأدوار احتاجت إلى بناء، بينما يأتي كثير منها جاهزاً في Django.')),
  (('Как вы использовали ИИ?', 'How did you use AI?', 'كيف استخدمت الذكاء الاصطناعي؟'),
   ('ИИ помогал в анализе и поиске ошибок и написал часть кода. Требования и решения — мои, результат проверялся тестами и вручную.',
    'AI helped with analysis and finding errors and wrote some of the code. The requirements and decisions are mine; the result was checked with tests and by hand.',
    'ساعد في التحليل والبحث عن الأخطاء وكتب جزءاً من الكود. المتطلبات والقرارات لي، والنتيجة فُحصت بالاختبارات ويدوياً.'))]),
 (('Данные и безопасность', 'Data and security', 'البيانات والأمان'), [
  (('Как база узнаёт, какой клиент делает запрос?', 'How does the database know which customer is asking?', 'كيف تعرف قاعدة البيانات أي عميل يطلب؟'),
   ('В начале каждой транзакции приложение передаёт базе роль и номер клиента. Эти значения живут только до конца транзакции, поэтому не попадают к следующему пользователю соединения. Если их нет, база не показывает ни одной строки заказов.',
    'At the start of every transaction the app passes the role and the customer number to the database. The values live only until the transaction ends, so they never reach the next user of the connection. Without them the database shows no order rows at all.',
    'في بداية كل معاملة يرسل التطبيق إلى القاعدة دور المستخدم ورقم العميل. وتنتهي هذه القيم بانتهاء المعاملة، فلا تصل إلى المستخدم التالي للاتصال نفسه. وبدونها لا تعرض القاعدة أي طلب.')),
  (('Зачем правила в базе, если приложение и так проверяет владельца?', 'Why rules in the database if the app already checks the owner?', 'لماذا القواعد داخل القاعدة والتطبيق يفحص المالك أصلاً؟'),
   (f'Это второй рубеж. Если в новом коде забудут проверку, база всё равно не отдаст чужой заказ. Защищены {TABLES} таблицы, а приложение работает под ролью, которая не может обойти эти правила.',
    f'It is a second line of defence. If new code forgets the check, the database still refuses someone else’s order. {TABLES} tables are protected, and the app uses a role that cannot bypass the rules.',
    f'هي خط دفاع ثانٍ. إن نسي كود جديد الفحص، ترفض القاعدة إظهار طلب شخص آخر. عدد الجداول المحمية {TABLES}، والتطبيق يعمل بدور لا يستطيع تجاوز القواعد.')),
  (('Как устроен двухфакторный вход?', 'How does the two-factor login work?', 'كيف يعمل الدخول بخطوتين؟'),
   ('После пароля нужен код из приложения. Каждый код принимается один раз. После десяти ошибок второй шаг блокируется на 15 минут; счётчик хранится в базе, поэтому новая сессия его не сбросит. Секреты зашифрованы, от резервных кодов хранятся только хеши.',
    'After the password, a code from an app is required. Each code works once. Ten wrong codes lock the second step for 15 minutes; the counter is in the database, so a new session does not reset it. Secrets are encrypted, and only hashes of recovery codes are stored.',
    'بعد كلمة السر يُطلب رمز من تطبيق، وكل رمز يعمل مرة واحدة. بعد عشر محاولات خاطئة تُقفل الخطوة الثانية 15 دقيقة، والعدّاد محفوظ في القاعدة فلا تصفّره جلسة جديدة. المفاتيح السرية مشفّرة، والرموز الاحتياطية تُحفظ كبصمات فقط.')),
  (('Что если украдут токен мобильного приложения?', 'What if a mobile app token is stolen?', 'ماذا لو سُرق رمز دخول التطبيق؟'),
   ('Токен доступа живёт 15 минут. Токен обновления меняется при каждом использовании; если старый применят ещё раз, вся цепочка отзывается. В базе лежат только хеши токенов.',
    'The access token lives for 15 minutes. The refresh token changes on every use; if an old one is used again, the whole chain is revoked. The database stores only token hashes.',
    'رمز الوصول يعيش 15 دقيقة. ورمز التجديد يتغير مع كل استخدام، فإن استُخدم رمز قديم مرة ثانية تُلغى السلسلة كلها. والقاعدة تحفظ بصمات الرموز فقط.'))]),
 (('Заказы и оплата', 'Orders and payments', 'الطلبات والدفع'), [
  (('Клиент принимает цену, а сотрудник в ту же секунду её меняет. Что будет?', 'A customer accepts a price while a staff member changes it. What happens?', 'العميل يقبل السعر والموظف يغيّره في اللحظة نفسها. ماذا يحدث؟'),
   ('Изменения денег выполняются по одному: второй запрос ждёт первый. Затем сервер сравнивает цену, которую видел клиент, с текущей. Если они разные, клиент смотрит новый расчёт. Раньше эта блокировка работала только в SQLite; ошибку нашли и закрыли тестом на PostgreSQL.',
    'Money changes run one at a time: the second request waits for the first. Then the server compares the price the customer saw with the current one. If they differ, the customer reviews the new quote. This lock used to work only in SQLite; the bug was found and covered by a PostgreSQL test.',
    'تغييرات المال تُنفَّذ واحداً بعد الآخر، فينتظر الطلب الثاني انتهاء الأول. ثم يقارن الخادم السعر الذي رآه العميل بالسعر الحالي، فإن اختلفا راجع العميل العرض الجديد. كان هذا القفل يعمل في SQLite فقط، ثم اكتُشف الخطأ وغُطّي باختبار على PostgreSQL.')),
  (('Почему вы не доверяете уведомлению об оплате?', 'Why do you not trust the payment notification?', 'لماذا لا تثق بإشعار الدفع؟'),
   ('Его может отправить кто угодно. Сервер берёт из него только номер платежа и спрашивает статус у ЮKassa. Затем сверяет сумму, валюту и номер попытки.',
    'Anyone can send one. The server takes only the payment number from it and asks YooKassa for the status. Then it checks the amount, the currency and the attempt number.',
    'لأن أي شخص يستطيع إرساله. يأخذ الخادم منه رقم الدفعة فقط، ويسأل YooKassa عن حالتها، ثم يطابق المبلغ والعملة ورقم المحاولة.')),
  (('А если уведомление не пришло?', 'What if the notification never arrives?', 'وماذا لو لم يصل الإشعار؟'),
   ('Фоновый процесс примерно раз в десять минут проверяет незавершённые платежи в ЮKassa и обновляет заказ.',
    'About every ten minutes a background process checks unfinished payments with YooKassa and updates the order.',
    'كل عشر دقائق تقريباً يراجع معالج في الخلفية المدفوعات غير المكتملة لدى YooKassa ويحدّث الطلب.')),
  (('Клиент дважды нажал «Отправить» или «Оплатить». Будет два заказа?', 'A customer clicks “Send” or “Pay” twice. Are there two orders?', 'ضغط العميل «إرسال» أو «دفع» مرتين. هل يصبح لديه طلبان؟'),
   ('Нет. У каждой формы заказа есть одноразовый ключ: повторная отправка возвращает первый заказ. У оплаты тоже есть ключ, и ЮKassa не создаёт второй платёж.',
    'No. Every order form has a one-time key: a repeated submission returns the first order. Payments have a key too, so YooKassa does not create a second payment.',
    'لا. لكل نموذج طلب مفتاح يُستخدم مرة واحدة، فالإرسال المكرر يعيد الطلب الأول. وللدفع مفتاح أيضاً، فلا تنشئ YooKassa دفعة ثانية.'))]),
 (('Скорость и надёжность', 'Speed and reliability', 'السرعة والاعتمادية'), [
  (('Как страница услуг ускорилась с 400 до 28 мс?', 'How did the services page go from 400 to 28 ms?', 'كيف انخفض زمن صفحة الخدمات من 400 إلى 28 جزءاً من الألف من الثانية؟'),
   ('Готовый фрагмент страницы хранится в Redis и не собирается заново. В нём нет личных данных. При изменении каталога меняется версия, и старый фрагмент больше не используется.',
    'The finished part of the page is kept in Redis instead of being built again. It holds no personal data. When the catalogue changes, its version changes and the old part is no longer used.',
    'الجزء الجاهز من الصفحة يُحفظ في Redis بدل بنائه كل مرة، وليس فيه بيانات شخصية. وعند تغيير الكتالوج يتغير رقم نسخته، فلا يُستخدم الجزء القديم.')),
  (('Что будет, если Redis остановится?', 'What happens if Redis stops?', 'ماذا يحدث إن توقف Redis؟'),
   ('Сайт продолжит работать, но медленнее: страницы собираются заново. Ограничение частоты запросов временно считается в памяти каждого процесса, то есть менее точно.',
    'The site keeps working, only slower: pages are built again. Request limits are counted in the memory of each process for a while, so they are less exact.',
    'يستمر الموقع في العمل لكن أبطأ، لأن الصفحات تُبنى من جديد. وتُحسب حدود الطلبات مؤقتاً في ذاكرة كل عملية على حدة، فتكون أقل دقة.')),
  (('Сколько пользователей выдержит система?', 'How many users can it handle?', 'كم مستخدماً يتحمل النظام؟'),
   (f'На ноутбуке {USERS} одновременных пользователей: {REQUESTS["ru"]} запроса без ошибок, медиана {MEDIAN} мс, 95% быстрее {P95} мс. При 200 ошибок тоже не было, но ответы стали заметно медленнее. Самая тяжёлая операция — проверка пароля при входе. На сервере нужно измерить заново.',
    f'On a laptop, {USERS} concurrent users: {REQUESTS["en"]} requests with no errors, {MEDIAN} ms median, 95% under {P95} ms. With 200 there were still no errors, but responses became clearly slower. The heaviest operation is the password check at sign-in. A real server has to be measured again.',
    f'على لابتوب: {USERS} مستخدماً في الوقت نفسه، و{REQUESTS["ar"]} طلباً بلا أخطاء، والزمن الوسطي {MEDIAN} جزءاً من الألف من الثانية، و95% أسرع من {P95}. ومع 200 مستخدم لم تظهر أخطاء لكن الردود صارت أبطأ بوضوح. أثقل عملية هي فحص كلمة السر عند الدخول. والخادم الحقيقي يحتاج إلى قياس جديد.')),
  (('Как вы узнаете, что письма клиентам перестали уходить?', 'How do you find out that customer e-mails have stopped?', 'كيف تعرف أن رسائل العملاء توقفت؟'),
   ('Письмо сначала записывается в базу вместе со сменой статуса, поэтому не теряется. Отправляет его фоновый процесс, до пяти попыток. Процесс регулярно отмечается в базе; если отметок нет, срабатывает оповещение.',
    'A message is first saved in the database together with the status change, so it is not lost. A background process sends it, with up to five attempts. The process regularly leaves a mark in the database; if the marks stop, an alert fires.',
    'تُحفظ الرسالة أولاً في القاعدة مع تغيير حالة الطلب فلا تضيع، ثم يرسلها معالج في الخلفية بخمس محاولات كحد أقصى. ويسجل المعالج نبضه في القاعدة بانتظام، فإن توقف النبض صدر تنبيه.'))]),
 (('Запуск и эксплуатация', 'Release and operations', 'الإطلاق والتشغيل'), [
  (('Что будет, если обновление базы при релизе не удалось?', 'What happens if the database update fails during a release?', 'ماذا لو فشل تحديث القاعدة أثناء الإطلاق؟'),
   ('Релиз останавливается, новая версия не запускается, прежняя продолжает работать. Обновление, которое слишком долго ждёт блокировку, прерывается само. Чтобы старая версия не сломалась, новые поля сначала добавляют, а старые удаляют только в следующем релизе.',
    'The release stops, the new version does not start and the old one keeps working. An update that waits too long for a lock cancels itself. To keep the old version working, new columns are added first and old ones are removed only in a later release.',
    'يتوقف الإطلاق ولا تبدأ النسخة الجديدة، وتستمر القديمة في العمل. والتحديث الذي ينتظر القفل طويلاً يلغي نفسه. وحتى لا تتعطل النسخة القديمة تُضاف الحقول الجديدة أولاً، ولا تُحذف القديمة إلا في إطلاق لاحق.')),
  (('Зачем Kubernetes небольшому бюро?', 'Why Kubernetes for a small office?', 'لماذا Kubernetes لمكتب صغير؟'),
   ('Одному бюро хватит Docker Compose, и он тоже готов. Kubernetes я добавил, чтобы показать обновление без остановки и порядок релиза. Он запускался на локальном кластере, а не в продакшене.',
    'Docker Compose is enough for one office, and it is ready too. I added Kubernetes to show updates without downtime and the release order. It ran on a local cluster, not in production.',
    'مكتب واحد يكفيه Docker Compose وهو جاهز أيضاً. أضفت Kubernetes لعرض التحديث دون توقف وترتيب الإطلاق، وقد عمل على عنقود محلي وليس في بيئة إنتاج.'))]),
 (('LLM-ассистент и слабые места', 'LLM assistant and weak points', 'المساعد الذكي ونقاط الضعف'), [
  (('Что если модель выдумает цену или услугу?', 'What if the model invents a price or a service?', 'ماذا لو اخترع النموذج سعراً أو خدمة؟'),
   ('Карточки услуг и цены приходят из каталога, а не от модели. Предложение с ценой, которой нет в каталоге, или со ссылкой удаляется до показа. У модели нет доступа к заказам и клиентам. Проверено с имитацией сервера модели; настоящая модель ещё не запускалась.',
    'Service cards and prices come from the catalogue, not from the model. A sentence with a price that is not in the catalogue, or with a link, is removed before it is shown. The model has no access to orders or customers. This was tested with a simulated model server; a real model has not been run yet.',
    'بطاقات الخدمات والأسعار تأتي من الكتالوج وليس من النموذج. والجملة التي فيها سعر غير موجود في الكتالوج أو رابط تُحذف قبل عرضها. ولا يصل النموذج إلى الطلبات ولا العملاء. اختُبر ذلك مع خادم نموذج محاكى، ولم يُشغَّل نموذج حقيقي بعد.')),
  (('Что в проекте слабее всего и что вы сделаете дальше?', 'What is the weakest part, and what comes next?', 'ما أضعف نقطة في المشروع وما الخطوة التالية؟'),
   ('Система ещё не работала на реальном сервере с реальными клиентами. Оплату нужно проверить с тестовым магазином, приложение — на телефоне, а копии хранить и вне сервера. В коде главный файл слишком большой: я разделю его на модули.',
    'The system has not run on a real server with real customers yet. Payments need a test shop, the app needs a real phone, and backups should also be kept off the server. In the code, the main file is too large: I would split it into modules.',
    'لم يعمل النظام بعد على خادم حقيقي بعملاء حقيقيين. يجب تجربة الدفع بمتجر تجريبي، والتطبيق على هاتف، وحفظ النسخ الاحتياطية خارج الخادم أيضاً. وفي الكود، الملف الرئيسي كبير جداً وسأقسمه إلى وحدات.'))]),
]
TITLES = [(RU, 'Глагол — вопросы и ответы для защиты проекта', 'Для подготовки к собеседованию. Ответы соответствуют коду и измерениям.'),
          (EN, 'Glagol — questions and answers for the project defence', 'For interview preparation. The answers match the code and the measurements.'),
          (AR, 'غلاغول — أسئلة وأجوبة للدفاع عن المشروع', 'للتحضير للمقابلة. الأجوبة مطابقة للكود وللقياسات.')]


def build(index):
    L, title, sub = TITLES[index]
    d = docx.Document()
    s = d.sections[0]
    s.page_width, s.page_height = Cm(21), Cm(29.7)
    s.left_margin = s.right_margin = Cm(2)
    s.top_margin = s.bottom_margin = Cm(1.8)
    if L['rtl']:
        s._sectPr.append(OxmlElement('w:bidi'))
    d.styles['Normal'].font.name = L['font']
    p = d.add_paragraph()
    rtl_par(p, L['rtl'])
    run(p, title, L, size=18, bold=True)
    para(d, sub, L, size=10)
    number = 0
    for group, questions in QA:
        heading(d, group[index], L)
        for question, answer in questions:
            number += 1
            p = d.add_paragraph()
            rtl_par(p, L['rtl'])
            p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(7), Pt(1)
            p.paragraph_format.keep_with_next = True
            run(p, f'{number}. {question[index]}', L, size=11, bold=True)
            para(d, answer[index], L, size=11).paragraph_format.keep_together = True
    d.core_properties.author = d.core_properties.last_modified_by = ''
    d.core_properties.title = L['name']
    path = f"{OUTDIR}/{L['file'].replace('decisions', 'defence')}.docx"
    d.save(path)
    strip_dates(path)
    return path


if __name__ == '__main__':
    os.makedirs(OUTDIR, exist_ok=True)
    for i in range(3):
        print(build(i))
