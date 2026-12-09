from dataclasses import dataclass


@dataclass(frozen=True)
class PublicService:
    name: str
    description: str
    icon: str
    translation: bool = True


PUBLIC_SERVICES = {
    "document-translation": PublicService(
        "ترجمة مستندات", "ترجمة الشهادات والإفادات والعقود والمستندات الأخرى.", "translate",
    ),
    "passport-translation": PublicService(
        "ترجمة باسبور", "أرسل صفحة البيانات في جواز السفر وحدد لغة الترجمة المطلوبة.", "person-vcard",
    ),
    "diploma-certified-copy": PublicService(
        "ترجمة دبلوم (مع ختم طبق الأصل)", "اطلب ترجمة الدبلوم مع تصديق النسخة.", "patch-check",
    ),
    "diploma-translation": PublicService(
        "ترجمة دبلوم (بدون ختم طبق الأصل)", "اطلب ترجمة الدبلوم وملحقه.", "mortarboard",
    ),
    "certification": PublicService(
        "تصديق أوراق", "حدد نوع المستند والجهة التي ستقدمه إليها لمراجعة طلب التصديق.", "file-earmark-check",
        translation=False,
    ),
    "apostille": PublicService(
        "ابوستيل", "اذكر بلد إصدار المستند وبلد استخدامه لمراجعة طلب الأبوستيل.", "file-earmark-text",
        translation=False,
    ),
    "written-translation": PublicService(
        "ترجمة تحريرية",
        "ترجمة النصوص القانونية والتقنية والطبية والمالية وغيرها. اذكر مجال النص واستخدامه.",
        "file-text", translation=True,
    ),
    "notarised-translation": PublicService(
        "ترجمة موثّقة لدى كاتب العدل",
        "اذكر المستند والجهة التي تطلب التوثيق حتى يراجع المكتب متطلباته.",
        "patch-check", translation=True,
    ),
    "urgent-translation": PublicService(
        "ترجمة مستعجلة",
        "اذكر الموعد الذي تحتاج فيه إلى الترجمة ليؤكد المكتب إمكانية التنفيذ.",
        "clock", translation=True,
    ),
    "oral-interpreting": PublicService(
        "ترجمة شفوية",
        "اذكر نوع الترجمة الشفوية، مثل التتابعية أو الفورية أو مرافقة الوفود، وأضف التاريخ والمكان والموضوع.",
        "mic", translation=True,
    ),
    "consular-legalisation": PublicService(
        "تصديق قنصلي",
        "اذكر بلد إصدار المستند وبلد تقديمه لتحديد مسار التصديق المناسب.",
        "globe", translation=False,
    ),
    "editing-layout": PublicService(
        "تحرير وتنسيق النصوص",
        "أرسل النص واذكر متطلبات التحرير أو التنسيق والملف النهائي المطلوب.",
        "layout-text-window", translation=False,
    ),
    "translation-review": PublicService(
        "مراجعة الترجمة",
        "أرفق النص الأصلي والترجمة واذكر عناصر المراجعة المطلوبة.",
        "file-diff", translation=True,
    ),
}


# Services modelled on the bureau catalogue structure (demo prices).
PUBLIC_SERVICES.update({
    "driving-licence-translation": PublicService(
        "ترجمة رخصة قيادة", "ترجمة رخصة القيادة مع التصديق لاستخدامها في الجهات الرسمية.",
        "car-front", translation=True,
    ),
    "civil-certificates-translation": PublicService(
        "ترجمة شهادات الأحوال المدنية", "شهادات الميلاد والزواج والطلاق والوفاة وتغيير الاسم.",
        "file-earmark-person", translation=True,
    ),
    "employment-record-translation": PublicService(
        "ترجمة سجل العمل", "ترجمة دفتر العمل أو كشف الخدمة لتقديمه إلى جهة العمل أو الهجرة.",
        "journal-text", translation=True,
    ),
    "certificates-translation": PublicService(
        "ترجمة الإفادات والكشوف", "إفادات الراتب والدراسة والسكن وعدم المحكومية وغيرها.",
        "file-earmark-text", translation=True,
    ),
    "contract-translation": PublicService(
        "ترجمة العقود", "ترجمة العقود والاتفاقيات والملاحق مع إمكانية التوثيق.",
        "file-earmark-ruled", translation=True,
    ),
    "notarial-copy": PublicService(
        "نسخة موثّقة", "تحضير نسخة طبق الأصل موثّقة لدى كاتب العدل.",
        "files", translation=False,
    ),
    "technical-translation": PublicService(
        "ترجمة تقنية", "الأدلة والمواصفات والرسومات والوثائق الهندسية.",
        "gear", translation=True,
    ),
    "legal-translation": PublicService(
        "ترجمة قانونية", "الأنظمة الداخلية وقرارات المحاكم والتوكيلات ووثائق الشركات.",
        "bank", translation=True,
    ),
    "medical-translation": PublicService(
        "ترجمة طبية", "التقارير الطبية ونتائج التحاليل والوثائق الصيدلانية.",
        "heart-pulse", translation=True,
    ),
    "financial-translation": PublicService(
        "ترجمة مالية واقتصادية", "القوائم المالية والتقارير وكشوف الحسابات المصرفية.",
        "graph-up", translation=True,
    ),
    "it-translation": PublicService(
        "ترجمة تقنية المعلومات والمواقع", "واجهات البرامج والمواقع والتوثيق البرمجي.",
        "code-slash", translation=True,
    ),
    "scientific-translation": PublicService(
        "ترجمة علمية", "المقالات والرسائل العلمية والملخصات.",
        "journal-bookmark", translation=True,
    ),
    "literary-translation": PublicService(
        "ترجمة أدبية", "الكتب والقصص والنصوص الإبداعية مع الحفاظ على الأسلوب.",
        "book", translation=True,
    ),
    "marketing-translation": PublicService(
        "ترجمة إعلانية وتسويقية", "النصوص الإعلانية والعروض والكتالوجات.",
        "megaphone", translation=True,
    ),
    "bureau-seal-certification": PublicService(
        "تصديق الترجمة بختم المكتب", "ختم المكتب وتوقيع المترجم على الترجمة الجاهزة.",
        "award", translation=False,
    ),
    "consecutive-interpreting": PublicService(
        "ترجمة تتابعية", "للمفاوضات والاجتماعات والزيارات الرسمية.",
        "chat-left-text", translation=True,
    ),
    "simultaneous-interpreting": PublicService(
        "ترجمة فورية", "للمؤتمرات والبث المباشر بمعدات الترجمة الفورية.",
        "headset", translation=True,
    ),
    "escort-interpreting": PublicService(
        "مرافقة الوفود والإرشاد", "مترجم مرافق للوفود والجولات والمعارض.",
        "people", translation=True,
    ),
    "notary-interpreting": PublicService(
        "مترجم لدى كاتب العدل", "حضور المترجم عند توقيع المستندات لدى كاتب العدل.",
        "person-check", translation=True,
    ),
    "phone-interpreting": PublicService(
        "ترجمة المكالمات", "ترجمة المكالمات الهاتفية ومكالمات الفيديو.",
        "telephone", translation=True,
    ),
    "audiovisual-translation": PublicService(
        "ترجمة الصوت والفيديو", "تفريغ وترجمة التسجيلات وإعداد الترجمة المرئية.",
        "film", translation=True,
    ),
    "apostille-justice": PublicService(
        "أبوستيل وزارة العدل", "على الترجمات الموثّقة والنسخ الموثّقة والتوكيلات.",
        "building", translation=False,
    ),
    "apostille-civil-registry": PublicService(
        "أبوستيل على شهادات الأحوال المدنية", "على أصول شهادات الميلاد والزواج والطلاق.",
        "file-earmark-person", translation=False,
    ),
    "apostille-education": PublicService(
        "أبوستيل على وثائق التعليم", "على الشهادات المدرسية والجامعية وملحقاتها.",
        "mortarboard", translation=False,
    ),
    "apostille-police-certificate": PublicService(
        "أبوستيل على شهادة عدم المحكومية", "على شهادة عدم المحكومية الصادرة عن الداخلية.",
        "shield-check", translation=False,
    ),
    "chamber-legalisation": PublicService(
        "تصديق غرفة التجارة", "التصديق الجزئي للوثائق التجارية في غرفة التجارة والصناعة.",
        "briefcase", translation=False,
    ),
})

SERVICE_PRICES = {
    "document-translation": (600, "document"),
    "passport-translation": (650, "document"),
    "diploma-certified-copy": (1500, "document"),
    "diploma-translation": (1200, "document"),
    "notarised-translation": (1400, "document"),
    "certification": (1200, "document"),
    "apostille": (6500, "document"),
    "written-translation": (750, "page"),
    "urgent-translation": (950, "page"),
    "oral-interpreting": (2200, "hour"),
    "consular-legalisation": (4200, "document"),
    "editing-layout": (450, "page"),
    "translation-review": (400, "page"),
    "driving-licence-translation": (700, "document"),
    "civil-certificates-translation": (700, "document"),
    "employment-record-translation": (1200, "document"),
    "certificates-translation": (700, "document"),
    "contract-translation": (950, "page"),
    "notarial-copy": (300, "page"),
    "technical-translation": (890, "page"),
    "legal-translation": (920, "page"),
    "medical-translation": (980, "page"),
    "financial-translation": (920, "page"),
    "it-translation": (950, "page"),
    "scientific-translation": (980, "page"),
    "literary-translation": (1100, "page"),
    "marketing-translation": (950, "page"),
    "bureau-seal-certification": (350, "document"),
    "consecutive-interpreting": (2500, "hour"),
    "simultaneous-interpreting": (6000, "hour"),
    "escort-interpreting": (2200, "hour"),
    "notary-interpreting": (3000, "hour"),
    "phone-interpreting": (1500, "hour"),
    "audiovisual-translation": (450, "minute"),
    "apostille-justice": (6500, "document"),
    "apostille-civil-registry": (6500, "document"),
    "apostille-education": (6500, "document"),
    "apostille-police-certificate": (6500, "document"),
    "chamber-legalisation": (4500, "document"),
}

PRICE_UNITS = {"page": "للصفحة", "document": "للمستند", "hour": "للساعة", "minute": "للدقيقة"}

SERVICES_BY_NAME = {service.name: service for service in PUBLIC_SERVICES.values()}


DOCUMENT_TYPES = {
    "passport": "جواز سفر",
    "birth-certificate": "شهادة ميلاد",
    "marriage-certificate": "شهادة زواج",
    "school-certificate": "شهادة مدرسية",
    "diploma": "دبلوم أو شهادة جامعية",
    "driver-license": "رخصة قيادة",
    "employment-record": "سجل العمل",
    "criminal-record": "شهادة عدم محكومية",
    "power-of-attorney": "توكيل",
    "contract": "عقد",
    "other": "نوع آخر",
}

INTERPRETING_TYPES = {
    "consecutive": "ترجمة تتابعية",
    "simultaneous": "ترجمة فورية",
    "delegation": "مرافقة وفد",
    "notary": "ترجمة لدى كاتب العدل",
    "event": "ترجمة لمعرض أو مؤتمر",
    "telephone": "ترجمة مكالمة هاتفية",
    "industrial": "ترجمة في موقع صناعي",
    "other": "نوع آخر",
}

WRITTEN_TYPES = {
    "legal": "نص قانوني",
    "technical": "نص تقني",
    "medical": "نص طبي",
    "financial": "نص مالي",
    "literary": "نص أدبي",
    "other": "نوع آخر",
}

SERVICE_VARIANTS = {
    PUBLIC_SERVICES[slug].name: variants
    for variants, slugs in (
        (DOCUMENT_TYPES, ("document-translation", "notarised-translation", "urgent-translation",
                          "apostille", "certification", "consular-legalisation")),
        (INTERPRETING_TYPES, ("oral-interpreting",)),
        (WRITTEN_TYPES, ("written-translation",)),
    )
    for slug in slugs
}

SERVICE_GROUPS = {
    "documents": ("ترجمة الوثائق مع التوثيق", (
        "document-translation", "passport-translation", "diploma-certified-copy",
        "diploma-translation", "notarised-translation", "driving-licence-translation", "civil-certificates-translation", "employment-record-translation", "certificates-translation", "contract-translation", "notarial-copy",
    )),
    "translation": ("الترجمة التحريرية", (
        "written-translation", "urgent-translation", "technical-translation", "legal-translation", "medical-translation", "financial-translation", "it-translation", "scientific-translation", "literary-translation", "marketing-translation", "bureau-seal-certification",
        "editing-layout", "translation-review",
    )),
    "interpreting": ("ترجمة شفوية", ("oral-interpreting", "consecutive-interpreting", "simultaneous-interpreting", "escort-interpreting", "notary-interpreting", "phone-interpreting", "audiovisual-translation")),
    "legalisation": ("التصديق والأبوستيل", (
        "certification", "apostille", "apostille-justice", "apostille-civil-registry", "apostille-education", "apostille-police-certificate", "chamber-legalisation", "consular-legalisation",
    )),
}

# Separate pages for specific apostille and interpreting cases.
PUBLIC_SERVICES.update({
    "apostille-power-of-attorney": PublicService("أبوستيل على التوكيل", "توكيل موثّق لدى كاتب العدل لاستخدامه خارج البلاد.", "file-earmark-lock", translation=False),
    "apostille-copies": PublicService("أبوستيل على النسخ الموثّقة", "أبوستيل على نسخ موثّقة بدل الأصل.", "files", translation=False),
    "exhibition-interpreting": PublicService("ترجمة في المعارض", "مترجم في جناح المعرض والمفاوضات مع الزوار.", "easel", translation=True),
    "conference-interpreting": PublicService("ترجمة المؤتمرات", "ترجمة تتابعية أو فورية للمؤتمرات والندوات.", "mic", translation=True),
    "industrial-interpreting": PublicService("ترجمة في المواقع الصناعية", "مترجم لتركيب المعدات والتدريب في المصانع.", "tools", translation=True),
    "guide-interpreting": PublicService("مترجم مرشد", "جولات المدينة والزيارات مع مترجم مرشد.", "signpost", translation=True),
})
SERVICE_PRICES.update({
    "apostille-power-of-attorney": (6500, "document"),
    "apostille-copies": (6500, "document"),
    "exhibition-interpreting": (2400, "hour"),
    "conference-interpreting": (5500, "hour"),
    "industrial-interpreting": (2800, "hour"),
    "guide-interpreting": (2000, "hour"),
})
EXTRA_SLUGS = {"legalisation": ["apostille-power-of-attorney", "apostille-copies"], "interpreting": ["exhibition-interpreting", "conference-interpreting", "industrial-interpreting", "guide-interpreting"]}
SERVICE_GROUPS = {
    key: (label, slugs + tuple(EXTRA_SLUGS.get(key, ())))
    for key, (label, slugs) in SERVICE_GROUPS.items()
}

SERVICES_BY_NAME = {service.name: service for service in PUBLIC_SERVICES.values()}


# Which extra order fields each service needs.
NOTARY_KIND_SLUGS = set(SERVICE_GROUPS["documents"][1]) | {"certification", "bureau-seal-certification"}
LEGAL_KIND_SLUGS = set(SERVICE_GROUPS["legalisation"][1]) - {"certification"}
WRITTEN_KIND_SLUGS = set(SERVICE_GROUPS["translation"][1])
SERVICE_KIND = {
    PUBLIC_SERVICES[slug].name: (
        "notary" if slug in NOTARY_KIND_SLUGS else
        "legal" if slug in LEGAL_KIND_SLUGS else
        "written" if slug in WRITTEN_KIND_SLUGS else "other"
    )
    for slug in PUBLIC_SERVICES
}

ATTACH_TO = {
    "original": "إلى الأصل",
    "copy": "إلى نسخة عادية",
    "notarised_copy": "إلى نسخة موثّقة لدى كاتب العدل",
}

READINESS_TERMS = {
    "standard": "خلال 3–4 أيام عمل",
    "two_days": "خلال 1–2 يوم عمل",
    "next_day": "في يوم العمل التالي",
    "same_day": "في اليوم نفسه عند الطلب قبل 14:00",
}
