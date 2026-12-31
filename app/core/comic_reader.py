"""
comic_reader.py — Çizgi roman dosyalarını sayfa sayfa açan okuma motoru.

Üç tür kaynak AYNI arayüzle okunur; okuyucu penceresi farkı bilmez:
    • PDF dosyası                 (PyMuPDF ile sayfa sayfa görsele çevrilir)
    • Tek bir görsel dosyası      (1 sayfalık çizgi roman)
    • İçinde görseller olan klasör (her görsel bir sayfa, dosya adına göre sıralı)

Kullanım:
    with ComicDocument(yol) as doc:
        print(doc.page_count)
        resim = doc.render(0, scale=1.5)     # 1. sayfa, %150 büyüklükte (PIL.Image)

Dosya açılamazsa ComicOpenError fırlatılır; mesajı doğrudan kullanıcıya
gösterilebilecek şekilde yazılmıştır.
"""

import json
import logging
import math
import os
import re

from PIL import Image

from app import config

log = logging.getLogger(__name__)
MAX_RENDER_SIDE = 5000      # Çok büyük yakınlaştırmada belleği korumak için piksel sınırı
_IMAGE_CACHE_SIZE = 3       # Görsel sayfalarda son açılan 3 sayfa bellekte tutulur
_counts = None              # [VERİ YAPISI: DICTIONARY] "dosya|boy|değişme zamanı" -> PDF'nin sayfa sayısı (bkz. count_pages)
# Bozuk ya da akıl almaz büyüklükteki (178 milyon pikseli aşan) bir görsel açılırken çıkabilecek hatalar
PICTURE_ERRORS = OSError, ValueError, SyntaxError, Image.DecompressionBombError


class ComicOpenError(Exception):
    """Çizgi roman dosyası açılamadığında fırlatılır."""


def engine():
    """PDF motoru (PyMuPDF). Yüklenmesi ~0,1 saniye sürer: açılışta beklenmesin diye ilk gerektiğinde yüklenir
    (program boş kalınca önceden de yükler, bkz. app/ui/warmup.py)."""
    import pymupdf
    return pymupdf


def natural_key(path):
    """'sayfa10.png' dosyasının 'sayfa2.png'den SONRA gelmesi için doğal sıralama anahtarı."""
    name = os.path.basename(path).lower()
    return [int(part) if part.isdecimal() else part for part in re.split(r"(\d+)", name)]


COVER_NAMES = ("kapak", "cover")


def is_cover_name(file_name):
    """Dosya adı (uzantısız) 'kapak' veya 'cover' ise True."""
    return os.path.splitext(file_name)[0].strip().lower() in COVER_NAMES


def list_image_pages(folder):
    """Klasördeki desteklenen görselleri doğal sırayla döndürür.
    'kapak' veya 'cover' adlı görsel sayfa sayılmaz (o dosya kapak olarak kullanılır)."""
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    files = [os.path.join(folder, n) for n in names
             if n.lower().endswith(config.IMAGE_EXTENSIONS) and not is_cover_name(n)]
    return sorted(files, key=natural_key)


def detect_kind(path):
    """'pdf', 'image' (tek görsel), 'images' (klasör) veya None."""
    if os.path.isdir(path):
        return "images"
    lower = path.lower()
    if lower.endswith(".pdf"):
        return "pdf"
    if lower.endswith(config.IMAGE_EXTENSIONS):
        return "image"
    return None


class ComicDocument:
    def __init__(self, path):
        if not path or not os.path.exists(path):
            raise ComicOpenError("Çizgi roman dosyası bulunamadı. Dosya taşınmış veya silinmiş olabilir.")
        self.path = path
        self.kind = detect_kind(path)
        self._pdf = None
        self._pages = []
        self._sizes = {}
        self._image_cache = {}

        if self.kind == "pdf":
            try:
                with open(path, "rb"):           # Virüs programı yeni bir dosyayı ilk açılışta tarar (160 MB: 0,6 sn). Onu PDF motoru
                    pass                         # beklerse bütün pencere donar; burada yalnızca bu iş parçacığı bekler
                self._pdf = engine().open(path)
            except Exception as error:   # PyMuPDF bozuk dosyalarda farklı hata türleri fırlatabilir
                raise ComicOpenError("PDF dosyası bozuk veya okunamıyor.") from error
            if self._pdf.needs_pass:
                self.close()
                raise ComicOpenError("Şifre korumalı PDF dosyaları desteklenmiyor.")
            if self._pdf.page_count == 0:
                self.close()
                raise ComicOpenError("PDF dosyasında hiç sayfa yok.")
        elif self.kind == "images":
            self._pages = list_image_pages(path)
            if not self._pages:
                raise ComicOpenError("Klasörde okunabilir görsel sayfa (JPG, PNG, WEBP) bulunamadı.")
        elif self.kind == "image":
            self._pages = [path]
        else:
            raise ComicOpenError("Desteklenmeyen dosya türü. PDF, JPG, JPEG, PNG veya WEBP kullanın.")

    # ------------------------------------------------------------------
    @property
    def page_count(self):
        return self._pdf.page_count if self._pdf is not None else len(self._pages)

    def page_size(self, index):
        """Sayfanın doğal boyutu (genişlik, yükseklik). PDF'te nokta, görselde piksel."""
        self._check_index(index)
        if index not in self._sizes:
            try:
                if self._pdf is not None:
                    rect = self._pdf[index].rect
                    self._sizes[index] = (rect.width, rect.height)
                else:
                    with Image.open(self._pages[index]) as img:
                        self._sizes[index] = img.size
            except Exception as error:       # (PyMuPDF'in hata türleri değişiyor)
                raise ComicOpenError(f"{index + 1}. sayfa okunamadı (dosya bozuk olabilir).") from error
        return self._sizes[index]

    def drawn_size(self, index, scale):
        """Sayfa bu ölçekte çizilince kaç piksel olur?"""
        size, scale = self.page_size(index), self._limited(index, scale)
        if self._pdf is not None:
            return tuple(max(1, math.ceil(side * scale - .001)) for side in size)       # PDF motoru yukarı yuvarlar
        return tuple(max(1, round(side * scale)) for side in size)

    def _limited(self, index, scale):
        return max(0.05, min(scale, MAX_RENDER_SIDE / max(self.page_size(index))))

    def render(self, index, scale):
        """Sayfayı verilen ölçekte PIL görseli olarak döndürür (1.0 = doğal boyut)."""
        size, scale = self.drawn_size(index, scale), self._limited(index, scale)
        if self._pdf is not None:
            try:
                pix = self._pdf[index].get_pixmap(matrix=engine().Matrix(scale, scale), alpha=False)
                return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            except Exception as error:
                raise ComicOpenError(f"{index + 1}. sayfa çizilemedi.") from error
        return self._load_image(index).resize(size, Image.LANCZOS if scale < 1 else Image.BICUBIC)

    def render_fit(self, index, box):
        """Sayfayı (genişlik, yükseklik) kutusuna sığacak şekilde çizer."""
        width, height = self.page_size(index)
        return self.render(index, min(box[0] / width, box[1] / height))

    def close(self):
        if self._pdf is not None:
            self._pdf.close()
            self._pdf = None
        self._image_cache.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    # ------------------------------------------------------------------
    def _check_index(self, index):
        if not 0 <= index < self.page_count:
            raise ComicOpenError(f"Geçersiz sayfa numarası: {index + 1}")

    def _load_image(self, index):
        if index not in self._image_cache:
            try:
                with Image.open(self._pages[index]) as img:
                    image = img.convert("RGB")
            except PICTURE_ERRORS as error:
                raise ComicOpenError(f"{index + 1}. sayfa okunamadı (dosya bozuk olabilir).") from error
            if len(self._image_cache) >= _IMAGE_CACHE_SIZE:
                self._image_cache.pop(next(iter(self._image_cache)))   # En eski sayfayı bellekten at
            self._image_cache[index] = image
        return self._image_cache[index]


def count_pages(path):
    """Dosyanın sayfa sayısı. Açılamazsa ComicOpenError. Program açılırken kütüphanedeki her dosya için sorulur; bu yüzden
    sayılan PDF'ler data/cache/sayfa_sayilari.json dosyasında tutulur ve dosya değişmedikçe yeniden açılmaz."""
    global _counts
    try:
        stamp = os.stat(path) if detect_kind(path) == "pdf" else None
    except OSError:
        stamp = None
    if stamp is None:
        with ComicDocument(path) as doc:
            return doc.page_count
    saved_in = os.path.join(config.CACHE_DIR, "sayfa_sayilari.json")
    if _counts is None:
        try:
            with open(saved_in, encoding="utf-8") as handle:
                _counts = dict(json.load(handle))
        except (OSError, ValueError, TypeError):
            _counts = {}
    name = os.path.normcase(os.path.abspath(path))
    key = f"{name}|{stamp.st_size}|{stamp.st_mtime_ns}"
    if not isinstance(_counts.get(key), int):
        with ComicDocument(path) as doc:
            pages = doc.page_count
        _counts = {k: v for k, v in _counts.items() if not k.startswith(name + "|")}      # dosyanın eski hâli unutulur
        _counts[key] = pages
        try:
            os.makedirs(config.CACHE_DIR, exist_ok=True)
            with open(saved_in + ".tmp", "w", encoding="utf-8") as handle:
                json.dump(_counts, handle, ensure_ascii=False, indent=1)
            os.replace(saved_in + ".tmp", saved_in)
        except OSError:
            log.warning("Sayfa sayıları saklanamadı: %s", saved_in)
    return _counts[key]
