import json
from pathlib import Path

from flask import abort, g, has_request_context, redirect, request, session, url_for


DEFAULT_LOCALE = "ru"
LOCALES = {"ru": "Русский", "ar": "العربية", "en": "English"}
TRANSLATIONS = {
    language: json.loads(Path(__file__).with_name(f"{language}.json").read_text(encoding="utf-8"))
    for language in LOCALES if language != "ar"
}


def locale():
    if has_request_context() and g.get("api_locale"):   # mobile app: Accept-Language, no cookies
        return g.api_locale
    return session.get("locale", DEFAULT_LOCALE)


# Translations of admin-edited content (service and section names), refreshed by the catalogue loader.
OVERLAY = {language: {} for language in LOCALES}


def translate(message):
    language = locale()
    return OVERLAY.get(language, {}).get(message) or TRANSLATIONS.get(language, {}).get(message, message)


def register_i18n(app):
    @app.context_processor
    def localization():
        return {
            "locale": locale(),
            "current_endpoint": request.endpoint,
            "locales": LOCALES,
            "_": translate,
            "language_return_url": request.full_path if request.query_string else request.path,
        }

    @app.post("/language")
    def set_language():
        language = request.form.get("language")
        if language not in LOCALES:
            abort(400)
        session["locale"] = language
        target = request.form.get("next", "")
        if not target.startswith("/") or target.startswith("//") or "\\" in target or any(
            character.isspace() for character in target
        ):
            target = url_for("index")
        return redirect(target, code=303)
