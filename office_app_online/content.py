"""Demo content for public pages, stored per interface language (fictitious data)."""

OFFICES = {
    "moscow": {
        "address": {"ru": "Москва, ул. Демонстрационная, 1, офис 101", "en": "1 Demo St, office 101, Moscow", "ar": "موسكو، شارع العرض 1، مكتب 101"},
        "metro": {"ru": "м. Сокол, 7 минут пешком", "en": "Sokol metro, 7 min walk", "ar": "مترو سوكول، 7 دقائق سيرًا"},
        "main": True,
    },
    "saint-petersburg": {
        "address": {"ru": "Санкт-Петербург, Демонстрационный пр., 10", "en": "10 Demo Ave, Saint Petersburg", "ar": "سانت بطرسبرغ، جادة العرض 10"},
        "metro": {"ru": "м. Площадь Восстания", "en": "Ploshchad Vosstaniya metro", "ar": "مترو بلوشاد فوستانيا"},
    },
    "nizhny-novgorod": {
        "address": {"ru": "Нижний Новгород, ул. Примерная, 5", "en": "5 Sample St, Nizhny Novgorod", "ar": "نيجني نوفغورود، شارع النموذج 5"},
        "metro": {"ru": "м. Горьковская", "en": "Gorkovskaya metro", "ar": "مترو غوركوفسكايا"},
    },
    "tula": {
        "address": {"ru": "Тула, пр. Учебный, 3", "en": "3 Training Ave, Tula", "ar": "تولا، جادة التدريب 3"},
        "metro": {"ru": "Остановка «Центр»", "en": "«Centre» stop", "ar": "موقف «المركز»"},
    },
}

ARTICLES = [
    {
        "slug": "apostille-or-legalisation",
        "date": "2026-11-12",
        "title": {"ru": "Апостиль или консульская легализация: что выбрать", "en": "Apostille or consular legalisation: which one you need", "ar": "الأبوستيل أم التصديق القنصلي: ماذا تختار"},
        "body": {
            "ru": ["Выбор зависит от страны, где документ будут использовать.", "Если страна участвует в Гаагской конвенции, достаточно апостиля. В остальных случаях документ проходит консульскую легализацию.", "Укажите страну в заявке — менеджер подскажет порядок и сроки."],
            "en": ["It depends on the country where the document will be used.", "If the country is a party to the Hague Convention, an apostille is enough. Otherwise the document goes through consular legalisation.", "State the country in your request and the manager will explain the steps and terms."],
            "ar": ["يعتمد الاختيار على البلد الذي ستُستخدم فيه الوثيقة.", "إذا كان البلد عضوًا في اتفاقية لاهاي فيكفي الأبوستيل، وإلا تمر الوثيقة بالتصديق القنصلي.", "اذكر البلد في الطلب وسيشرح لك المدير الخطوات والمدة."],
        },
    },
    {
        "slug": "notarised-translation-steps",
        "date": "2026-10-28",
        "title": {"ru": "Как проходит нотариальный перевод", "en": "How a notarised translation works", "ar": "كيف تتم الترجمة الموثّقة"},
        "body": {
            "ru": ["Переводчик выполняет перевод, редактор проверяет его и сверяет с оригиналом.", "Перевод подшивается к оригиналу, копии или нотариальной копии, нотариус заверяет подпись переводчика.", "Готовый документ можно забрать в офисе или получить курьером или почтой."],
            "en": ["A translator translates the document and an editor checks it against the original.", "The translation is bound to the original, a copy or a notarised copy, and the notary certifies the translator's signature.", "Collect the result at the office or receive it by courier or post."],
            "ar": ["يترجم المترجم المستند، ثم يراجعه المحرر ويطابقه مع الأصل.", "تُربط الترجمة بالأصل أو بنسخة عادية أو موثّقة، ويصدّق كاتب العدل على توقيع المترجم.", "تستلم المستند من المكتب أو بالمندوب أو بالبريد."],
        },
    },
    {
        "slug": "documents-for-study-abroad",
        "date": "2026-10-05",
        "title": {"ru": "Документы для учёбы за границей", "en": "Documents for studying abroad", "ar": "مستندات الدراسة في الخارج"},
        "body": {
            "ru": ["Обычно нужны перевод аттестата или диплома с приложением, паспорта и справок.", "Многие вузы требуют апостиль на документы об образовании — его оформление занимает больше месяца.", "Начинайте заранее и уточните требования учебного заведения."],
            "en": ["You usually need translations of the school certificate or diploma with transcript, the passport and statements.", "Many universities require an apostille on education documents, which takes over a month.", "Start early and check the university's requirements."],
            "ar": ["تحتاج عادة إلى ترجمة الشهادة المدرسية أو الجامعية مع الملحق، وجواز السفر والإفادات.", "تطلب جامعات كثيرة أبوستيل على وثائق التعليم، ويستغرق إصداره أكثر من شهر.", "ابدأ مبكرًا وتحقّق من متطلبات الجامعة."],
        },
    },
]

FAQ = [
    ({"ru": "Сколько стоит перевод?", "en": "How much does a translation cost?", "ar": "كم تكلفة الترجمة؟"},
     {"ru": "Цена зависит от языка, объёма и заверения. Ориентиры — в прайсе, точную сумму менеджер называет после просмотра документов.", "en": "It depends on the language, volume and certification. See the price list; the manager confirms the exact amount after reviewing the documents.", "ar": "يعتمد السعر على اللغة والحجم والتصديق. ترى الأسعار التقريبية في صفحة الأسعار، ويحدد المدير المبلغ النهائي بعد مراجعة المستندات."}),
    ({"ru": "Можно ли заказать перевод удалённо?", "en": "Can I order remotely?", "ar": "هل يمكن الطلب عن بُعد؟"},
     {"ru": "Да. Пришлите сканы через форму заказа, почту или Telegram, а готовые документы получите курьером или почтой.", "en": "Yes. Send scans through the order form, email or Telegram and receive the result by courier or post.", "ar": "نعم. أرسل صور المستندات عبر نموذج الطلب أو البريد أو تلغرام، واستلم النتيجة بالمندوب أو البريد."}),
    ({"ru": "Когда нужно платить?", "en": "When do I pay?", "ar": "متى أدفع؟"},
     {"ru": "После согласования расчёта. Обычно оплата — после выполнения перевода и до отправки документов; онлайн, по счёту или в офисе.", "en": "After you accept the quote. Usually after the translation is done and before delivery: online, by invoice or at the office.", "ar": "بعد موافقتك على عرض السعر. غالبًا بعد إنجاز الترجمة وقبل الإرسال: عبر الإنترنت أو بالفاتورة أو في المكتب."}),
    ({"ru": "Работаете ли вы с организациями?", "en": "Do you work with companies?", "ar": "هل تعملون مع الشركات؟"},
     {"ru": "Да: договор, персональный менеджер, ежемесячный счёт и акт.", "en": "Yes: a contract, a personal manager, a monthly invoice and act.", "ar": "نعم: عقد ومدير مخصص وفاتورة ومحضر شهريان."}),
    ({"ru": "Как защищены мои документы?", "en": "How are my documents protected?", "ar": "كيف تُحمى مستنداتي؟"},
     {"ru": "Файлы доступны только вам и сотрудникам, работающим с заказом, и хранятся в закрытом хранилище.", "en": "Files are available only to you and the staff working on the order and are kept in private storage.", "ar": "لا يطّلع على الملفات إلا أنت والموظفون المكلّفون بالطلب، وتُحفظ في مخزن خاص."}),
]


def pick(value, locale):
    if isinstance(value, dict):
        return value.get(locale) or value.get("ru")
    return value
