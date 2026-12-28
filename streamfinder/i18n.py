"""UI translations. English is the default; the visitor's choice lives in a cookie."""

from __future__ import annotations

import functools
import os
import re

from flask import g, has_request_context, request
from jinja2.utils import htmlsafe_json_dumps
from markupsafe import Markup

from .locales import CS, EN

if not hasattr(functools, "cache"):  # Python 3.8 (the Android app)
    functools.cache = functools.lru_cache(maxsize=None)

LANGUAGES = {"en": "English", "cs": "Čeština"}
DEFAULT_LANGUAGE = "en"
COOKIE = "lang"
TMDB_LOCALES = {"en": "en-US", "cs": "cs-CZ"}

STRINGS: dict[str, dict[str, str]] = {"en": EN, "cs": CS}


def current_language() -> str:
    if not has_request_context():
        return DEFAULT_LANGUAGE
    if "lang" not in g:
        lang = request.cookies.get(COOKIE, "")
        g.lang = lang if lang in LANGUAGES else DEFAULT_LANGUAGE
    return g.lang


def tmdb_locale() -> str:
    return TMDB_LOCALES[current_language()]


def t(key: str, **params) -> str:
    lang = current_language()
    text = STRINGS[lang].get(key) or STRINGS[DEFAULT_LANGUAGE].get(key) or key
    return text.format(**params) if params else text


def plural(n: int, base: str) -> str:
    """Pick `<base>_one|few|many` (Czech has three forms, English uses one/many)."""
    if n == 1:
        form = "one"
    elif 2 <= n <= 4:
        form = "few"
    else:
        form = "many"
    return t(f"{base}_{form}", n=n)


JS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "js")
# Keys the scripts get from the server instead of their own code ({notice} of /api/keys).
JS_DYNAMIC_KEYS = ("torrserver_pending",)


@functools.cache
def js_keys() -> frozenset[str]:
    """The keys the frontend's scripts use (static/js and its folders), found once.

    Every quoted string that is a key ("key_saved", also in ternaries and lists of keys),
    every key a template literal can build (`avail_${a}` -> avail_*), the forms of
    SF.plural(n, "peers") and JS_DYNAMIC_KEYS.
    """
    keys = STRINGS[DEFAULT_LANGUAGE]
    found = set(JS_DYNAMIC_KEYS)
    for root, _, files in os.walk(JS_DIR):
        for name in files:
            if not name.endswith(".js"):
                continue
            with open(os.path.join(root, name), encoding="utf-8") as f:
                code = f.read()
            found |= set(re.findall(r"""["']([a-z0-9_]+)["']""", code))
            for prefix in re.findall(r"`([a-z0-9_]+_)\$\{", code):
                found |= {key for key in keys if key.startswith(prefix)}
            for base in re.findall(
                r"""plural\([^;]*?,\s*["']([a-z0-9_]+)["']\s*\)""", code
            ):
                found |= {f"{base}_{form}" for form in ("one", "few", "many")}
    return frozenset(found & keys.keys())


def _js_strings(lang: str) -> dict[str, str]:
    keys = js_keys()
    strings = {**STRINGS[DEFAULT_LANGUAGE], **STRINGS[lang]}
    return {key: text for key, text in strings.items() if key in keys}


def js_strings() -> dict[str, str]:
    """The strings of the current language that the frontend uses (js_keys)."""
    return _js_strings(current_language())


@functools.cache
def _js_strings_json(lang: str) -> Markup:
    from flask import current_app

    policies = current_app.jinja_env.policies
    return htmlsafe_json_dumps(
        _js_strings(lang),
        dumps=policies["json.dumps_function"],
        **policies["json.dumps_kwargs"],
    )


def js_strings_json() -> Markup:
    """`js_strings() | tojson`, serialized once per language instead of on every page."""
    return _js_strings_json(current_language())
