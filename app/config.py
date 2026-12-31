"""
config.py — Uygulama genelindeki sabitler.

Klasör yolları, renk paleti, yazı tipleri ve ilişki türleri burada tanımlanır.
Diğer bütün dosyalar bu değerleri buradan okur; böylece bir rengi veya klasörü
değiştirmek istediğinizde tek bir yeri düzenlemeniz yeterlidir.
"""

import os
import sys

APP_NAME = "ComicDetective"
APP_VERSION = "3.0.0"   # 2.0.0: basılı çizgi roman tasarımı · 3.0.0: 3B dedektif ofisi (menü yerine oda)

# ---------------------------------------------------------------------------
# KLASÖR YAPISI
# ---------------------------------------------------------------------------
# BASE_DIR  : Projenin ana klasörü (main.py'nin, hazır programda ComicDetective.exe'nin bulunduğu yer)
# SEED_DIR  : Uygulamayla birlikte gelen, değişmeyen başlangıç verileri
# DATA_DIR  : Çalışma verileri. Testlerde başka bir klasöre yönlendirilebilir.
FROZEN = getattr(sys, "frozen", False)                     # Python'suz çalışan hazır program mı (ComicDetective.exe)?
BASE_DIR = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SEED_DIR = os.path.join(BASE_DIR, "data", "seed")
DATA_DIR = os.environ.get("COMICDETECTIVE_DATA_DIR") or os.path.join(BASE_DIR, "data")

DB_DIR = os.path.join(DATA_DIR, "db")                      # JSON veri dosyaları
IMAGES_DIR = os.path.join(DATA_DIR, "images")
CHARACTER_IMG_DIR = os.path.join(IMAGES_DIR, "characters")  # Kullanıcının seçtiği karakter görselleri
COVER_IMG_DIR = os.path.join(IMAGES_DIR, "covers")          # Hazır çizgi roman kayıtlarına verilen kişisel kapaklar
LIBRARY_DIR = os.path.join(DATA_DIR, "library")
BUILTIN_DIR = os.path.join(LIBRARY_DIR, "builtin")          # Örnek kütüphane (sizin eklediğiniz dosyalar)
UPLOAD_DIR = os.path.join(LIBRARY_DIR, "uploads")           # Kullanıcı yüklemeleri
LOG_DIR = os.path.join(DATA_DIR, "logs")
CACHE_DIR = os.path.join(DATA_DIR, "cache")                # Küçültülmüş görsel kopyaları (silinirse yeniden oluşur)
BACKUP_DIR = os.path.join(DATA_DIR, "backups")             # Otomatik güvenlik yedekleri
# Gizli Doom sayfasının (easter egg) intro videosu. Bu klasöre bir veya birden çok
# video (MP4, MKV, WEBM, MOV, AVI) koyun; dosya adı sırasıyla art arda oynatılır.
DOOM_INTRO_DIR = os.path.join(DATA_DIR, "doom_intro")
VIDEO_EXTENSIONS = (".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v")
# Doom sayfası banner'ındaki görsel yuvaları (maske.jpg / kale.png …). Kullanıcı kendi görsellerini koyar.
DOOM_IMAGES_DIR = os.path.join(DATA_DIR, "doom_gorseller")
WINDOW_SIZE, WINDOW_MIN = (1440, 880), (1180, 720)         # Ana pencerenin açılış boyu (ekran küçükse sığdırılır) ve en küçük hâli
# Program simgesi (pencere, görev çubuğu, masaüstü kısayolu). Yoksa program kendisi çizer.
ICON_PATH = os.path.join(BASE_DIR, "assets", "comicdetective.ico")


def ensure_folders():
    """Gerekli klasörler yoksa oluşturur. Program her açıldığında çağrılır."""
    for folder in (DB_DIR, CHARACTER_IMG_DIR, COVER_IMG_DIR, BUILTIN_DIR, UPLOAD_DIR, LOG_DIR, BACKUP_DIR,
                   DOOM_INTRO_DIR, DOOM_IMAGES_DIR):
        os.makedirs(folder, exist_ok=True)


def to_relative(absolute_path):
    """Dosya yolunu DATA_DIR'e göre göreli hale getirir (JSON'da bu şekilde saklanır).
    Böylece proje klasörü başka bir yere taşınsa bile yollar bozulmaz."""
    return os.path.relpath(absolute_path, DATA_DIR).replace("\\", "/")


def to_absolute(relative_path):
    """JSON'daki göreli yolu gerçek dosya yoluna çevirir."""
    if not relative_path:
        return ""
    if os.path.isabs(relative_path):
        return relative_path
    return os.path.join(DATA_DIR, relative_path)


# ---------------------------------------------------------------------------
# TASARIM SİSTEMİ — "BASILI ÇİZGİ ROMAN"
# Sararmış gazete kâğıdı + siyah mürekkep + dört baskı rengi (sarı, kırmızı, mavi, pembe).
# Bölümler renk tonuyla değil MÜREKKEP ÇİZGİSİYLE ayrılır; köşeler keskindir.
# Anahtar adları eski temadan kalmadır: "red" = ana vurgu, "maroon" = baskı sarısı (rozet, seçili sekme),
# "gold" = baskı mavisi (ikincil vurgu, bağlantılar). Bütün sayfalar renkleri buradan okur.
# Çizim araçları: app/core/print_art.py   Pencere parçaları: app/ui/print_ui.py
# ---------------------------------------------------------------------------
COLORS = {
    "bg": "#E9DEC3",          # Sayfa: gazete kâğıdı
    "sidebar": "#FFCE1F",     # Okuyucunun üst şeridi: baskı sarısı
    "panel": "#FAF4E3",       # Panel kâğıdı
    "card": "#EFE4CA",        # Panel içindeki satırlar, düz butonlar
    "card_hover": "#FFE48A",  # Fare üzerindeyken: fosforlu kalem
    "input": "#FFFFFF",
    "border": "#17130F",      # Mürekkep çizgisi
    "text": "#17130F",
    "muted": "#574C3D",
    "faint": "#75684F",
    "red": "#D9241C",         # Ana vurgu (butonlar)
    "red_hover": "#A81811",
    "maroon": "#FFCE1F",      # Baskı sarısı: rozetler, seçili sekme
    "maroon_hover": "#F2B900",
    "gold": "#0F4C9C",        # Baskı mavisi: ikincil vurgu
    "gold_hover": "#0A3670",
    "orange": "#E85D12",
    "pink": "#D4146A",
    "cyan": "#0084B0",
    "green": "#1B7F43",
    "blue": "#0F62B8",
    "paper": "#F3E6CC",       # Araştırma masası: not kâğıdı
    "ink": "#17130F",         # Kâğıt üstündeki yazı rengi
}
# [VERİ YAPISI: DICTIONARY] Her bölüm kendi eşyasının renk takımıyla açılır. COLORS sözlüğü bütün sayfalarda
# ORTAKTIR; use_palette() onun içini değiştirir, böylece sayfa kodları hiç değişmeden o renklerle çizilir.
PALETTES = {
    "kagit": dict(COLORS, font=""),                              # masa, pano, raf: kâğıt ve mürekkep
    "atari": {                                                   # oyun salonu: karanlıkta parlayan ekran
        "bg": "#0C0A1E", "sidebar": "#0C0A1E", "panel": "#15122F", "card": "#201C47", "card_hover": "#332C73",
        "input": "#1B173D", "border": "#5B4FD6", "text": "#F5F1FF", "muted": "#C1BAEC", "faint": "#958DCB",
        "red": "#E8264E", "red_hover": "#B81A3A", "maroon": "#6A28C9", "maroon_hover": "#5520A3", "gold": "#35C8FF",
        "gold_hover": "#1FA3DA", "orange": "#FF8A2A", "pink": "#FF5FB0", "cyan": "#35C8FF", "green": "#39D98A",
        "blue": "#7FB2FF", "paper": "#F3E6CC", "ink": "#17130F", "font": ""},
    "tahta": {                                                   # kara tahta: tebeşir
        "bg": "#17342A", "sidebar": "#17342A", "panel": "#1B3D31", "card": "#22493B", "card_hover": "#30604F",
        "input": "#12291F", "border": "#CFCDB8", "text": "#F6F3E2", "muted": "#CBD8C8", "faint": "#A3B9AB",
        "red": "#C8453C", "red_hover": "#A2342C", "maroon": "#7A5C14", "maroon_hover": "#644B0E", "gold": "#F4D575",
        "gold_hover": "#DDBB52", "orange": "#F0A060", "pink": "#F2A3B8", "cyan": "#8FD6EA", "green": "#93DDA0",
        "blue": "#A9CBFF", "paper": "#F3E6CC", "ink": "#17130F", "font": "balon"},
    "metal": dict(COLORS, bg="#8A8676", panel="#E4DDC6", card="#D3CBB1", input="#F7F2E2", font=""),
}


def use_palette(name):
    """Bölüm değişince çağrılır: ortak renk sözlüğünün içini değiştirir."""
    COLORS.update(PALETTES[name])


def ink_on(color):
    """Verilen zeminde okunan yazı rengi (siyah mürekkep ya da beyaz)."""
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#17130F" if r * .299 + g * .587 + b * .114 > 150 else "#FFFFFF"


# "Gece sahnesi" renkleri: oyun alanı, dünya haritası ve okuyucu gibi koyu zeminli çizimler
NIGHT_COLORS = {
    "bg": "#101A30",          # Baskı laciverti
    "sidebar": "#121C33",
    "panel": "#17233F",
    "card": "#1D2B4B",
    "card_hover": "#2A3F6B",
    "input": "#1D2B4B",
    "border": "#3D5486",
    "text": "#FFF8E6",        # Kâğıt rengi yazı
    "muted": "#C3CCE0",
    "faint": "#93A3C6",
    "red": "#E5332A",
    "red_hover": "#B3211A",
    "maroon": "#7A1A14",      # Koyu kırmızı (seçili kart)
    "maroon_hover": "#5E130F",
    "gold": "#FFCE1F",        # Baskı sarısı
    "gold_hover": "#F2B900",
    "orange": "#FF7A1A",
    "pink": "#F0509A",
    "cyan": "#3FB6DC",
    "green": "#3FC486",
    "blue": "#6FB1FF",
    "paper": "#F3E6CC",
    "ink": "#17130F",
}
# Gizli Doom sayfası açıkken pencereye uygulanan "Latveria kalesi" teması:
# zümrüt yeşili pelerin, demir zırh grisi, eski taş ve pirinç (bronz) süslemeler.
DOOM_COLORS = {
    "bg": "#060B08",          # Kale zindanı karanlığı
    "sidebar": "#08120C",     # Koyu yosun yeşili
    "panel": "#0D1A12",
    "card": "#12241A",
    "card_hover": "#1A3324",
    "stone": "#1F2622",       # Kale taşı
    "stone_light": "#2E3832",
    "iron": "#8E9A93",        # Zırh demiri
    "iron_dark": "#4A5550",
    "green": "#1F8A4C",       # Doom pelerini
    "green_hover": "#176B3A",
    "glow": "#4BE38D",        # Büyü / ekran ışıltısı
    "brass": "#C8A65A",       # Pirinç süslemeler, başlıklar
    "text": "#E6EFE8",
    "muted": "#93A79A",
    "faint": "#4F6157",
    "ember": "#E0663B",       # Meşale közü
    "active_nav": "#123522",
}

UNIVERSE_COLORS = {
    "Marvel": "#E62429",      # Marvel kırmızısı
    "DC": "#0B6CF0",          # DC mavisi
    "Diğer": "#9B59D0",
}
UNIVERSES = ["Marvel", "DC", "Diğer"]


def universe_color(universe):
    """Evrene ait vurgu rengini döndürür (bilinmeyen evrenler mor)."""
    return UNIVERSE_COLORS.get(universe, UNIVERSE_COLORS["Diğer"])


# ---------------------------------------------------------------------------
# KARAKTER POPÜLERLİK SIRASI (ComicVerse bu sırayla listeler)
# En baştaki en önce görünür. Supergirl ve Wonder Woman özellikle başa alındı.
# Listede olmayan karakterler (ör. kullanıcının eklediği) en sonda, ada göre sıralanır.
# Sırayı değiştirmek için bu listeyi düzenlemeniz yeterlidir.
# ---------------------------------------------------------------------------
CHARACTER_POPULARITY = [
    "supergirl", "wonder-woman",
    "spider-man", "batman", "superman", "iron-man", "wolverine", "joker", "deadpool",
    "captain-america", "hulk", "thor", "harley-quinn", "black-panther", "thanos", "venom",
    "loki", "black-widow", "doctor-strange", "flash", "scarlet-witch", "green-goblin",
    "catwoman", "aquaman", "captain-marvel", "nightwing", "magneto", "professor-x",
    "jean-grey", "storm", "green-lantern", "lex-luthor", "robin", "daredevil", "bane",
    "doctor-doom", "cyclops", "poison-ivy", "two-face", "riddler", "rogue", "gambit",
    "darkseid", "hawkeye", "vision", "ant-man", "winter-soldier", "penguin", "ras-al-ghul",
    "deathstroke", "cyborg", "green-arrow", "red-hood", "batgirl", "shazam", "black-adam",
    "doctor-octopus", "ultron", "mystique", "carnage", "red-skull", "galactus", "apocalypse",
    "kingpin", "beast", "nightcrawler", "sabretooth", "juggernaut", "martian-manhunter",
    "general-zod", "doomsday", "brainiac", "black-canary", "raven", "starfire",
    "reverse-flash", "sinestro", "cheetah", "black-manta", "hellboy", "spawn",
]


# ---------------------------------------------------------------------------
# YAZI TİPLERİ (assets/fonts klasöründen yüklenir: hepsi açık lisanslı, OFL; kurulum gerekmez)
#   FONT         : Gövde metni (Cabin Condensed)
#   FONT_TITLE   : Çizgi roman harflemesi (Bangers'ın Türkçe "i" harfi düzeltilmiş hâli; hepsi büyük harf)
#   FONT_BALLOON : Konuşma balonları (Kalam)
#   FONT_MONO    : Dosya numarası, kod ve veri yapısı göstergeleri
# Dosya yüklenemezse FONT_FALLBACKS'teki Windows yazı tipleri kullanılır (bkz. widgets.load_fonts).
# ---------------------------------------------------------------------------
FONTS_DIR = os.path.join(BASE_DIR, "assets", "fonts")
FONT_FILES = {"harf": "ComicDetectiveHarf.ttf", "govde": "CabinCondensed-Regular.ttf",
              "kalin": "CabinCondensed-Bold.ttf", "balon": "Kalam-Bold.ttf"}
FONT = "Cabin Condensed"
FONT_TITLE = "ComicDetective Harf"
FONT_BALLOON = "Kalam"
CLASSIC_FONT, CLASSIC_TITLE = "Segoe UI", "Bahnschrift SemiBold Condensed"     # Yalnızca Doom sayfası
FONT_FALLBACKS = {"FONT": "Segoe UI", "FONT_TITLE": "Segoe UI Black", "FONT_BALLOON": "Segoe UI"}
FONT_MONO = "Cascadia Mono"

# ---------------------------------------------------------------------------
# İLİŞKİ TÜRLERİ (Graph kenarlarının türleri ve haritadaki renkleri)
# ---------------------------------------------------------------------------
RELATION_TYPES = {
    "dost": ("Dost", "#3FB950"),
    "dusman": ("Düşman", "#E23636"),
    "ortak": ("Ortak", "#F2B632"),
    "aile": ("Aile", "#B07CFF"),
    "akil_hocasi": ("Akıl Hocası", "#4C8DF6"),
}


def relation_label(rel_type):
    return RELATION_TYPES.get(rel_type, (rel_type, "#888888"))[0]


# Aynı renklerin kâğıt üstündeki YAZILAR için koyu tonları (çizgiler ve halkalar parlak kalır)
RELATION_INKS = {"dost": "#1B7F43", "dusman": "#C4201A", "ortak": "#8A5A00", "aile": "#6A3AB8",
                 "akil_hocasi": "#0F55A8"}


def relation_ink(rel_type):
    return RELATION_INKS.get(rel_type, COLORS["muted"])


def relation_color(rel_type):
    return RELATION_TYPES.get(rel_type, (rel_type, "#888888"))[1]


# ---------------------------------------------------------------------------
# OKUMA DURUMLARI
# ---------------------------------------------------------------------------
READING_STATUSES = {
    "okunacak": "Okunacak",
    "okunuyor": "Okunuyor",
    "okundu": "Okundu",
}
STATUS_COLORS = {
    "okunacak": "#0F62B8",
    "okunuyor": "#B85F00",
    "okundu": "#1B7F43",
}

# ---------------------------------------------------------------------------
# ARAŞTIRMA DOSYALARI (Mystery Investigation)
# ---------------------------------------------------------------------------
INVESTIGATION_STATUSES = {
    "acik": "Açık",
    "tamamlandi": "Tamamlandı",
}
# Bir araştırmanın konusu: karakter, olay ya da serbest (konusuz) araştırma
SUBJECT_KINDS = {
    "character": "Karakter",
    "event": "Olay",
    "": "Genel",
}

# ---------------------------------------------------------------------------
# KOLEKSİYON (My Collection)
# ---------------------------------------------------------------------------
MAX_RATING = 5          # Çizgi romanlar 1-5 yıldızla puanlanır (0 = puan yok)
MAX_NOTE = 2000         # Kişisel notun en fazla karakter sayısı

# ---------------------------------------------------------------------------
# AYARLAR (Settings) — user.json içindeki "settings" bölümünde saklanır
# ---------------------------------------------------------------------------
UI_SCALES = {"%90": 0.9, "%100": 1.0, "%110": 1.1, "%125": 1.25}      # Arayüz boyutu
START_PAGES = {"room": "Ofis", "dashboard": "Gece Postası", "comicverse": "Karakterler", "library": "Çizgi romanlar",
               "investigation": "Gizem panosu", "collection": "Koleksiyonum"}
READER_FITS = {"page": "Sayfaya sığdır", "width": "Genişliğe sığdır"}  # Okuyucunun açılış görünümü
ANIMATION_CHOICES = {"on": "Açık", "off": "Kapalı"}               # Geçişler, harita animasyonları
INTRO_CHOICES = {"long": "Uzun (4 sn)", "short": "Kısa (1,5 sn)", "off": "Kapalı"}   # Karakter giriş animasyonu
INTRO_DURATIONS = {"long": 4.2, "short": 1.6, "off": 0}
SETTINGS_DEFAULTS = {"ui_scale": 1.0, "start_page": "room", "reader_fit": "page",
                     "animations": "on", "character_intro": "long"}
SETTING_CHOICES = {"ui_scale": list(UI_SCALES.values()), "start_page": list(START_PAGES),
                   "reader_fit": list(READER_FITS), "animations": list(ANIMATION_CHOICES),
                   "character_intro": list(INTRO_CHOICES)}
AUTO_BACKUP_KEEP = 5    # Saklanacak otomatik yedek sayısı (eskiler silinir)

# ---------------------------------------------------------------------------
# DOSYA TÜRLERİ
# ---------------------------------------------------------------------------
IMAGE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".webp")
COMIC_EXTENSIONS = (".pdf",) + IMAGE_EXTENSIONS
MAX_UPLOAD_MB = 500   # Bir çizgi roman yüklemesi için toplam boyut üst sınırı
MAX_COMIC_PAGES = 1000  # Görsel sayfalardan oluşan bir çizgi romanda en fazla sayfa
