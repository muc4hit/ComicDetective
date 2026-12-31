"""
Testler için ortak hazırlık: uygulamanın veri klasörünü GEÇİCİ bir klasöre
yönlendirir. Böylece testler sizin gerçek verilerinize (data/db) dokunmaz.
Bu modül, app.config içe aktarılmadan ÖNCE içe aktarılmalıdır.
"""

import atexit
import logging
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

if "COMICDETECTIVE_DATA_DIR" not in os.environ:
    TEMP_DIR = tempfile.mkdtemp(prefix="comicdetective-test-")
    os.environ["COMICDETECTIVE_DATA_DIR"] = TEMP_DIR
    atexit.register(shutil.rmtree, TEMP_DIR, True)
TEMP_DIR = os.environ["COMICDETECTIVE_DATA_DIR"]

logging.disable(logging.CRITICAL)   # Testlerde beklenen hata kayıtlarını gizle


def fresh_db():
    """Kullanıcı verilerini (data/db, yüklenen çizgi romanlar, kullanıcı görselleri) siler;
    her test temiz başlar."""
    shutil.rmtree(os.path.join(TEMP_DIR, "db"), ignore_errors=True)
    shutil.rmtree(os.path.join(TEMP_DIR, "library", "uploads"), ignore_errors=True)
    for folder in ("characters", "covers"):
        target = os.path.join(TEMP_DIR, "images", folder)
        shutil.rmtree(target, ignore_errors=True)
        os.makedirs(target, exist_ok=True)       # Klasör yeniden oluşturulur (program onu hazır bekler)
