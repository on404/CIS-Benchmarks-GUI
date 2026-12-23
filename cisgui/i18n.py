"""The languages of the window. The texts in the code are English; lang/<code>.json holds each one in another language.
The benchmarks themselves stay in English, as CIS wrote them. To add a language, copy a file in lang/ and translate it:
tools/test_app.py says what is missing."""
import json
import locale
import os

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'lang')
NAMES = {'en': 'English', 'de': 'Deutsch', 'es': 'Espa\u00f1ol', 'fr': 'Fran\u00e7ais'}
_texts = {}
current = 'en'


def languages():
    """[(code, name)] of the languages there is a file for"""
    found = sorted(f[:-5] for f in os.listdir(FOLDER) if f.endswith('.json')) if os.path.isdir(FOLDER) else []
    return [('en', NAMES['en'])] + [(c, NAMES.get(c, c)) for c in found]


def of_the_system():
    """The language of this computer, when there is a file for it"""
    for value in [os.environ.get(x, '') for x in ('LC_ALL', 'LC_MESSAGES', 'LANG')] + [_from_system()]:
        code = value[:2].lower()
        if code in dict(languages()):
            return code
    return 'en'


def _from_system():
    if os.name == 'nt':
        try:
            import ctypes
            return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), '')
        except (AttributeError, OSError):
            return ''
    try:
        import subprocess
        r = subprocess.run(['defaults', 'read', '-g', 'AppleLocale'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, universal_newlines=True)
        return r.stdout.strip()
    except OSError:
        return ''


def use(code):
    global current
    _texts.clear()
    current = 'en'
    if code and code != 'en' and code in dict(languages()):
        with open(os.path.join(FOLDER, code + '.json'), encoding='utf-8') as f:
            _texts.update(json.load(f))
        current = code


def _(text):
    """This text in the language of the window"""
    value = _texts.get(text)
    if isinstance(value, list) and value:
        value = value[0]
    return value or text


def n_(one, many, n):
    """One of two forms, for 1 and for other numbers. In the file: "one text": ["one", "many"]. The number is filled in."""
    value = _texts.get(one)
    forms = value if isinstance(value, list) and len(value) == 2 and all(value) else (one, many)
    single = n < 2 if current == 'fr' else n == 1
    text = forms[0 if single else 1]
    return text % n if '%d' in text else text


def N_(text):       # noqa: N802
    """Marks a text that is translated later, where it is shown"""
    return text
