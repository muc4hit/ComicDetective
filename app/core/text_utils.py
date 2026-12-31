"""
text_utils.py — Metin yardımcıları.

Aramalarda büyük/küçük harf ve Türkçe karakter farklarını yok saymak ve
karakter adlarından dosya/ID olarak kullanılabilecek "slug" üretmek için.
"""

import re
from datetime import datetime

_TR_TO_ASCII = str.maketrans({
    "ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u",
    "Ç": "c", "Ğ": "g", "İ": "i", "I": "i", "Ö": "o", "Ş": "s", "Ü": "u",
})


def normalize_text(text):
    """Arama karşılaştırması için metni sadeleştirir.
    'İron MAN' -> 'iron man',  'Örümcek' -> 'orumcek'"""
    if text is None:
        return ""
    return str(text).translate(_TR_TO_ASCII).lower().strip()


def slugify(text):
    """'Spider-Man 2099' -> 'spider-man-2099'  (ID üretmek için)."""
    text = normalize_text(text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "kayit"


def split_list(text):
    """'Uçuş, Süper güç ,  ' -> ['Uçuş', 'Süper güç']   (virgülle ayrılmış giriş)"""
    if isinstance(text, (list, tuple)):
        items = text
    else:
        items = str(text or "").split(",")
    result = []
    for item in items:
        item = str(item).strip()
        if item and item not in result:
            result.append(item)
    return result


def now_iso():
    """Şu anki zaman, JSON'da saklanabilecek metin olarak: '2026-12-04 14:30'"""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def upper(text):
    """Türkçe büyük harf: i -> İ, ı -> I  (Python'un upper()'ı 'Nişancı' için 'NIŞANCI' verir)."""
    return str(text).replace("i", "İ").replace("ı", "I").upper()


def initials(name):
    """'Doctor Strange' -> 'DS', 'Spider-Man' -> 'SM', 'Thor' -> 'T'"""
    words = [w for w in re.split(r"[\s\-_.]+", str(name or "")) if w]
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][0].upper()
    return (words[0][0] + words[1][0]).upper()
