"""Demo tariffs for the public price list (roubles). Real tariffs come from the operator."""

PAGE_CHARACTERS = 1800

URGENCY_RULES = [
    ("+25%", "من 10 إلى 20 صفحة في اليوم، أو حتى 3 صفحات في اليوم نفسه"),
    ("+50%", "أكثر من 20 صفحة في اليوم، أو أكثر من 3 صفحات في اليوم نفسه"),
]

# readiness code -> notary fee per document
NOTARY_FEES = {
    "same_day": 2200,
    "next_day": 1550,
    "two_days": 1450,
    "standard": 1100,
}

EXTRA_FEES = [
    ("نسخة موثّقة لدى كاتب العدل، للصفحة", 280),
    ("ختم المكتب على الترجمة", 350),
    ("ترجمة الطابع والختم على المستند", 150),
]

# (service slug, fee, working days)
LEGALISATION_FEES = [
    ("apostille-justice", 6500, "3"),
    ("apostille-civil-registry", 6500, "5–7"),
    ("apostille-police-certificate", 6500, "6"),
    ("apostille-education", 6500, "45"),
    ("chamber-legalisation", 4500, "5"),
    ("consular-legalisation", 4200, "40–60"),
]

DELIVERY_TARIFFS = [
    ("pickup", "مجانًا"),
    ("courier", "مجانًا داخل الطريق الدائري، وخارجه حسب المسافة"),
    ("mail", "بريد مسجّل مع رقم تتبع، 350 ₽"),
    ("digital", "مجانًا"),
]

DISCOUNTS = [
    "خصم 10% عند تصديق 5 مستندات أو أكثر في طلب واحد.",
    "عند إعادة تصديق ترجمة أعددناها سابقًا تدفع رسوم التصديق فقط.",
    "ترجمة تجريبية مجانية حتى 1000 حرف للطلبات من 20 صفحة.",
]
