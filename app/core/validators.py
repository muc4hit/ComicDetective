"""
validators.py — Form girişlerinin kontrolü.

Her fonksiyon (temiz_veri, hata_listesi) döndürür. Hata listesi boşsa giriş
geçerlidir. Hata mesajları doğrudan kullanıcıya gösterilecek şekilde yazılmıştır.
"""

import os
from datetime import datetime

from PIL import Image

from app import config
from app.core import world_map
from app.core.comic_reader import PICTURE_ERRORS
from app.core.text_utils import split_list

MAX_NAME = 60
MAX_SHORT = 120
MAX_DESCRIPTION = 3000


def validate_character(form):
    """Karakter formundan gelen veriyi kontrol eder ve temizler."""
    errors = []
    name = (form.get("name") or "").strip()
    if not name:
        errors.append("Karakter adı boş bırakılamaz.")
    elif len(name) > MAX_NAME:
        errors.append(f"Karakter adı en fazla {MAX_NAME} karakter olabilir.")

    universe = (form.get("universe") or "").strip() or "Diğer"
    if universe not in config.UNIVERSES:
        errors.append("Geçerli bir evren seçin.")

    # Harita konumu (memleket / üs): boş olabilir, doluysa bilinen bir yer olmalı
    home = (form.get("home") or "").strip()
    places = world_map.load_places()
    if home and home not in places:
        errors.append("Geçerli bir harita konumu seçin.")
    elif home and places[home]["universe"] not in ("", universe):
        errors.append(f"{places[home]['name']} başka bir evrene ait; bu evrenden bir konum seçin.")

    clean = {
        "name": name,
        "home": home,
        "real_name": (form.get("real_name") or "").strip()[:MAX_SHORT],
        "universe": universe,
        "publisher": (form.get("publisher") or "").strip()[:MAX_SHORT],
        "first_appearance": (form.get("first_appearance") or "").strip()[:MAX_SHORT],
        "team": (form.get("team") or "").strip()[:MAX_SHORT],
        "powers": split_list(form.get("powers"))[:15],
        "allies": split_list(form.get("allies"))[:20],
        "enemies": split_list(form.get("enemies"))[:20],
        "description": (form.get("description") or "").strip(),
    }
    if len(clean["description"]) > MAX_DESCRIPTION:
        errors.append(f"Açıklama en fazla {MAX_DESCRIPTION} karakter olabilir.")

    overlap = {a.lower() for a in clean["allies"]} & {e.lower() for e in clean["enemies"]}
    if overlap:
        errors.append("Aynı karakter hem dost hem düşman olarak yazılamaz: " + ", ".join(sorted(overlap)))
    if name and name.lower() in {a.lower() for a in clean["allies"] + clean["enemies"]}:
        errors.append("Karakter kendisini dost/düşman listesine ekleyemez.")
    return clean, errors


def validate_comic(form):
    """Çizgi roman yükleme/düzenleme formunu kontrol eder ve temizler."""
    errors = []
    title = (form.get("title") or "").strip()
    if not title:
        errors.append("Çizgi roman adı boş bırakılamaz.")
    elif len(title) > MAX_SHORT:
        errors.append(f"Çizgi roman adı en fazla {MAX_SHORT} karakter olabilir.")

    year = _parse_year(form.get("year"), "Yayın yılı", errors)

    issue = str(form.get("issue") or "").strip().lstrip("#")
    if len(issue) > 10:
        errors.append("Sayı numarası en fazla 10 karakter olabilir (ör. 15 veya 1A).")

    universe = (form.get("universe") or "").strip() or "Diğer"
    if universe not in config.UNIVERSES:
        errors.append("Geçerli bir evren seçin.")

    description = (form.get("description") or "").strip()
    if len(description) > MAX_DESCRIPTION:
        errors.append(f"Açıklama en fazla {MAX_DESCRIPTION} karakter olabilir.")

    clean = {
        "title": title,
        "writer": (form.get("writer") or "").strip()[:MAX_SHORT],
        "artist": (form.get("artist") or "").strip()[:MAX_SHORT],
        "publisher": (form.get("publisher") or "").strip()[:MAX_SHORT],
        "year": year,
        "universe": universe,
        "series": (form.get("series") or "").strip()[:MAX_SHORT],
        "issue": issue,
        "description": description,
        "character_names": split_list(form.get("characters"))[:30],
    }
    return clean, errors


def _parse_year(text, label, errors, required=False):
    """Yıl alanını kontrol eder. Geçerliyse int, boşsa "" döndürür."""
    text = str(text or "").strip()
    if not text:
        if required:
            errors.append(f"{label} boş bırakılamaz.")
        return ""
    max_year = datetime.now().year + 1
    if not text.isdecimal():
        errors.append(f"{label} yalnızca rakamlardan oluşmalı (ör. 1986).")
    elif not 1900 <= int(text) <= max_year:
        errors.append(f"{label} 1900 ile {max_year} arasında olmalı.")
    else:
        return int(text)
    return ""


def validate_event(form):
    """Olay (Event Files) formunu kontrol eder ve temizler."""
    errors = []
    title = (form.get("title") or "").strip()
    if not title:
        errors.append("Olay adı boş bırakılamaz.")
    elif len(title) > MAX_SHORT:
        errors.append(f"Olay adı en fazla {MAX_SHORT} karakter olabilir.")

    year = _parse_year(form.get("year"), "Başlangıç yılı", errors, required=True)
    end_year = _parse_year(form.get("end_year"), "Bitiş yılı", errors)
    if year and end_year and end_year < year:
        errors.append("Bitiş yılı başlangıç yılından önce olamaz.")

    order_text = str(form.get("story_order") or "").strip()
    story_order = ""
    if order_text:
        if not order_text.isdecimal() or not 1 <= int(order_text) <= 9999:
            errors.append("Hikâye sırası 1 ile 9999 arasında bir sayı olmalı.")
        else:
            story_order = int(order_text)

    universe = (form.get("universe") or "").strip() or "Diğer"
    if universe not in config.UNIVERSES:
        errors.append("Geçerli bir evren seçin.")

    description = (form.get("description") or "").strip()
    consequences = (form.get("consequences") or "").strip()
    if len(description) > MAX_DESCRIPTION:
        errors.append(f"Açıklama en fazla {MAX_DESCRIPTION} karakter olabilir.")
    if len(consequences) > MAX_DESCRIPTION:
        errors.append(f"Sonuçlar alanı en fazla {MAX_DESCRIPTION} karakter olabilir.")

    clean = {
        "title": title,
        "universe": universe,
        "publisher": (form.get("publisher") or "").strip()[:MAX_SHORT],
        "year": year,
        "end_year": end_year or year,
        "story_order": story_order,
        "issues": (form.get("issues") or "").strip()[:MAX_SHORT],
        "creators": (form.get("creators") or "").strip()[:MAX_SHORT * 2],
        "description": description,
        "consequences": consequences,
        "character_names": split_list(form.get("characters"))[:30],
        "comics": [c for c in (form.get("comics") or []) if isinstance(c, str)][:50],
    }
    return clean, errors


def validate_investigation(form):
    """Araştırma dosyası formunu (başlık, soru, konu) kontrol eder."""
    errors = []
    title = (form.get("title") or "").strip()
    if not title:
        errors.append("Araştırma başlığı boş bırakılamaz.")
    elif len(title) > MAX_NAME + 20:
        errors.append(f"Araştırma başlığı en fazla {MAX_NAME + 20} karakter olabilir.")
    question = (form.get("question") or "").strip()
    if len(question) > 1000:
        errors.append("Araştırma sorusu en fazla 1000 karakter olabilir.")
    subject_kind = form.get("subject_kind") or ""
    if subject_kind not in config.SUBJECT_KINDS:
        errors.append("Geçerli bir konu türü seçin.")
    subject_id = (form.get("subject_id") or "").strip()
    if subject_kind and not subject_id:
        errors.append(f"Araştırılacak {config.SUBJECT_KINDS[subject_kind].lower()} seçilmelidir.")
    clean = {"title": title, "question": question, "subject_kind": subject_kind,
             "subject_id": subject_id if subject_kind else ""}
    return clean, errors


def validate_text(text, label, limit=1000, required=True):
    """Tek bir serbest metin alanını (not, sonuç) kontrol eder. (temiz_metin, hata|None)"""
    text = (text or "").strip()
    if required and not text:
        return text, f"{label} boş bırakılamaz."
    if len(text) > limit:
        return text, f"{label} en fazla {limit} karakter olabilir (şu an {len(text)})."
    return text, None


def validate_image_file(path):
    """Seçilen dosyanın gerçekten açılabilen bir görsel olduğunu kontrol eder.
    Dönüş: hata mesajı (str) ya da sorun yoksa None."""
    if not path or not os.path.isfile(path):
        return "Görsel dosyası bulunamadı."
    if not path.lower().endswith(config.IMAGE_EXTENSIONS):
        return "Desteklenen görsel türleri: JPG, JPEG, PNG, WEBP."
    if os.path.getsize(path) > 25 * 1024 * 1024:
        return "Görsel en fazla 25 MB olabilir."
    try:
        with Image.open(path) as img:
            img.verify()          # Dosyanın bozuk olup olmadığını kontrol eder
    except Image.DecompressionBombError:
        return "Görsel çok büyük: en fazla 178 milyon piksel olabilir (ör. 13000 × 13000)."
    except PICTURE_ERRORS:
        return "Görsel dosyası bozuk veya okunamıyor."
    return None
