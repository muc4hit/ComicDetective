"""
doom_lore.py — Gizli Doom sayfasının (easter egg) verileri ve küçük mantığı.

Burada arayüzden bağımsız, test edilebilir parçalar var:
  • glitch_text()   : Bozuk televizyondaki gizli girişin "sürekli değişen harfleri"
  • intro_queue()   : Intro videolarının oynatma sırası        [VERİ YAPISI: QUEUE]
  • FILM_INFO, DOOM_FILE, TIMELINE ... : Bilgi kartları        [VERİ YAPISI: DICTIONARY]
  • doom_network()  : Doom'un kanon ilişkileri                  [VERİ YAPISI: GRAPH]

Bütün metinler bu proje için kendi cümlelerimizle yazıldı; afiş, fotoğraf veya
çizgi roman sayfası gibi telifli bir görsel KULLANILMAZ. Sayfadaki kale ve maske
çizimleri tuval (Canvas) üzerinde basit şekillerle programın kendisi tarafından çizilir.

Film bilgileri (künye, takımlar, oyuncular) resmî duyurulara dayanır; sayfada
SPOILER (sürpriz bozan) bilgi yoktur. Banner'daki gerçek Doom görsellerini
kullanıcı kendisi ekler (BANNER_SLOTS; telifli görsel programla birlikte gelmez).
"""

import os
import random
import shutil

from app import config
from app.core import images
from app.core.comic_reader import natural_key
from app.core.validators import validate_image_file
from app.data_structures.queue import Queue

DOOM_ID = "doctor-doom"         # Ansiklopedideki karakter kimliği

# =====================================================================
# 1) GLITCH METNİ — gizli menü girişinin adı hiçbir zaman okunmaz
# =====================================================================
# Blok, kutu ve "bozuk sinyal" görünümlü karakterler + birkaç harf.
# (Hepsi Windows'un hazır yazı tiplerinde çizilebilen karakterlerdir.)
GLITCH_GLYPHS = "▓▒░█▚▞▙▟#@$%&?!<>/\\|=+*×ØΔΣΞΨ§¥ЖЯ0123456789ABCDEFGHKMNRVWXZ"
GLITCH_LENGTH = 9               # Televizyonda kaç karakter görüneceği (sabit uzunluk: yazı zıplamaz)


def glitch_text(rng=None, length=GLITCH_LENGTH, ghost="DOOM", ghost_chance=0.0):
    """Rastgele, okunamayan bir metin üretir.

    ghost_chance > 0 ise çok kısa bir an için gizli kelimenin (DOOM) TEK bir
    harfi yerinde belirir; kelimenin tamamı asla aynı anda görünmez. Böylece
    "bir şey saklıyor" hissi verir ama ad okunamaz.
    """
    rng = rng or random
    chars = [rng.choice(GLITCH_GLYPHS) for _ in range(length)]
    if ghost and rng.random() < ghost_chance:
        start = (length - len(ghost)) // 2
        i = rng.randrange(len(ghost))
        chars[start + i] = ghost[i]
    return "".join(chars)


def mutate_text(text, rng=None, amount=3):
    """Metindeki rastgele birkaç karakteri değiştirir (her karede tamamen yeni
    metin yerine birkaç harfin "kayması" daha gerçekçi bir glitch görünümü verir)."""
    rng = rng or random
    chars = list(text)
    for _ in range(min(amount, len(chars))):
        chars[rng.randrange(len(chars))] = rng.choice(GLITCH_GLYPHS)
    return "".join(chars)


# =====================================================================
# 2) INTRO KUYRUĞU
# =====================================================================
def video_files(folder=None):
    """Klasördeki video dosyalarını DOĞAL dosya adı sırasıyla döndürür
    (1_giris.mp4, 2_kale.mp4, 10_son.mp4)."""
    folder = folder or config.DOOM_INTRO_DIR
    try:
        names = os.listdir(folder)
    except OSError:
        return []
    files = [os.path.join(folder, n) for n in names
             if n.lower().endswith(config.VIDEO_EXTENSIONS) and os.path.isfile(os.path.join(folder, n))]
    return sorted(files, key=natural_key)


def intro_queue(folder=None):
    """Oynatılacak intro videolarını bir kuyruğa koyar.

    [VERİ YAPISI: QUEUE] Videolar dosya adı sırasıyla ENQUEUE edilir; oynatıcı
    bir video bitince baştakini DEQUEUE edip oynatır (ilk eklenen ilk oynar).
    Kuyruk boşalınca intro biter ve Doom sayfası açılır.
    """
    queue = Queue()
    for path in video_files(folder):
        queue.enqueue(path)
    return queue


def video_support():
    """Video oynatıcı paketi (ffpyplayer) kurulu mu? Kurulu değilse intro
    videosu yerine programın çizdiği kısa bir glitch geçişi gösterilir."""
    try:
        import ffpyplayer.player  # noqa: F401  (yalnızca var mı diye bakıyoruz)
    except Exception:
        return False
    return True


# =====================================================================
# 3) BİLGİ KARTLARI
# [VERİ YAPISI: DICTIONARY] Her kart "başlık -> değer" sözlüğüdür; sayfa
# satırları bu sözlükten kurar, zaman çizelgesi düğümüne tıklanınca da
# ayrıntı, yıla göre sözlükten O(1) ile bulunur.
# =====================================================================
FILM_INFO = {
    "Film": "Avengers: Doomsday",
    "Vizyon": "18 Aralık 2026 (ABD) · yurt dışında 16 Aralık'tan itibaren",
    "Yönetmen": "Anthony Russo & Joe Russo",
    "Doctor Doom": "Robert Downey Jr.",
    "Süre": "~165 dakika (ilk raporlar)",
    "Evren": "Marvel Sinema Evreni · Multiverse Saga (Faz 6)",
    "Devamı": "Avengers: Secret Wars (Aralık 2027)",
}

# Takım adı -> (renk, kısa not)
FILM_TEAMS = {
    "Yenilmezler (616)": ("#D7263D", "Sam Wilson'ın Kaptan Amerika olduğu dünya"),
    "Fantastik Dörtlü (828)": ("#4C8DF6", "Reed Richards'ın ekibi, başka bir evrenden"),
    "X-Men": ("#E8B04B", "Profesör X, Magneto, Cyclops ve diğerleri"),
    "Yeni Yenilmezler": ("#9B59D0", "Thunderbolts* ekibi, yeni adıyla"),
    "Wakanda": ("#7E57C2", "Shuri / Black Panther"),
}

# Oyuncu -> rol (resmî duyurular ve fragmanlarda gösterilenler)
FILM_CAST = {
    "Robert Downey Jr.": "Victor von Doom",
    "Chris Hemsworth": "Thor",
    "Anthony Mackie": "Sam Wilson / Kaptan Amerika",
    "Chris Evans": "Steve Rogers",
    "Pedro Pascal": "Reed Richards",
    "Vanessa Kirby": "Sue Storm",
    "Joseph Quinn": "Johnny Storm",
    "Ebon Moss-Bachrach": "Ben Grimm / Thing",
    "Paul Rudd": "Scott Lang / Ant-Man",
    "Letitia Wright": "Shuri / Black Panther",
    "Tom Hiddleston": "Loki",
    "Sebastian Stan": "Bucky Barnes",
    "Florence Pugh": "Yelena Belova",
    "Simu Liu": "Shang-Chi",
    "Patrick Stewart": "Charles Xavier",
    "Ian McKellen": "Magneto",
    "James Marsden": "Scott Summers / Cyclops",
    "Channing Tatum": "Gambit",
}

DOOM_FILE = {
    "Gerçek adı": "Victor von Doom",
    "İlk görünüş": "Fantastic Four #5 (Temmuz 1962)",
    "Yaratıcılar": "Stan Lee & Jack Kirby",
    "Ülke": "Latveria — başkent Doomstadt",
    "Unvan": "Latveria Hükümdarı · bir dönem Sorcerer Supreme",
    "Ezelî rakip": "Reed Richards (Mister Fantastic)",
    "Silahları": "Zırh, büyü, Doombot'lar, zaman platformu",
}

DOOM_ORIGIN = (
    "Latveria'da Roman bir ailede doğdu. Annesi Cynthia büyücüydü ve ruhunu Mephisto'ya kaptırdı; "
    "Victor hayatını onu kurtarmaya adadı. Amerika'da üniversitede Reed Richards ile tanıştı. Ölülerle "
    "konuşmak için kurduğu makine patlayınca yüzü yaralandı ve okuldan atıldı. Tibet'te keşişlerin "
    "yanında ilk zırhını dövdü, maskeyi henüz soğumadan taktı. Latveria'ya dönüp tahtı ele geçirdi. "
    "Bilimi ve büyüyü birlikte kullanan, sözünü her zaman tutan, kendi onur kurallarına bağlı bir hükümdar."
)

DOOM_TRAITS = ["Dahi mucit", "Büyücü", "Diplomat", "Stratejist", "Zırhlı", "Onurlu ama acımasız"]

# Kendi yazdığımız "Latveria Kanunları" (banner'da sırayla görünür)
DOOM_LAWS = [
    "Latveria'da kural tektir: Doom'un sözü.",
    "Doom yenilmez; yalnızca planını erteler.",
    "Bir hükümdar sözünü tutar. Doom her zaman tutar.",
    "Bilim ve büyü: ikisi de Doom'a hizmet eder.",
    "Çoklu evren düzensiz. Doom onu düzeltecek.",
]

# Okuma rehberi: (başlık, yıl, ekip, neden okunmalı)
READING_GUIDE = [
    ("Fantastic Four #5", 1962, "Lee / Kirby", "Doom'un ilk görünüşü: zaman platformu ve Karasakal'ın hazinesi."),
    ("Fantastic Four Annual #2", 1964, "Lee / Kirby", "Kökeni: Latveria, Reed ile rekabet ve maske."),
    ("Emperor Doom", 1987, "Michelinie / Hall", "Doom bütün dünyayı ele geçirir ve sıkılır."),
    ("Triumph and Torment", 1989, "Stern / Mignola", "Doctor Strange ile annesinin ruhu için cehenneme iner."),
    ("Books of Doom", 2005, "Brubaker / Raimondi", "Kökenin en ayrıntılı, en insanî anlatımı."),
    ("Secret Wars", 2015, "Hickman / Ribić", "Tanrı İmparator Doom ve Battleworld."),
    ("Infamous Iron Man", 2016, "Bendis / Maleev", "Doom kahraman olmayı dener."),
    ("One World Under Doom", 2025, "North / Silva", "Sorcerer Supreme Doom dünyanın hükümdarı olur."),
]

# Zaman çizelgesi: yıl -> (başlık, açıklama, tür). Tür: "cizgi" (çizgi roman) veya "film".
TIMELINE = {
    1962: ("İlk görünüş",
           "Fantastic Four #5 ile Stan Lee ve Jack Kirby, Marvel'in en büyük kötüsünü yarattı. Daha ilk sayıda "
           "bir zaman platformu kurup Fantastik Dörtlü'yü geçmişe yollar: Doom'un dahi mucit kimliği baştan bellidir.",
           "cizgi"),
    1964: ("Köken",
           "Fantastic Four Annual #2: Latveria'da geçen çocukluk, Reed Richards ile üniversite yılları, yüzünü "
           "yaralayan kaza ve demir maske. Doom'un 'kötü' değil 'trajik' bir karakter olduğu burada ortaya çıkar.",
           "cizgi"),
    1984: ("Beyonder'ın gücü",
           "İlk Secret Wars'ta kahramanlar ve kötüler uzak bir gezegende savaşırken Doom, sınırsız güce sahip "
           "Beyonder'ın gücünü çalar. Tanrısal güce ilk kez dokunur ve kısa süreliğine her şeyi yönetir.",
           "cizgi"),
    1987: ("Emperor Doom",
           "Doom bütün dünyayı zihin kontrolüyle ele geçirir. Savaşlar biter, açlık biter; ama mükemmel düzen "
           "Doom'un kendisini bile sıkar. 'Kazanmak' Doom için asıl ödül değildir.",
           "cizgi"),
    1989: ("Triumph and Torment",
           "Doom, yılda bir kez yaptığı gibi annesinin ruhunu kurtarmaya çalışır; bu kez Doctor Strange'in "
           "yardımıyla cehenneme iner ve Mephisto ile yüzleşir. Doom'un en insani hikâyelerinden biri.",
           "cizgi"),
    2005: ("Books of Doom",
           "Ed Brubaker, Doom'un çocukluğundan tahta çıkışına kadar kökenini baştan anlatır. Doom kendi ağzından "
           "konuşur: hatalarını bile başkalarına yükleyen, gururu yüzünden kaybeden bir dahi.",
           "cizgi"),
    2015: ("Tanrı İmparator",
           "Secret Wars: evrenler birbirine çarparak yok olurken Doom, Beyonder'ların gücünü alır ve kalan "
           "parçaları Battleworld'de birleştirir. MCU'nun 2027'deki Avengers: Secret Wars filmi de adını buradan alır.",
           "cizgi"),
    2016: ("Infamous Iron Man",
           "Tony Stark'ın yokluğunda Doom, Iron Man zırhını giyip iyi olmayı dener. Dünya ona güvenmez; "
           "Doom ise ilk kez 'kahraman' olmanın ne kadar zor olduğunu öğrenir.",
           "cizgi"),
    2024: ("Maske düştü",
           "Çizgi romanda Blood Hunt'ın sonunda Doom, Sorcerer Supreme unvanını alır. Aynı yaz San Diego "
           "Comic-Con'da Robert Downey Jr.'ın Doctor Doom olarak MCU'ya döneceği duyurulur.",
           "film"),
    2025: ("One World Under Doom",
           "Ryan North ve R.B. Silva'nın olayı: Doom kendini bütün dünyanın hükümdarı ilan eder ve dünya "
           "'Birleşik Latveria' olur. Kahramanlar, kâğıt üstünde haklı görünen bir diktatörle savaşmak zorundadır.",
           "cizgi"),
    2026: ("DOOMSDAY",
           "18 Aralık 2026: Avengers: Doomsday vizyonda. Yenilmezler, Fantastik Dörtlü ve X-Men ilk kez aynı "
           "filmde, aynı düşmana karşı. 64 yıl sonra Doom artık sinemanın da merkezinde.",
           "film"),
}


# Zaman çizelgesindeki her yıl için okuma (veya izleme) önerisi
READ_FOR_YEAR = {
    1962: "Fantastic Four #5 (1962)",
    1964: "Fantastic Four Annual #2 (1964)",
    1984: "Marvel Super Heroes Secret Wars #1-12 (1984-85)",
    1987: "Marvel Graphic Novel: Emperor Doom (1987)",
    1989: "Doctor Strange and Doctor Doom: Triumph and Torment (1989)",
    2005: "Books of Doom #1-6 (2005-06)",
    2015: "Secret Wars #1-9 (2015-16)",
    2016: "Infamous Iron Man #1-12 (2016-17)",
    2024: "Blood Hunt #5 (2024)",
    2025: "One World Under Doom #1-9 (2025)",
    2026: "Sinemada: Avengers: Doomsday (2026)",
}


def reading_for(year):
    """[VERİ YAPISI: DICTIONARY] Yıla göre okuma önerisi (yoksa None)."""
    return READ_FOR_YEAR.get(year)


def timeline_years():
    """Zaman çizelgesindeki yıllar (soldan sağa sıralı)."""
    return sorted(TIMELINE)


def timeline_entry(year):
    """[VERİ YAPISI: DICTIONARY] Yıla göre çizelge kaydı, O(1)."""
    return TIMELINE.get(year)


# =====================================================================
# 4) DOOM'UN AĞI
# =====================================================================
def doom_network(data):
    """Doom'un kanon ilişkilerini (komşu id, tür, not) listesi olarak döndürür.

    [VERİ YAPISI: GRAPH] Ansiklopedideki ilişki grafında Doom düğümünün
    komşuları (adjacency list) okunur; sayfa bunları Doom'un etrafına çizer.
    Yalnızca ansiklopedide gerçekten var olan karakterler döner.
    """
    result = []
    for other, edge in data.graph.neighbors(DOOM_ID):
        if data.get_character(other):
            result.append((other, edge.get("type", ""), edge.get("note", "")))
    order = {"dusman": 0, "rakip": 1, "ortak": 2}
    result.sort(key=lambda item: (order.get(item[1], 3), data.character_name(item[0])))
    return result


def doom_comics(data):
    """Kütüphanede Doctor Doom'un geçtiği bütün çizgi romanlar (yıla göre).
    Kullanıcının yüklediği Doom çizgi romanları da (karakter alanına Doom yazıldığı
    için) burada görünür."""
    return data.comics_for_character(DOOM_ID)


# =====================================================================
# 5) BANNER GÖRSEL YUVALARI (kullanıcının kendi görselleri)
# =====================================================================
# [VERİ YAPISI: DICTIONARY] yuva adı -> açıklama. Dosyalar data/doom_gorseller/<yuva>.<uzantı>
BANNER_SLOTS = {
    "maske": "Soldaki kare: Doom portresi / maskesi",
    "kale": "Sağdaki geniş alan: kale, Latveria veya bir Doom sahnesi",
}


def banner_image(slot, data=None):
    """Yuvadaki görselin yolu (yoksa None).

    'maske' yuvası boşsa ve kullanıcı ComicVerse'te Doctor Doom'a kendi portresini
    eklemişse o portre kullanılır (data verilirse)."""
    for ext in config.IMAGE_EXTENSIONS:
        path = os.path.join(config.DOOM_IMAGES_DIR, slot + ext)
        if os.path.isfile(path):
            return path
    if slot == "maske" and data is not None:
        character = data.get_character(DOOM_ID)
        if character:
            return images.character_image_path(character)
    return None


def set_banner_image(slot, source):
    """Seçilen görseli yuvaya kopyalar (eskisi silinir). Hatalı dosyada ValueError."""
    if slot not in BANNER_SLOTS:
        raise ValueError("Bilinmeyen görsel yuvası.")
    error = validate_image_file(source)
    if error:
        raise ValueError(error)
    os.makedirs(config.DOOM_IMAGES_DIR, exist_ok=True)
    ext = os.path.splitext(source)[1].lower()
    target = os.path.join(config.DOOM_IMAGES_DIR, slot + ext)
    if os.path.abspath(source) != os.path.abspath(target):
        remove_banner_image(slot)
        shutil.copyfile(source, target)
    return target


def remove_banner_image(slot):
    """Yuvadaki görseli siler (yalnızca kullanıcının koyduğu dosya; Doom portresine dokunulmaz)."""
    for ext in config.IMAGE_EXTENSIONS:
        path = os.path.join(config.DOOM_IMAGES_DIR, slot + ext)
        if os.path.isfile(path):
            os.remove(path)


# Yükleme penceresinin önceden doldurulan alanları (Doom Arşivi'nden yüklerken)
UPLOAD_PRESET = {"characters": [DOOM_ID], "universe": "Marvel", "publisher": "Marvel Comics"}
