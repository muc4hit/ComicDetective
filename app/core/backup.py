"""
backup.py — Kullanıcı verilerini yedekleme, yedekten geri yükleme ve sıfırlama.

YEDEK DOSYASI (.zip) İÇERİĞİ
    manifest.json          -> {"app": "ComicDetective", "version", "created_at", "files"}
    db/...                 -> data/db              (JSON veri dosyaları)
    images/characters/...  -> data/images/characters (karakter görselleri)
    images/covers/...      -> data/images/covers     (hazır kayıtlara verilen kişisel kapaklar)
    library/uploads/...    -> data/library/uploads (yüklenen çizgi romanlar)

Hazır veriler (data/seed) ve örnek kütüphane yedeğe girmez; program onları zaten içerir.

GÜVENLİK
  • Geri yükleme ve sıfırlamadan ÖNCE mevcut veriler otomatik olarak
    data/backups/ klasörüne yedeklenir (yanlışlıkla silmeye karşı).
  • Yedek dosyası açılmadan önce kontrol edilir: gerçekten ComicDetective yedeği mi,
    JSON dosyaları bozuk mu, içinde izin verilen klasörlerin DIŞINA yazmaya çalışan
    ("../" gibi) tehlikeli dosya adı var mı?
"""

import json
import logging
import os
import shutil
import zipfile
from datetime import datetime

from app import config

log = logging.getLogger(__name__)

APP_ID = "ComicDetective"
# (yedekteki klasör adı, bilgisayardaki klasör)
FOLDERS = (("db", config.DB_DIR),
           ("images/characters", config.CHARACTER_IMG_DIR),
           ("images/covers", config.COVER_IMG_DIR),
           ("library/uploads", config.UPLOAD_DIR))


class BackupError(Exception):
    """Yedekleme / geri yükleme sırasında kullanıcıya gösterilecek hata."""


def default_backup_name():
    return f"ComicDetective-yedek-{datetime.now():%Y%m%d-%H%M%S}.zip"


def _iter_files():
    """Yedeğe girecek dosyalar: (yedekteki yol, gerçek yol)"""
    for prefix, folder in FOLDERS:
        for root, _dirs, files in os.walk(folder):
            for name in sorted(files):
                if name.endswith(".tmp"):          # Yarım kalmış geçici dosyalar alınmaz
                    continue
                path = os.path.join(root, name)
                relative = os.path.relpath(path, folder).replace("\\", "/")
                yield f"{prefix}/{relative}", path


def create_backup(target_path):
    """Kullanıcı verilerini zip dosyasına yazar. Dönüş: yedeklenen dosya sayısı."""
    target_path = os.path.abspath(target_path)
    if not target_path.lower().endswith(".zip"):
        target_path += ".zip"
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    temp_path = target_path + ".tmp"
    files = list(_iter_files())
    manifest = {"app": APP_ID, "version": config.APP_VERSION,
                "created_at": datetime.now().strftime("%Y-%m-%d %H:%M"), "files": len(files)}
    try:
        with zipfile.ZipFile(temp_path, "w") as archive:
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2),
                             compress_type=zipfile.ZIP_DEFLATED)
            for arcname, path in files:
                # JSON sıkıştırılır; görseller ve PDF'ler zaten sıkıştırılmış olduğu için olduğu gibi saklanır
                info = zipfile.ZipInfo.from_file(path, arcname, strict_timestamps=False)
                info.compress_type = zipfile.ZIP_DEFLATED if path.lower().endswith(".json") else zipfile.ZIP_STORED
                with open(path, "rb") as source, archive.open(info, "w") as target:
                    shutil.copyfileobj(source, target, 1 << 20)          # archive.write() 8 KB'lık parçalarla kopyalar: çok daha yavaş
        os.replace(temp_path, target_path)
    except OSError as error:
        log.exception("Yedek oluşturulamadı")
        if os.path.exists(temp_path):
            os.remove(temp_path)
        raise BackupError(f"Yedek dosyası yazılamadı: {error}") from error
    return len(files)


def auto_backup(reason):
    """data/backups/ içine otomatik güvenlik yedeği alır; en yeni AUTO_BACKUP_KEEP tanesi saklanır."""
    path = os.path.join(config.BACKUP_DIR, f"otomatik-{reason}-{datetime.now():%Y%m%d-%H%M%S}.zip")
    create_backup(path)
    for old in list_backups()[config.AUTO_BACKUP_KEEP:]:
        try:
            os.remove(old["path"])
        except OSError:
            log.warning("Eski yedek silinemedi: %s", old["path"])
    return path


def list_backups():
    """data/backups/ içindeki yedekler, en yeni önce: [{path, name, size_mb, date}]"""
    if not os.path.isdir(config.BACKUP_DIR):
        return []
    items = []
    for name in os.listdir(config.BACKUP_DIR):
        path = os.path.join(config.BACKUP_DIR, name)
        if name.lower().endswith(".zip") and os.path.isfile(path):
            stat = os.stat(path)
            items.append({"path": path, "name": name, "size_mb": round(stat.st_size / (1024 * 1024), 2),
                          "date": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M"),
                          "_mtime": stat.st_mtime})
    items.sort(key=lambda item: item["_mtime"], reverse=True)
    return items


def _is_safe_member(name):
    """Zip içindeki dosya adı yalnızca izin verilen klasörlerin içini gösteriyor mu?
    ('../../Windows/...' gibi adlarla program klasörü dışına yazılması engellenir.)"""
    if name == "manifest.json":
        return True
    if name.startswith(("/", "\\")) or ":" in name or "\\" in name:
        return False
    parts = name.split("/")
    if any(part in ("", ".", "..") for part in parts[:-1]) or parts[-1] in (".", ".."):
        return False
    return any(name.startswith(prefix + "/") for prefix, _folder in FOLDERS)


def inspect_backup(path):
    """Yedek dosyasını açmadan önce kontrol eder. Sorun yoksa manifest bilgisini döndürür."""
    if not path or not os.path.isfile(path):
        raise BackupError("Yedek dosyası bulunamadı.")
    if not zipfile.is_zipfile(path):
        raise BackupError("Seçilen dosya bir zip yedeği değil.")
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if "manifest.json" not in names:
                raise BackupError("Bu dosya bir ComicDetective yedeği değil (manifest.json yok).")
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            if not isinstance(manifest, dict) or manifest.get("app") != APP_ID:
                raise BackupError("Bu dosya bir ComicDetective yedeği değil.")
            unsafe = [n for n in names if not n.endswith("/") and not _is_safe_member(n)]
            if unsafe:
                raise BackupError("Yedek dosyasında izin verilmeyen dosya yolları var; güvenlik nedeniyle açılmadı.")
            for name in names:                       # Veri dosyaları okunabiliyor mu?
                if name.startswith("db/") and name.endswith(".json"):
                    json.loads(archive.read(name).decode("utf-8"))
            if archive.testzip() is not None:
                raise BackupError("Yedek dosyası bozuk (sıkıştırma hatası).")
    except BackupError:
        raise
    except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError, OSError, KeyError) as error:
        raise BackupError(f"Yedek dosyası bozuk veya okunamıyor: {error}") from error
    return manifest


def restore_backup(path, manifest=None):
    """Yedeği geri yükler: mevcut kullanıcı verileri yedektekilerle DEĞİŞTİRİLİR.
    Önce güvenlik yedeği alınır. Dönüş: (manifest, güvenlik_yedeği_yolu)
    manifest: yedek az önce inspect_backup() ile kontrol edildiyse onun sonucu (ikinci kez kontrol edilmez)."""
    manifest = manifest or inspect_backup(path)
    safety = auto_backup("geri-yukleme-oncesi")
    staging = os.path.join(config.DATA_DIR, ".geri-yukleniyor")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        # 1) Önce geçici klasöre çıkar (yarıda kalırsa mevcut veriler bozulmaz)
        with zipfile.ZipFile(path) as archive:
            for info in archive.infolist():
                if info.is_dir() or info.filename == "manifest.json":
                    continue
                target = os.path.join(staging, *info.filename.split("/"))
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with archive.open(info) as source, open(target, "wb") as destination:
                    shutil.copyfileobj(source, destination)
        # 2) Sonra klasörleri yerlerine koy
        for prefix, folder in FOLDERS:
            shutil.rmtree(folder, ignore_errors=True)
            extracted = os.path.join(staging, *prefix.split("/"))
            if os.path.isdir(extracted):
                shutil.move(extracted, folder)
    except OSError as error:
        log.exception("Yedek geri yüklenemedi")
        raise BackupError(f"Geri yükleme tamamlanamadı: {error}\nÖnceki verileriniz şu yedekte duruyor: "
                          f"{os.path.basename(safety)}") from error
    finally:
        shutil.rmtree(staging, ignore_errors=True)
        config.ensure_folders()
    return manifest, safety


def reset_user_data():
    """Bütün kullanıcı verilerini siler (hazır veriler kalır). Önce güvenlik yedeği alınır.
    Dönüş: güvenlik yedeğinin yolu."""
    safety = auto_backup("sifirlama-oncesi")
    failed = []
    for _prefix, folder in FOLDERS:
        try:
            if os.path.isdir(folder):
                shutil.rmtree(folder)
        except OSError as error:
            log.exception("Klasör silinemedi: %s", folder)
            failed.append(str(error))
    config.ensure_folders()
    if failed:
        raise BackupError("Bazı dosyalar silinemedi (başka bir program kullanıyor olabilir):\n" + "\n".join(failed))
    return safety
