"""
library.py — Çizgi roman dosyalarının KLASÖR SİSTEMİ.

    data/library/
    ├── builtin/                      ÖRNEK KÜTÜPHANE (salt okunur)
    │   ├── <hazir-kayit-id>/         Her hazır kaydın klasörü: içine konan PDF / görsel
    │   │                             sayfalar o kayda bağlanır (bkz. attach_builtin_files)
    │   └── ...                       Sizin bırakacağınız diğer PDF'ler / görsel klasörleri
    └── uploads/                      KULLANICI YÜKLEMELERİ
        └── <cizgi-roman-id>/
            ├── comic.pdf             PDF yüklendiyse
            ├── pages/001.jpg ...     Görsel(ler) yüklendiyse (sıralı yeniden adlandırılır)
            └── cover.png             Kapak (seçilmediyse 1. sayfadan üretilir)

Yüklenen dosyalar bu klasöre KOPYALANIR; kullanıcı orijinal dosyayı silse veya
taşısa bile çizgi roman kütüphanede kalır.

builtin/ klasörüne bıraktığınız ve data/seed/comics.json içinde kaydı olmayan
PDF, görsel veya görsel klasörleri program açılırken OTOMATİK olarak örnek
kütüphaneye eklenir (bkz. discover_builtin).
"""

import logging
import os
import shutil

from PIL import Image

from app import config
from app.core.comic_reader import (ComicDocument, ComicOpenError, is_cover_name, list_image_pages,
                                   natural_key)
from app.core.text_utils import now_iso, slugify
from app.core.validators import validate_image_file

log = logging.getLogger(__name__)
COVER_SIZE = (600, 900)


# =====================================================================
# DOĞRULAMA
# =====================================================================
def validate_comic_files(paths):
    """Seçilen dosyaları kontrol eder. Dönüş: (tür, hata_listesi)
    tür: 'pdf' (tek PDF) veya 'images' (bir ya da daha çok görsel)."""
    paths = [p for p in (paths or []) if p]
    if not paths:
        return None, ["Bir çizgi roman dosyası seçin (PDF veya görsel sayfalar)."]
    missing = [p for p in paths if not os.path.isfile(p)]
    if missing:
        return None, [f"Dosya bulunamadı: {os.path.basename(missing[0])}"]
    unsupported = [p for p in paths if not p.lower().endswith(config.COMIC_EXTENSIONS)]
    if unsupported:
        return None, [f"Desteklenmeyen dosya: {os.path.basename(unsupported[0])} "
                      f"(PDF, JPG, JPEG, PNG veya WEBP olmalı)."]
    pdfs = [p for p in paths if p.lower().endswith(".pdf")]
    if pdfs and len(paths) > 1:
        return None, ["Ya tek bir PDF dosyası ya da bir veya birden çok görsel seçin; ikisi karıştırılamaz."]
    total_mb = sum(os.path.getsize(p) for p in paths) / (1024 * 1024)
    if total_mb > config.MAX_UPLOAD_MB:
        return None, [f"Toplam boyut {total_mb:.0f} MB; en fazla {config.MAX_UPLOAD_MB} MB yüklenebilir."]

    if pdfs:
        try:
            with ComicDocument(pdfs[0]) as doc:
                doc.page_size(0)
        except ComicOpenError as error:
            return None, [str(error)]
        return "pdf", []

    if len(paths) > config.MAX_COMIC_PAGES:
        return None, [f"En fazla {config.MAX_COMIC_PAGES} sayfa yüklenebilir."]
    for path in paths:
        error = validate_image_file(path)
        if error:
            return None, [f"{os.path.basename(path)}: {error}"]
    return "images", []


# =====================================================================
# YÜKLEME (KOPYALAMA)
# =====================================================================
def upload_folder(comic_id):
    return os.path.join(config.UPLOAD_DIR, comic_id)


def import_comic_files(comic_id, kind, paths, cover_path=None):
    """Dosyaları data/library/uploads/<id>/ içine kopyalar, kapağı hazırlar.
    Önce geçici bir klasöre yazılır; bir hata olursa yarım klasör kalmaz.
    Dönüş: kayda eklenecek alanlar (file, file_type, page_count, cover)."""
    final_dir = upload_folder(comic_id)
    staging = final_dir + ".yukleniyor"
    shutil.rmtree(staging, ignore_errors=True)
    os.makedirs(staging)
    try:
        if kind == "pdf":
            shutil.copy2(paths[0], os.path.join(staging, "comic.pdf"))
            file_name = "comic.pdf"
        else:
            pages_dir = os.path.join(staging, "pages")
            os.makedirs(pages_dir)
            for number, source in enumerate(sorted(paths, key=natural_key), start=1):
                extension = os.path.splitext(source)[1].lower()
                shutil.copy2(source, os.path.join(pages_dir, f"{number:03d}{extension}"))
            file_name = "pages"

        with ComicDocument(os.path.join(staging, file_name)) as doc:
            page_count = doc.page_count
            if cover_path:
                store_picture(cover_path, os.path.join(staging, "cover.png"))
            else:
                doc.render_fit(0, COVER_SIZE).save(os.path.join(staging, "cover.png"), "PNG")

        if os.path.exists(final_dir):
            shutil.rmtree(final_dir)
        os.replace(staging, final_dir)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {
        "file": config.to_relative(os.path.join(final_dir, file_name)),
        "file_type": kind,
        "page_count": page_count,
        "cover": config.to_relative(os.path.join(final_dir, "cover.png")),
    }


def store_picture(source, target, size=COVER_SIZE):
    """Kullanıcının seçtiği görseli en çok size boyunda bir PNG olarak saklar."""
    with Image.open(source) as img:
        img.draft("RGB", size)                   # Büyük fotoğraflar (JPEG) baştan yarım, çeyrek… boyda açılır
        img = img.convert("RGB")
        img.thumbnail(size)
        img.save(target, "PNG")


def replace_cover(comic, cover_path=None):
    """Kullanıcı çizgi romanının kapağını değiştirir. cover_path None ise kapak
    dosyanın 1. sayfasından yeniden üretilir. Yeni göreli yolu döndürür."""
    target = os.path.join(upload_folder(comic["id"]), "cover.png")
    if cover_path:
        store_picture(cover_path, target)
    else:
        with ComicDocument(config.to_absolute(comic["file"])) as doc:
            doc.render_fit(0, COVER_SIZE).save(target, "PNG")
    return config.to_relative(target)


def delete_upload_folder(comic_id):
    """Kullanıcı yüklemesinin klasörünü siler. Güvenlik: yalnızca uploads/
    içindeki bir klasör silinebilir."""
    folder = os.path.abspath(upload_folder(comic_id))
    uploads = os.path.abspath(config.UPLOAD_DIR)
    if os.path.dirname(folder) != uploads or not os.path.isdir(folder):
        return
    shutil.rmtree(folder, ignore_errors=True)


# =====================================================================
# HAZIR KAYITLARIN KLASÖRLERİ — data/library/builtin/<cizgi-roman-id>/
# Her hazır (yer tutucu) kaydın kendi klasörü vardır. Kullanıcı kendi sahip
# olduğu dosyayı bu klasöre koyarsa, program açılışta dosyayı kayda bağlar:
#   * bir PDF                       -> PDF okunur
#   * görsel sayfalar (001.jpg ...) -> sayfalar doğal sırayla okunur
#   * kapak.jpg / cover.png         -> (isteğe bağlı) kapak olarak kullanılır
# =====================================================================
def builtin_folder(comic_id):
    return os.path.join(config.BUILTIN_DIR, comic_id)


def ensure_builtin_folders(comic_ids):
    """Hazır kayıtların klasörleri yoksa oluşturur (boş klasör = dosya yok)."""
    for comic_id in comic_ids:
        try:
            os.makedirs(builtin_folder(comic_id), exist_ok=True)
        except OSError as error:
            log.warning("Klasör oluşturulamadı (%s): %s", comic_id, error)


def find_builtin_files(comic_id):
    """Hazır kaydın klasöründeki okunabilir dosyayı ve kapağı bulur.
    Dönüş: (dosya_yolu, kapak_yolu); bulunamayanlar boş metin."""
    folder = builtin_folder(comic_id)
    try:
        names = sorted(os.listdir(folder), key=natural_key)
    except OSError:
        return "", ""
    cover = next((os.path.join(folder, n) for n in names
                  if is_cover_name(n) and n.lower().endswith(config.IMAGE_EXTENSIONS)), "")
    pdfs = [n for n in names if n.lower().endswith(".pdf")]
    if pdfs:
        return os.path.join(folder, pdfs[0]), cover       # Birden çok PDF varsa ad sırasıyla ilki
    if list_image_pages(folder):
        return folder, cover                              # Görsel sayfalar: klasörün kendisi okunur
    return "", cover


def attach_builtin_files(record):
    """Dosyasız hazır kayda, klasöründe bulunan dosyayı bağlar (yalnızca bellekte;
    hazır veriler diske yazılmaz). Bağlandıysa True döner."""
    if not record.get("builtin") or record.get("file"):
        return False
    file_path, cover = find_builtin_files(record["id"])
    if cover and not record.get("cover"):
        record["cover"] = config.to_relative(cover)
    if not file_path:
        return False
    record["file"] = config.to_relative(file_path)
    record["file_type"] = "pdf" if file_path.lower().endswith(".pdf") else "images"
    log.info("Hazır kayda dosya bağlandı: %s -> %s", record["id"], record["file"])
    return True


# =====================================================================
# ÖRNEK KÜTÜPHANE — builtin/ klasöründeki dosyaları otomatik tanıma
# =====================================================================
def discover_builtin(known_files, existing_ids):
    """builtin/ klasöründe olup hiçbir kayıtta geçmeyen PDF/görsel/görsel
    klasörleri için hazır (builtin) çizgi roman kaydı üretir."""
    records = []
    try:
        entries = sorted(os.listdir(config.BUILTIN_DIR), key=natural_key)
    except OSError:
        return records
    for name in entries:
        path = os.path.join(config.BUILTIN_DIR, name)
        if os.path.normcase(os.path.abspath(path)) in known_files or name.startswith("."):
            continue
        if os.path.isdir(path) and name in existing_ids:
            continue                                      # Hazır bir kaydın kendi klasörü (yukarıya bakın)
        if os.path.isdir(path):
            if not list_image_pages(path):
                continue
        elif not name.lower().endswith(config.COMIC_EXTENSIONS):
            continue
        title = os.path.splitext(name)[0].replace("_", " ").replace("-", " ").strip().title() or name
        comic_id = "builtin-" + slugify(os.path.splitext(name)[0])
        while comic_id in existing_ids:
            comic_id += "-x"
        existing_ids.add(comic_id)
        records.append({
            "id": comic_id, "title": title, "issue": "", "series": "", "writer": "", "artist": "",
            "publisher": "", "year": "", "universe": "Diğer", "characters": [],
            "description": "data/library/builtin klasöründen otomatik eklendi. Bilgilerini düzenlemek için "
                           "data/seed/comics.json dosyasına kayıt ekleyin.",
            "cover": "", "file": config.to_relative(path), "builtin": True, "created_at": now_iso(),
        })
        log.info("Örnek kütüphaneye otomatik eklendi: %s", name)
    return records
