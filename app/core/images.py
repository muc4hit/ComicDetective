"""
images.py — GÖRSEL YÖNETİM SİSTEMİ

Görsel yükleme, tasarım yer tutucular, afiş (poster) kartları, yuvarlak portreler,
sinematik arka planlar ve ikonlar burada üretilir. Arayüz dosyaları görselleri
hep bu modülden ister; bütün sonuçlar bellekte önbelleğe (cache) alınır.

KARAKTER GÖRSELLERİ (öncelik sırası)
  1) Karakter kaydındaki "image" alanı (kullanıcının formda seçtiği görsel)
  2) data/images/characters/<karakter-id>.png|jpg|jpeg|webp
     -> ComicVerse › profil › "Görsel Ekle" butonu görseli buraya kaydeder.
        Dosyayı bu adla bu klasöre elle koymak da yeterlidir (ör. batman.jpg).
  3) Hiçbiri yoksa: programın çizdiği, telifsiz SİLÜET portre (evren rengi,
     ışık hüzmeleri, yarım ton noktalar). Harfli kart yerine sinematik bir afiş.

ÇİZGİ ROMAN KAPAKLARI (öncelik sırası)
  1) data/images/covers/<id>.png (hazır kayda kullanıcının verdiği kişisel kapak)
  2) Kayıttaki "cover" (yüklemede seçilen ya da PDF/görselin 1. sayfasından üretilen)
  3) Çizgi roman dosyasının 1. sayfası (örnek kütüphane dosyaları için)
  4) Hiçbiri yoksa: programla çizilen tasarım kapak

TELİF: İnternetten otomatik görsel indirilmez. Kullanıcı yalnızca kendi sahip
olduğu görselleri ekler.

Afişler ekrandaki boyutun 2 katı çözünürlükte çizilir (RENDER); böylece yüksek
DPI ekranlarda ve %125 arayüz boyutunda da net görünür.
"""

import hashlib
import logging
import os
import random
import threading
from functools import lru_cache

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from app import config
from app.core import print_art
from app.core.comic_reader import PICTURE_ERRORS, ComicDocument, ComicOpenError

log = logging.getLogger(__name__)

WINDOWS_FONTS = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
RENDER = 2                       # Afiş çözünürlük çarpanı
INK = print_art.INK              # Afişlerin en koyu tonu (siyah mürekkep)
SQUARE = True                    # Köşeler keskin (Doom sayfası açıkken kapatılır: onun kendi görünümü var)
_font_cache = {}
_ctk_cache = {}
_mask_cache = {}                 # Yuvarlak köşe maskeleri: (boyut, yarıçap) -> maske
_pil_cache = {}                  # Ana (master) görseller: her karakter/kapak için bir kez çizilir
_fit_cache = {}                  # Ana görsellerin küçültülmüş hâlleri (bkz. _fitted)
_fit_lock = threading.Lock()


# =====================================================================
# YARDIMCILAR
# =====================================================================
def _font(file_names, size):
    """Windows yazı tipini yükler; bulunamazsa Pillow'un varsayılan yazı tipi."""
    key = (file_names, size)
    if key not in _font_cache:
        font = None
        for name in file_names:
            try:
                font = ImageFont.truetype(os.path.join(WINDOWS_FONTS, name), size)
                break
            except OSError:
                continue
        _font_cache[key] = font or ImageFont.load_default(size=size)
    return _font_cache[key]


def display_font(size):
    """Başlık yazı tipi: çizgi roman harflemesi."""
    return print_art.font("harf", size)


def body_font(size, weight="normal"):
    return print_art.font("govde" if weight == "normal" else "kalin", size * 1.08)


def _hex_to_rgb(color):
    color = color.lstrip("#")
    return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4))


def _mix(c1, c2, t):
    return tuple(int(a + (b - a) * t) for a, b in zip(c1, c2))


def _seed(text):
    """Aynı isim her zaman aynı tasarımı üretsin diye isimden sabit bir sayı türetir."""
    return int(hashlib.md5(str(text).encode("utf-8")).hexdigest()[:8], 16)


def _wrap(draw, text, font, max_width, max_lines):
    """Metni verilen genişliğe göre satırlara böler; sığmayan son satır '…' ile biter."""
    words, lines, line = str(text or "").split(), [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if draw.textlength(candidate, font=font) <= max_width or not line:
            line = candidate
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] += "…"
    for i, item in enumerate(lines):             # Tek kelime bile sığmıyorsa harf harf kısalt
        while draw.textlength(item, font=font) > max_width and len(item) > 2:
            item = item[:-2] + "…"
        lines[i] = item
    return lines


def _fitted(master, size, centering):
    """Ana görselin istenen boya kırpılmış hâli. [VERİ YAPISI: DICTIONARY] Son 300'ü saklanır; dönen resim ortaktır,
    üstüne çizilecekse önce .copy() alınmalıdır."""
    size = (int(size[0]), int(size[1]))
    if size == master.size:
        return master
    key = (id(master), size, centering)
    kept = _fit_cache.get(key)
    if kept is None or kept[0] is not master:
        kept = (master, ImageOps.fit(master, size, Image.LANCZOS, centering=centering))
        with _fit_lock:                          # arka planda da resim hazırlanır (bkz. app/ui/warmup.py)
            if len(_fit_cache) >= 300:
                for old in list(_fit_cache)[:60]:
                    del _fit_cache[old]
            _fit_cache[key] = kept
    return kept[1]


def _round_rgba(img, radius):
    """Köşeleri SAYDAM olarak yuvarlar (kart hangi zeminde olursa olsun düzgün görünür)."""
    img = img.convert("RGBA")
    if radius <= 0 or SQUARE:
        return img
    key = (img.size, radius)
    if key not in _mask_cache:                   # Aynı boyuttaki yüzlerce kart aynı maskeyi kullanır
        if len(_mask_cache) > 60:
            _mask_cache.clear()
        scale = 3
        mask = Image.new("L", (img.width * scale, img.height * scale), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, mask.width - 1, mask.height - 1], radius * scale, fill=255)
        _mask_cache[key] = mask.resize(img.size, Image.LANCZOS)
    img.putalpha(_mask_cache[key])
    return img


def _rounded(img, radius, background):
    """Görselin köşelerini yuvarlar (köşeler arka plan rengiyle doldurulur)."""
    if radius <= 0 or SQUARE:
        return img
    rgba = _round_rgba(img, radius)
    base = Image.new("RGB", img.size, _hex_to_rgb(background))
    base.paste(rgba, (0, 0), rgba)
    return base


def _ctk(pil, size):
    return ctk.CTkImage(light_image=pil, dark_image=pil, size=size)


# =====================================================================
# DİSK ÖNBELLEĞİ — büyük görsel her açılışta yeniden çözülmesin
# =====================================================================
CACHE_VERSION = 20               # Çizim kodu değişirse artırılır: eski kopyalar kullanılmaz


def _disk_path(key):
    """Anahtarın (kaynak dosya + değişme zamanı gibi) önbellek dosyası. Kaynak değişince anahtar da
    değişir; bu yüzden eski kopya yanlışlıkla gösterilmez."""
    digest = hashlib.md5(repr((CACHE_VERSION, key)).encode("utf-8")).hexdigest()
    return os.path.join(config.CACHE_DIR, f"{digest}.jpg")


def disk_cached(key, make, keep=True):
    """[VERİ YAPISI: DICTIONARY] iki katlı: önce bellek (_pil_cache), sonra disk, en son make() ile üretim.
    1-2 MB'lık görseli çözmek ~60 ms, küçültülmüş kopyayı okumak ~3 ms sürer. make() None dönerse
    (görsel açılamadı) hiçbir şey saklanmaz. keep=False: yalnızca diskte tutulur (bellek dolmasın)."""
    if key in _pil_cache:
        return _pil_cache[key]
    path = _disk_path(key)
    image = None
    try:
        with Image.open(path) as saved:
            image = saved.convert("RGB")
    except (OSError, ValueError, SyntaxError):
        image = make()
        if image is None:
            return None
        image = image.convert("RGB")
        try:
            os.makedirs(config.CACHE_DIR, exist_ok=True)
            temp = f"{path}.{threading.get_ident()}.tmp"           # Yarım dosya kalmasın
            image.save(temp, "JPEG", quality=93, subsampling=0)
            os.replace(temp, path)
        except OSError:
            log.warning("Görsel önbelleğe yazılamadı: %s", path)   # Önbelleksiz de çalışır
    if keep:
        _pil_cache[key] = image
    return image


def _prune_cache():
    """Kaynağı değişen veya silinen görsellerin eski kopyaları birikmesin: en yeni 800 dosya kalır."""
    files = [entry for entry in os.scandir(config.CACHE_DIR) if entry.is_file()]
    for entry in sorted(files, key=lambda e: e.stat().st_mtime, reverse=True)[800:]:
        os.remove(entry.path)


def open_fitted(path, size, centering):
    """Dosyayı açıp istenen boyuta kırpar. JPEG'ler doğrudan küçük çözülür (draft): çok daha hızlı."""
    with Image.open(path) as img:
        img.draft("RGB", (size[0] * 2, size[1] * 2))
        return ImageOps.fit(img.convert("RGB"), size, Image.LANCZOS, centering=centering)


def warm_up(characters):
    """Program açılınca, küçültülmüş kopyası henüz olmayan portreleri ARKA PLANDA hazırlar (yalnızca ilk
    çalıştırmada veya yeni görsel eklenince iş yapar). Pillow görsel çözerken Python kilidini bıraktığı
    için arayüz donmaz."""
    def work():
        for character in list(characters):
            try:
                path, stamp = _character_stamp(character)
                if not os.path.isfile(_disk_path(_face_key(character, path, stamp))):
                    _avatar_face(character, path, stamp, AVATAR_FACE)
            except Exception:                        # Arka plan işi: hata programı etkilemesin
                log.exception("Portre hazırlanamadı: %s", character.get("id"))
        try:
            _prune_cache()
        except OSError:
            pass
    thread = threading.Thread(target=work, name="portre-hazirlik", daemon=True)
    thread.start()
    return thread


# =====================================================================
# KARAKTER YER TUTUCUSU — sinematik silüet portre (telifsiz, programla çizilir)
# =====================================================================
MASTER_PORTRAIT = (480, 640)


def make_placeholder(name, universe, size):
    """Işın patlamasının önünde, mürekkeple basılmış gibi duran bir kahraman silüeti çizer.
    Her isim için desen (pelerin/kapüşon, amblem) ve ışınların açısı farklıdır."""
    master = disk_cached(("placeholder", name, universe),
                         lambda: _draw_silhouette(name, universe, MASTER_PORTRAIT))
    if size == MASTER_PORTRAIT:
        return master
    return ImageOps.fit(master, size, Image.LANCZOS, centering=(0.5, 0.3))


def _draw_silhouette(name, universe, size):
    W, H = size
    rnd = random.Random(_seed(name))
    accent = _hex_to_rgb(config.universe_color(universe))
    light = print_art.YELLOW if universe != "Diğer" else print_art.PAPER

    # Arka plan: evren renginde ışın patlaması + alttan yükselen baskı noktaları
    cx, cy = W * (0.5 + rnd.uniform(-0.06, 0.06)), H * 0.33
    img = print_art.burst(size, (cx / W, cy / H), accent, _mix(accent, (255, 255, 255), 0.22),
                          rays=rnd.randrange(16, 26), twist=rnd.uniform(0, 20))
    print_art.dots(img, INK, "down", cell=12, power=1.6, peak=0.75)

    # Silüet maskesi (kenarlar pürüzsüz olsun diye 2 kat büyük çizilip küçültülür)
    s = 2
    mask = Image.new("L", (W * s, H * s), 0)
    m = ImageDraw.Draw(mask)
    X = W * s / 2 + (cx - W / 2) * s
    head_w = W * s * 0.27
    head_h = head_w * 1.25
    head_top = H * s * 0.19
    variant = rnd.randrange(3)        # 0: pelerin, 1: kapüşon, 2: yaka
    if variant == 0:
        m.polygon([(X - W * s * 0.22, H * s * 0.56), (X + W * s * 0.22, H * s * 0.56),
                   (W * s * 1.05, H * s), (-W * s * 0.05, H * s)], fill=255)
    m.rounded_rectangle([X - W * s * 0.42, H * s * 0.60, X + W * s * 0.42, H * s * 1.25], radius=W * s * 0.2, fill=255)
    m.rectangle([X - W * s * 0.075, head_top + head_h * 0.7, X + W * s * 0.075, H * s * 0.64], fill=255)
    if variant == 1:
        m.ellipse([X - head_w * 0.78, head_top - head_h * 0.14, X + head_w * 0.78, head_top + head_h * 1.08], fill=255)
        m.polygon([(X - head_w * 0.78, head_top + head_h * 0.5), (X + head_w * 0.78, head_top + head_h * 0.5),
                   (X + W * s * 0.32, H * s * 0.64), (X - W * s * 0.32, H * s * 0.64)], fill=255)
    else:
        m.ellipse([X - head_w / 2, head_top, X + head_w / 2, head_top + head_h], fill=255)
    if variant == 2:
        m.polygon([(X - W * s * 0.26, H * s * 0.60), (X - W * s * 0.05, H * s * 0.60),
                   (X - W * s * 0.20, H * s * 0.50)], fill=255)
        m.polygon([(X + W * s * 0.26, H * s * 0.60), (X + W * s * 0.05, H * s * 0.60),
                   (X + W * s * 0.20, H * s * 0.50)], fill=255)
    mask = mask.resize(size, Image.LANCZOS)

    # Kenar ışığı: maske biraz genişletilip ışık rengiyle boyanır, üstüne koyu silüet gelir
    rim = mask.filter(ImageFilter.GaussianBlur(W / 90)).point(lambda v: 255 if v > 12 else 0)
    rim = rim.filter(ImageFilter.GaussianBlur(W / 160))
    img = Image.composite(Image.new("RGB", size, light), img, rim)
    img = Image.composite(Image.new("RGB", size, INK), img, mask)

    draw = ImageDraw.Draw(img)
    chest = (cx, H * 0.70)
    emblem = rnd.randrange(3)
    r = W * 0.055
    width = max(2, W // 110)
    if emblem == 0:
        draw.polygon([(chest[0], chest[1] - r), (chest[0] + r, chest[1]), (chest[0], chest[1] + r),
                      (chest[0] - r, chest[1])], outline=light, width=width)
    elif emblem == 1:
        draw.ellipse([chest[0] - r, chest[1] - r, chest[0] + r, chest[1] + r], outline=light, width=width)
    else:
        draw.line([(chest[0] - r, chest[1] - r * 0.4), (chest[0], chest[1] + r * 0.5),
                   (chest[0] + r, chest[1] - r * 0.4)], fill=light, width=width * 2)
    if variant != 1 or rnd.random() < 0.5:        # Maskeli kahraman gözleri
        eye_y = head_top / s + head_h / s * 0.47
        ew, eh, gap = W * 0.045, W * 0.014, W * 0.035
        for side in (-1, 1):                    # dış köşesi yukarı kalkık, badem biçimli göz
            ex = cx + side * (gap + ew / 2)
            draw.polygon([(ex - side * ew / 2, eye_y), (ex + side * ew / 2, eye_y - eh * 1.2),
                          (ex + side * ew * 0.3, eye_y + eh * 0.8)], fill=(245, 242, 235))
    return img


# =====================================================================
# PROGRAM SİMGESİ
# =====================================================================
def ensure_app_icon(path=None):
    """Program simgesini (.ico) çizer: sarı patlama rozeti üzerinde büyüteç. Dosya zaten varsa dokunmaz. Simgenin yolunu döndürür;
    çizilemezse None (program simgesiz de çalışır)."""
    path = path or config.ICON_PATH
    if os.path.isfile(path):
        return path
    try:
        size = 256
        img = print_art.starburst(size, print_art.YELLOW, points=13, depth=0.76, line=9).copy()
        draw = ImageDraw.Draw(img)
        draw.ellipse((62, 56, 166, 160), fill=print_art.WHITE, outline=INK, width=20)     # büyüteç camı
        draw.line((150, 144, 196, 190), fill=INK, width=32)                                # sap
        draw.line((158, 152, 190, 184), fill=print_art.RED, width=14)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        img.save(path, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
        return path
    except OSError:
        log.warning("Program simgesi oluşturulamadı: %s", path)
        return None


# =====================================================================
# KARAKTER GÖRSELLERİ
# =====================================================================
def character_image_path(character):
    """Karakterin kullanılabilir bir görsel dosyası varsa yolunu döndürür."""
    custom = config.to_absolute(character.get("image", ""))
    if custom and os.path.isfile(custom):
        return custom
    for ext in config.IMAGE_EXTENSIONS:
        path = os.path.join(config.CHARACTER_IMG_DIR, character["id"] + ext)
        if os.path.isfile(path):
            return path
    return None


def _character_stamp(character):
    path = character_image_path(character)
    return path, (os.path.getmtime(path) if path else 0)


def character_master(character):
    """Karakterin ana portresi (gerçek görsel veya silüet), önbellekli."""
    path, stamp = _character_stamp(character)
    key = ("cmaster", character["id"], character["name"], character.get("universe"), path, stamp)
    image = _pil_cache.get(key)
    if image is None:
        if path:
            def decode():
                try:
                    return open_fitted(path, MASTER_PORTRAIT, (0.5, 0.25))
                except PICTURE_ERRORS:
                    log.warning("Karakter görseli açılamadı, yer tutucu kullanılıyor: %s", path)
                    return None
            image = disk_cached(("portrait", path, stamp), decode)
        image = _pil_cache[key] = image or make_placeholder(character["name"], character.get("universe"), MASTER_PORTRAIT)
    return image


def character_pil(character, size):
    """Portre (ortak resim: üstüne çizilmez)."""
    return _fitted(character_master(character), size, (0.5, 0.25))


def character_ctk_image(character, size, radius=12, background=None):
    """Karakterin portresi (köşeleri yuvarlatılmış CTkImage, önbellekli)."""
    path, stamp = _character_stamp(character)
    key = ("char", character["id"], character["name"], character.get("universe"), size, radius, background,
           path, stamp, SQUARE)
    if key not in _ctk_cache:
        pil = character_pil(character, (size[0] * RENDER, size[1] * RENDER))
        pil = _rounded(pil, radius * RENDER, background) if background else _round_rgba(pil, radius * RENDER)
        _ctk_cache[key] = _ctk(pil, size)
    return _ctk_cache[key]


def _ink_frame(img, radius, color, width=2):
    """Afişin çevresindeki mürekkep çizgisi (Doom sayfasında köşeler yuvarlaktır, çizgi konmaz)."""
    if SQUARE:
        ImageDraw.Draw(img).rectangle([0, 0, img.width - 1, img.height - 1], outline=color + (255,), width=width * RENDER)
    return img


AVATAR_FACE = 256      # Yuvarlak portreler için bir kez kırpılan kare yüz görselinin boyutu


def _face_key(character, path, stamp):
    return "cface", character["id"], character["name"], character.get("universe"), path, stamp, 0


def _avatar_face(character, path, stamp, size):
    """Kare yüz kırpması. Küçük boylar büyük ana portreden değil, önbellekteki 256 piksellik kırpmadan üretilir."""
    if size > AVATAR_FACE:
        return ImageOps.fit(character_master(character), (size, size), Image.LANCZOS, centering=(0.5, 0.22))
    face = disk_cached(_face_key(character, path, stamp),
                       lambda: ImageOps.fit(character_master(character), (AVATAR_FACE, AVATAR_FACE), Image.LANCZOS,
                                            centering=(0.5, 0.22)))
    return face.resize((size, size), Image.LANCZOS, reducing_gap=1.3)


def face_loaded(character):
    """Yüz kırpması bellekte mi? Öyleyse avatar_pil diske uğramaz: ~0,5 ms."""
    return _face_key(character, *_character_stamp(character)) in _pil_cache


@lru_cache(maxsize=256)
def _disc(diameter, inset):
    """Kenarı yumuşak daire maskesi. inset: halkanın içinde kalan daire için kenar payı."""
    k = 3
    mask = Image.new("L", (diameter * k, diameter * k), 0)
    ImageDraw.Draw(mask).ellipse([inset * k, inset * k, (diameter - inset) * k - 1, (diameter - inset) * k - 1], fill=255)
    return mask.resize((diameter, diameter), Image.LANCZOS)


def avatar_pil(character, diameter, ring=None, ring_width=0, dim=False):
    """Yuvarlak portre (RGBA). Relationship Map düğümleri ve küçük listeler için."""
    path, stamp = _character_stamp(character)
    key = ("avatar", character["id"], character["name"], character.get("universe"), diameter, ring, ring_width,
           dim, path, stamp)
    look = _pil_cache.get(key)
    if look is None:
        look = _avatar_face(character, path, stamp, diameter)
        if dim:
            look = ImageEnhance.Brightness(ImageEnhance.Color(look).enhance(0.25)).enhance(0.38)
        if ring:
            face, look = look, Image.new("RGB", (diameter, diameter), _hex_to_rgb(ring))
            look.paste(face, (0, 0), _disc(diameter, ring_width))
        look.putalpha(_disc(diameter, 0))
        _pil_cache[key] = look
    return look


changes = 0          # görseller kaç kez değişti: kapak ve portrelerden yapılmış resimler (bkz. props.Shelf) eskidiklerini bundan anlar


def forget_character(char_id):
    """Karakter güncellendiğinde/silindiğinde önbellekteki görsellerini temizler."""
    global changes
    changes += 1
    for key in [k for k in list(_ctk_cache) if k[0] == "char" and k[1] == char_id]:
        _ctk_cache.pop(key, None)
    for key in [k for k in list(_pil_cache) if k[0] in ("cmaster", "cface", "avatar") and k[1] == char_id]:     # list(): arka
        _pil_cache.pop(key, None)                                                    # planda yeni resim ekleniyor olabilir


# =====================================================================
# ÇİZGİ ROMAN KAPAKLARI
# =====================================================================
MASTER_COVER = (600, 900)


def make_comic_placeholder(comic, size):
    """Dosyası/kapağı olmayan çizgi romanlar için tasarım kapak: yayınevi şeridi,
    baskı noktalı gökyüzü, şehir silüeti, büyük başlık ve patlama biçimli sayı rozeti."""
    key = ("cover-placeholder", comic.get("id"), comic.get("title"), comic.get("issue"), comic.get("year"),
           comic.get("universe"), comic.get("publisher"))
    return _fitted(disk_cached(key, lambda: _draw_comic_placeholder(comic, MASTER_COVER)), size, (0.5, 0.0))


def _draw_comic_placeholder(comic, size):
    W, H = size
    rnd = random.Random(_seed(comic.get("id") or comic.get("title")))
    accent = _hex_to_rgb(config.universe_color(comic.get("universe")))
    gold = print_art.YELLOW
    sky = rnd.choice((print_art.YELLOW, (242, 140, 40), (120, 196, 214), (238, 120, 130), print_art.PAPER))
    img = print_art.burst(size, (0.5, 0.72), sky, _mix(sky, (255, 255, 255), 0.35), rays=20, twist=rnd.uniform(0, 18))
    print_art.dots(img, accent, "down", cell=15, power=1.1, peak=0.9)
    draw = ImageDraw.Draw(img)
    # Şehir silüeti
    x = 0
    skyline = INK
    while x < W:
        bw = W * rnd.uniform(0.06, 0.13)
        bh = H * rnd.uniform(0.12, 0.30)
        draw.rectangle([x, H * 0.80 - bh, x + bw, H], fill=skyline)
        for wy in range(int(H * 0.80 - bh + 14), int(H * 0.80), 22):         # pencereler
            if rnd.random() < 0.35:
                draw.rectangle([x + bw * 0.3, wy, x + bw * 0.3 + 5, wy + 7], fill=_mix(gold, skyline, 0.4))
        x += bw + W * rnd.uniform(0.0, 0.02)
    draw.rectangle([0, H * 0.80, W, H], fill=skyline)

    # Yayınevi şeridi (masthead)
    band_h = H * 0.085
    draw.rectangle([0, 0, W, band_h], fill=accent)
    publisher = (comic.get("publisher") or comic.get("universe") or "COMIC").upper()
    draw.text((W * 0.05, band_h * 0.16), publisher[:24], font=display_font(int(band_h * 0.62)), fill=(255, 255, 255))
    if comic.get("year"):
        year_font = body_font(int(band_h * 0.34), "semibold")
        text = str(comic["year"])
        draw.text((W * 0.95 - draw.textlength(text, font=year_font), band_h * 0.30), text, font=year_font,
                  fill=(255, 255, 255))

    # Başlık
    title_font = display_font(int(H * 0.098))
    title = comic.get("title") or "?"
    if comic.get("builtin"):                     # (harfleme yazı tipinde küçük i, İ çizilir: hazır kayıtların İngilizce adları için yanlış)
        title = title.upper()
    lines = _wrap(draw, title, title_font, W * 0.86, 3)
    title = print_art.lettering("\n".join(lines), int(H * 0.098), fill=print_art.WHITE, plate=accent, stroke=7)
    img.paste(title, (int(W * 0.03), int(band_h + H * 0.01)), title)
    # Sayı rozeti
    if comic.get("issue"):
        cx, cy, rr = W * 0.83, H * 0.86, W * 0.12
        badge = print_art.starburst(rr * 2.5, gold, line=5)
        img.paste(badge, (int(cx - rr * 1.25), int(cy - rr * 1.25)), badge)
        text = f"#{comic['issue']}"
        f = display_font(int(rr * (0.95 if len(text) <= 3 else 0.7)))
        box = draw.textbbox((0, 0), text, font=f)
        draw.text((cx - (box[2] + box[0]) / 2, cy - (box[3] + box[1]) / 2), text, font=f, fill=INK)
    return img


_first_page_cache = {}


def cover_override(comic):
    path = os.path.join(config.COVER_IMG_DIR, f"{comic.get('id')}.png")
    return path if os.path.isfile(path) else ""


def _cover_source(comic):
    """Kapağın hangi dosyadan geldiği (önbellek anahtarı için)."""
    override = cover_override(comic)
    cover = override or config.to_absolute(comic.get("cover", ""))
    return cover, (os.path.getmtime(cover) if cover and os.path.isfile(cover) else 0)


def comic_cover_pil(comic, size):
    """Kapağı istenen boyutta PIL görseli olarak döndürür (sıra: kişisel kapak,
    kayıttaki kapak, dosyanın 1. sayfası, tasarım kapak). Ortak resim: üstüne çizilmez."""
    cover, stamp = _cover_source(comic)
    if cover and stamp:
        def decode():
            try:
                return open_fitted(cover, MASTER_COVER, (0.5, 0.0))
            except PICTURE_ERRORS:
                log.warning("Kapak açılamadı: %s", cover)
                return None
        master = disk_cached(("cover", cover, stamp), decode)
        if master is not None:
            return _fitted(master, size, (0.5, 0.0))
    file_path = config.to_absolute(comic.get("file", ""))
    if file_path and os.path.exists(file_path):
        key = ("first-page", file_path, os.path.getmtime(file_path))
        if key not in _first_page_cache:
            def render():
                try:
                    with ComicDocument(file_path) as doc:        # PDF'nin / ilk görselin 1. sayfası
                        return doc.render_fit(0, MASTER_COVER)
                except ComicOpenError:
                    return None
            _first_page_cache[key] = disk_cached(key, render)
        if _first_page_cache[key] is not None:
            return _fitted(_first_page_cache[key], size, (0.5, 0.0))
    return make_comic_placeholder(comic, size)


def comic_ctk_image(comic, size, radius=10, background=None):
    cover, stamp = _cover_source(comic)
    key = ("comic", comic["id"], comic.get("title"), comic.get("issue"), comic.get("year"),
           comic.get("universe"), size, radius, background, cover, stamp, SQUARE)
    if key not in _ctk_cache:
        pil = comic_cover_pil(comic, (size[0] * RENDER, size[1] * RENDER))
        pil = _rounded(pil, radius * RENDER, background) if background else _round_rgba(pil, radius * RENDER)
        _ctk_cache[key] = _ctk(pil, size)
    return _ctk_cache[key]


def comic_poster(comic, size, status=None, progress=None, badge=None, hover=False, radius=12):
    """Comic Library kartı: kapak + okuma durumu rozeti (sol üst) + köken rozeti
    (sağ üst) + ilerleme çubuğu (alt). hover=True: parlak, çerçeveli ve ortasında
    oynat simgesi olan sürüm.
       status: (yazı, renk) | None     badge: (yazı, zemin, yazı rengi) | None"""
    cover, stamp = _cover_source(comic)
    key = ("comic", comic["id"], "poster", comic.get("title"), comic.get("issue"), comic.get("year"),
           comic.get("universe"), comic.get("file"), size, status, progress, badge, hover, cover, stamp, SQUARE)
    if key in _ctk_cache:
        return _ctk_cache[key]
    W, H = size[0] * RENDER, size[1] * RENDER
    accent = _hex_to_rgb(config.universe_color(comic.get("universe")))
    img = comic_cover_pil(comic, (W, H)).copy()
    if hover:
        img = ImageEnhance.Brightness(img).enhance(0.72)
    draw = ImageDraw.Draw(img)
    pad = int(W * 0.06)
    small = body_font(int(H * 0.036), "bold")
    bar_h = max(4, int(H * 0.014))
    if status:              # Sol alt köşe (kapağın başlık/yayınevi kısmını kapatmasın)
        pill_h = small.size * 1.64
        _pill(draw, (pad, H - pad - pill_h - (bar_h if progress is not None else 0)), status[0].upper(), small,
              _hex_to_rgb(status[1]), (255, 255, 255))
    if badge:               # Sağ alt köşe
        text, bg, fg = badge
        width = draw.textlength(text, font=small) + small.size * 1.1
        pill_h = small.size * 1.64
        _pill(draw, (W - pad - width, H - pad - pill_h - (bar_h if progress is not None else 0)), text, small,
              _hex_to_rgb(bg), _hex_to_rgb(fg))
    if progress is not None:
        draw.rectangle([0, H - bar_h, W, H], fill=INK)
        draw.rectangle([0, H - bar_h, int(W * max(0.0, min(1.0, progress))), H], fill=print_art.YELLOW)
    if hover:
        r = W * 0.15
        cx, cy = W / 2, H / 2
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_mix(accent, INK, 0.25), outline=(255, 255, 255),
                     width=RENDER * 2)
        _glyph(draw, "play" if comic.get("file") else "info", (cx - r * 0.5, cy - r * 0.5), int(r), (255, 255, 255))
    img = _ink_frame(_round_rgba(img, radius * RENDER), radius, print_art.RED if hover else INK)
    if hover and not SQUARE:
        ImageDraw.Draw(img).rounded_rectangle([1, 1, W - 2, H - 2], radius * RENDER, outline=accent + (255,),
                                              width=2 * RENDER)
    _ctk_cache[key] = _ctk(img, size)
    return _ctk_cache[key]


def forget_comic(comic_id):
    """Çizgi roman güncellendiğinde/silindiğinde önbellekteki kapaklarını temizler."""
    global changes
    changes += 1
    for key in [k for k in _ctk_cache if k[0] == "comic" and k[1] == comic_id]:
        del _ctk_cache[key]


def new_window():
    """Yeni bir ana pencere açılıyor: Tk resimleri yalnızca yapıldıkları pencerede çalışır, eskiler unutulur."""
    _ctk_cache.clear()


def clear_cache():
    """Yedekten geri yükleme / sıfırlama sonrası bütün karakter ve kapak
    görsellerini unutur (dosyalar değişmiş olabilir). İkonlar kalır."""
    global changes
    changes += 1
    for key in [k for k in _ctk_cache if k[0] in ("char", "comic", "backdrop")]:
        del _ctk_cache[key]
    for cache in (_pil_cache, _fit_cache, _first_page_cache):
        cache.clear()


def file_preview(path, size):
    """Formda seçilen görselin küçük önizlemesi. Açılamazsa None."""
    try:
        with Image.open(path) as img:
            pil = ImageOps.fit(img.convert("RGB"), (size[0] * RENDER, size[1] * RENDER), Image.LANCZOS)
        return _ctk(pil, size)
    except PICTURE_ERRORS:
        return None


# =====================================================================
# SİNEMATİK ARKA PLANLAR (Dashboard karşılama alanı, profil ve detay başlıkları)
# =====================================================================


PAPER = (233, 223, 199)          # Polaroid kâğıdı
NOTE_PAPER = (236, 214, 140)     # Sarı not kâğıdı
INK_DARK = (28, 26, 23)
STRING_RED = (176, 32, 44)


def board_card(key, size, title, subtitle="", photo=None, stamp=None, highlight=False, note=False, label="OLAY"):
    """Araştırma panosu kartı (RGBA): fotoğraflı polaroid ya da sarı not kâğıdı;
    üstte raptiye, hafif eğiklik, yumuşak gölge. stamp: ("ŞÜPHELİ", renk) gibi bir damga.
    key: aynı kartın her çizimde aynı açıyla görünmesi için (ör. 'character:joker').
    label: not kâğıdının üstündeki küçük kırmızı başlık (ör. "OLAY", "DOSYA", "VAKA")."""
    cache_key = ("board", changes, key, size, title, subtitle, id(photo) if photo is not None else None, stamp, highlight, note, label)
    if cache_key in _pil_cache:
        return _pil_cache[cache_key]
    w, h = size
    rnd = random.Random(_seed(key))
    card = Image.new("RGBA", (w, h), (NOTE_PAPER if note else PAPER) + (255,))
    draw = ImageDraw.Draw(card)
    pad = max(5, int(w * 0.07))
    title_font_ = body_font(max(9, int(h * (0.085 if note else 0.075))), "bold")
    sub_font = body_font(max(8, int(h * 0.06)))
    if note:
        draw.text((pad, pad + h * 0.06), label, font=body_font(max(8, int(h * 0.07)), "bold"), fill=STRING_RED)
        y = pad + h * 0.20
        for line in _wrap(draw, title, title_font_, w - 2 * pad, 3):
            draw.text((pad, y), line, font=title_font_, fill=INK_DARK)
            y += title_font_.size * 1.18
        if subtitle:
            draw.text((pad, h - pad - sub_font.size * 1.3), subtitle, font=sub_font, fill=(90, 74, 40))
        for ly in range(int(h * 0.30), h - pad, max(8, int(h * 0.11))):          # defter çizgileri
            draw.line((pad, ly + title_font_.size, w - pad, ly + title_font_.size), fill=(214, 190, 120), width=1)
    else:
        photo_h = int(h * 0.70)
        if photo is not None:
            pic = ImageOps.fit(photo.convert("RGB"), (w - 2 * pad, photo_h - pad), Image.LANCZOS, centering=(0.5, 0.25))
            card.paste(pic, (pad, pad))
        y = photo_h + h * 0.02
        line = _wrap(draw, title, title_font_, w - 2 * pad, 1)[0] if title else ""
        draw.text((pad, y), line, font=title_font_, fill=INK_DARK)
        if subtitle:
            draw.text((pad, y + title_font_.size * 1.25), _wrap(draw, subtitle, sub_font, w - 2 * pad, 1)[0],
                      font=sub_font, fill=(96, 88, 76))
    if stamp:                                  # Kırmızı/altın damga, eğik
        text, color = stamp
        stamp_font = display_font(max(10, int(h * 0.11)))
        tw = int(draw.textlength(text, font=stamp_font)) + 16
        layer = Image.new("RGBA", (tw, stamp_font.size + 14), (0, 0, 0, 0))
        ld = ImageDraw.Draw(layer)
        rgb = _hex_to_rgb(color)
        ld.rectangle([1, 1, tw - 2, layer.height - 2], outline=rgb + (230,), width=3)
        ld.text((8, 3), text, font=stamp_font, fill=rgb + (230,))
        layer = layer.rotate(14, resample=Image.BICUBIC, expand=True)
        card.alpha_composite(layer, (max(0, w - layer.width - pad // 2), int(h * 0.45)))
    if highlight:
        ImageDraw.Draw(card).rectangle([0, 0, w - 1, h - 1], outline=_hex_to_rgb(config.PALETTES["kagit"]["gold"]) + (255,),
                                       width=max(3, w // 40))

    # Gölge + eğiklik + raptiye
    margin = int(max(w, h) * 0.14)
    canvas = Image.new("RGBA", (w + margin * 2, h + margin * 2), (0, 0, 0, 0))
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([margin + 4, margin + 8, margin + w + 4, margin + h + 8], fill=(0, 0, 0, 150))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(max(3, w // 22))))
    canvas.alpha_composite(card, (margin, margin))
    canvas = canvas.rotate(rnd.uniform(-5, 5), resample=Image.BICUBIC)
    draw = ImageDraw.Draw(canvas)
    cx, cy, r = canvas.width / 2 + rnd.uniform(-w * 0.1, w * 0.1), margin + max(6, h * 0.035), max(5, w * 0.055)
    draw.ellipse([cx - r + 2, cy - r + 3, cx + r + 2, cy + r + 3], fill=(0, 0, 0, 110))
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=STRING_RED + (255,))
    draw.ellipse([cx - r * 0.45, cy - r * 0.55, cx - r * 0.05, cy - r * 0.15], fill=(255, 190, 190, 255))
    _pil_cache[cache_key] = (canvas, (cx - canvas.width / 2, cy - canvas.height / 2))
    return _pil_cache[cache_key]


# =====================================================================
# İKONLAR (Windows'un "Segoe Fluent Icons / MDL2 Assets" ikon yazı tipinden çizilir)
# Bütün ikonlar aynı tasarım ailesinden gelir; emoji kullanılmaz.
# =====================================================================
ICON_GLYPHS = {
    "home": "\uE80F", "people": "\uE716", "library": "\uE8F1", "search": "\uE721",
    "link": "\uE71B", "calendar": "\uE787", "history": "\uE81C", "star": "\uE734",
    "star_filled": "\uE735", "code": "\uE943", "settings": "\uE713", "back": "\uE72B",
    "add": "\uE710", "edit": "\uE70F", "delete": "\uE74D", "map": "\uE707",
    "queue": "\uE8FD", "close": "\uE711", "refresh": "\uE72C", "next": "\uE72A",
    "info": "\uE946", "image": "\uEB9F", "book": "\uE82D", "filter": "\uE71C",
    "upload": "\uE898", "read": "\uE736", "zoom_in": "\uE8A3", "zoom_out": "\uE71F",
    "fullscreen": "\uE740", "exit_fullscreen": "\uE73F", "prev": "\uE76B", "next_page": "\uE76C",
    "fit": "\uE9A6", "fit_width": "\uE799", "check": "\uE73E", "play": "\uE768",
    "camera": "\uE722", "folder": "\uE8B7", "folder_open": "\uE838", "pin": "\uE718", "flag": "\uE7C1",
    "eye": "\uE890", "fingerprint": "\uE928", "target": "\uE81D", "lock": "\uE72E", "unlock": "\uE785",
    "note": "\uE70B", "clock": "\uE823", "warning": "\uE7BA", "photo": "\uE91B", "heart": "\uEB51",
    "heart_filled": "\uEB52", "bolt": "\uE945", "globe": "\uE774", "reading_list": "\uE7BC",
    "remove": "\uE738", "shield": "\uEA18", "chevron_left": "\uE76B", "chevron_right": "\uE76C",
    "chevron_down": "\uE70D", "grid": "\uF0E2", "list": "\uE8FD", "sparkle": "\uE945", "team": "\uE902",
    "center": "\uE9A6", "save": "\uE74E", "download": "\uE896", "lightbulb": "\uE82F",
    "game": "\uE7FC", "help": "\uE897", "undo": "\uE7A7", "pause": "\uE769",
}


def _icon_font_path():
    for file_name in ("SegoeIcons.ttf", "segmdl2.ttf"):
        candidate = os.path.join(WINDOWS_FONTS, file_name)
        if os.path.isfile(candidate):
            return candidate
    return None


def _glyph(draw, name, xy, size, color):
    """İkon yazı tipinden bir simgeyi PIL görselinin üstüne çizer (afişlerde kullanılır)."""
    path, glyph = _icon_font_path(), ICON_GLYPHS.get(name)
    if not path or not glyph:
        return
    font = _font((os.path.basename(path),), size)
    draw.text(xy, glyph, font=font, fill=color)


def draw_glyph_centered(img, name, size, color):
    """İkonu RGBA görselin tam ortasına çizer (logo rozeti)."""
    path, glyph = _icon_font_path(), ICON_GLYPHS.get(name)
    if not path or not glyph:
        return
    font = _font((os.path.basename(path),), size)
    draw = ImageDraw.Draw(img)
    box = draw.textbbox((0, 0), glyph, font=font)
    draw.text(((img.width - box[2] - box[0]) / 2, (img.height - box[3] - box[1]) / 2), glyph, font=font, fill=color)


def _pill(draw, xy, text, font, bg, fg):
    """Küçük etiket (rozet): köşeli, mürekkep çerçeveli kutu."""
    x, y = xy
    box = draw.textbbox((0, 0), text, font=font)
    pad_x, pad_y = font.size * 0.55, font.size * 0.32
    width, height = box[2] - box[0] + pad_x * 2, font.size + pad_y * 2
    draw.rectangle([x, y, x + width, y + height], fill=bg, outline=INK, width=RENDER)
    draw.text((x + pad_x - box[0], y + pad_y - box[1] + (font.size - (box[3] - box[1])) / 2), text, font=font, fill=fg)
    return width, height

def icon(name, size=18, color=None):
    """İkonu CTkImage olarak döndürür. İkon yazı tipi yoksa None (sadece metin görünür)."""
    color = color or config.COLORS["muted"]
    key = ("icon", name, size, color)
    if key in _ctk_cache:
        return _ctk_cache[key]
    glyph = ICON_GLYPHS.get(name)
    font_path = _icon_font_path()
    if not glyph or not font_path:
        _ctk_cache[key] = None
        return None
    scale = 4
    font = ImageFont.truetype(font_path, size * scale)
    img = Image.new("RGBA", (size * scale, size * scale), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    box = draw.textbbox((0, 0), glyph, font=font)
    x = (img.width - (box[2] - box[0])) / 2 - box[0]
    y = (img.height - (box[3] - box[1])) / 2 - box[1]
    draw.text((x, y), glyph, font=font, fill=_hex_to_rgb(color) + (255,))
    img = img.resize((size * RENDER, size * RENDER), Image.LANCZOS)
    _ctk_cache[key] = _ctk(img, (size, size))
    return _ctk_cache[key]


def icon_pil(name, size, color):
    """İkonun PIL hâli (tuvale basmak için); yazı tipi yoksa boş resim."""
    img = Image.new("RGBA", (int(size) * 2, int(size) * 2), (0, 0, 0, 0))
    draw_glyph_centered(img, name, int(size * 1.8), _hex_to_rgb(color) + (255,))
    return img.resize((int(size), int(size)), Image.LANCZOS)


def dot_pil(color, size):
    """Küçük renkli daire (ilişki türü göstergesi vb.) — emoji yerine."""
    big = Image.new("RGBA", (size * 4, size * 4), _hex_to_rgb(color) + (0,))
    ImageDraw.Draw(big).ellipse([0, 0, size * 4 - 1, size * 4 - 1], fill=_hex_to_rgb(color) + (255,))
    return big.resize((size, size), Image.LANCZOS)
