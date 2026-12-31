"""
data_manager.py — Uygulamanın VERİ MERKEZİ.

Arayüz (ui) dosyaları verilere doğrudan dokunmaz; her işlemi bu sınıf
üzerinden yapar. Dört veri yapısının da ÖRNEKLERİ (instance) burada oluşturulur:

    self.characters             -> CharacterDictionary  [VERİ YAPISI: DICTIONARY]
    self.graph                  -> RelationshipGraph    [VERİ YAPISI: GRAPH]
    self.navigation_stack       -> Stack                [VERİ YAPISI: STACK]  ComicVerse "Geri"
    self.investigation_history  -> Stack                [VERİ YAPISI: STACK]  Tamamlanan dosyalar
    self.research_queue         -> Queue                [VERİ YAPISI: QUEUE]  Araştırma sırası

Veriler data/seed (hazır) + data/db (kullanıcı) klasörlerinden okunur ve
her değişiklikten sonra data/db klasörüne kaydedilir (bkz. storage.py).
"""

import logging
import os
import random
import re
import time


from app import config
from app.core import library, world_map
from app.core.comic_reader import ComicOpenError, count_pages
from app.core.storage import JsonStore
from app.core.text_utils import normalize_text, now_iso, slugify
from app.core.validators import (validate_character, validate_comic, validate_event, validate_image_file,
                                 validate_investigation, validate_text)
from app.data_structures import CharacterDictionary, Queue, RelationshipGraph, Stack

log = logging.getLogger(__name__)

# [VERİ YAPISI: DICTIONARY] karakter id -> popülerlik sırası (0 = en popüler). ComicVerse sıralaması için.
POPULARITY_RANK = {char_id: rank for rank, char_id in enumerate(config.CHARACTER_POPULARITY)}


# ---- DEDEKTİF OYUNU (vakalar) ----------------------------------------------------
# Vaka türleri: anahtar -> (ad, kısa açıklama)
CASE_TYPES = {
    "zincir": ("Bağlantı Zinciri", "İki karakteri karakter, olay ya da çizgi roman halkalarıyla birbirine bağla."),
    "olay": ("Olay Köprüsü", "İki karakterin birlikte yer aldığı olayı ya da çizgi romanı bul."),
    "ortak": ("Ortak Bağlantı", "İki karakterin ikisiyle de bağlantılı olan gizli karakteri bul."),
    "supheli": ("Gizli Şüpheli", "İpuçlarını sırayla aç, gizli karakteri bul ve panoya iğneleyerek suçla."),
}
CASE_TYPE_ALIASES = {"baglanti": "zincir"}       # 1.7.0'daki ilk sürümün adı
# Zorluklar: ad -> (görünen ad, zincirde en kısa yolun en az ve en çok adım sayısı)
CASE_LEVELS = {"kolay": ("Kolay", 2, 2), "orta": ("Orta", 3, 3), "zor": ("Zor", 4, 6)}
# Rütbeler: (gereken toplam yıldız, rütbe adı)
RANKS = [(0, "Çaylak Dedektif"), (5, "Müfettiş"), (15, "Dedektif"), (30, "Baş Dedektif"), (60, "Efsane Dedektif")]
# "Ortak Bağlantı" sorusunda ilişki türünün iyelik hâli
REL_POSSESSIVE = {"dusman": "düşmanı", "dost": "dostu", "ortak": "ortağı (takım arkadaşı)"}


def case_stars(optimal, extra_pins, hints):
    """Bağlantı Zinciri puanı (1-3 yıldız).
    optimal   : hedefe en kısa yolun adım sayısı (BFS)
    extra_pins: zincir için gerekenden FAZLA iğnelenen kart sayısı
    hints     : kullanılan ipucu sayısı"""
    if extra_pins <= 0 and hints == 0:
        return 3
    if extra_pins <= 2 and hints <= 1:
        return 2
    return 1


def penalty_stars(penalty, free=0):
    """Ceza puanına göre yıldız: ceza = kullanılan ipucu + yanlış hamle. 'free' kadar ceza bağışlanır."""
    if penalty <= free:
        return 3
    if penalty <= free + 2:
        return 2
    return 1


def format_duration(seconds):
    """125 -> "2:05" (dakika:saniye)."""
    seconds = max(0, int(seconds or 0))
    return f"{seconds // 60}:{seconds % 60:02d}"


def detective_rank(stars):
    """Toplam yıldıza göre rütbe. Dönüş: (rütbe, sonraki rütbe | None, sonraki rütbe için gereken yıldız)."""
    current, upcoming = RANKS[0], None
    for need, name in RANKS:
        if stars >= need:
            current = (need, name)
        elif upcoming is None:
            upcoming = (need, name)
    return current[1], (upcoming[1] if upcoming else None), (upcoming[0] if upcoming else current[0])


def case_number(investigation):
    """Araştırma dosyasının numarası: 'inv-7' -> '#0007'."""
    digits = "".join(ch for ch in str(investigation.get("id", "")) if ch.isdigit())
    return f"#{int(digits):04d}" if digits else "#----"


def default_user_data():
    """data/db/user.json dosyasının varsayılan içeriği."""
    return {
        "favorite_characters": [],
        "favorite_comics": [],
        "research_queue": [],      # Queue içeriği (baştan sona sırayla)
        "investigations": [],      # Araştırma dosyaları (Mystery Investigation)
        "investigation_history": [],  # Stack içeriği: tamamlanan dosya ID'leri (alttan üste)
        "reading": {},             # comic_id -> {status, page, total_pages, ...}
        "ratings": {},             # comic_id -> 1..5 yıldız (My Collection)
        "notes": {},               # "comic:<id>" / "character:<id>" -> {text, updated_at} (kişisel notlar)
        "settings": {},            # Ayarlar (bkz. config.SETTINGS_DEFAULTS)
        "games": {},               # Oyun Salonu skorları: "cards" (Kahraman Kartları), "whoami" (Ben Kimim?)
        "reading_order": [],       # Queue içeriği: okuma sırası (çizgi roman id'leri, baştan sona)
    }


CARD_RESULT_KEYS = ("played", "won", "lost", "drawn", "best")   # Kahraman Kartları skor alanları
WHOAMI_RESULT_KEYS = ("played", "solved", "cards")               # Ben Kimim? sayaçları (+ zorluğa göre "best")
WHOAMI_LEVELS = ("kolay", "normal", "zor")                       # Ben Kimim? ve Şehir Savunması zorlukları
DEFENSE_RESULT_KEYS = ("played", "won", "defeated")              # Şehir Savunması sayaçları (+ "best")


class DataManager:
    def __init__(self):
        config.ensure_folders()
        self.store = JsonStore(config.DB_DIR, config.SEED_DIR)

        # [VERİ YAPISI: DICTIONARY] Karakter ansiklopedisi (ID -> karakter)
        self.characters = CharacterDictionary()

        # [VERİ YAPISI: GRAPH] Karakter ilişki ağı (düğüm = karakter, kenar = ilişki)
        self.graph = RelationshipGraph()

        # [VERİ YAPISI: STACK] ComicVerse'te ziyaret edilen karakterler (LIFO).
        # Oturum boyunca tutulur; en fazla 50 adım geri gidilebilir.
        self.navigation_stack = Stack(capacity=50)

        # [VERİ YAPISI: STACK] Tamamlanan araştırma dosyaları (LIFO). Kalıcıdır.
        # Dosya tamamlanınca PUSH; "Son tamamlananı geri aç" POP yapar. Böylece
        # yalnızca EN SON kapatılan dosya yeniden açılabilir (geri al mantığı).
        self.investigation_history = Stack()

        # [VERİ YAPISI: QUEUE] Araştırılmayı bekleyen karakterler ve olaylar (FIFO). Kalıcıdır.
        self.research_queue = Queue()

        # [VERİ YAPISI: QUEUE] OKUMA SIRASI: 'Okunacak' işaretlenen çizgi romanlar (FIFO). Kalıcıdır.
        # 'Okunacak' yapılınca ENQUEUE; okumaya başlanınca / listeden çıkarılınca kuyruktan çıkar
        # (baştaysa DEQUEUE, ortadaysa kuyruk bir tur döndürülür). Okuyucudaki "Sıradaki" düğmesi buradan gelir.
        self.reading_order = Queue()

        self.comics = {}                 # comic_id -> çizgi roman kaydı
        self.events = {}                 # event_id -> olay kaydı (Event Files)
        self.user = default_user_data()  # favoriler, okuma geçmişi, kuyruk, araştırmalar...
        # [VERİ YAPISI: GRAPH] Dedektif Oyunu için KARMA graf (karakter + olay + çizgi roman).
        # İlk gerektiğinde kurulur; karakter/ilişki/olay/çizgi roman kaydedilince sıfırlanır.
        self._case_graph = None

        self._load_characters()
        self._load_relationships()
        self._load_comics()
        self._load_events()
        self._load_user()

    @property
    def warnings(self):
        return self.store.warnings

    @property
    def version(self):
        """Verinin sürümü: kayıt yapılınca ya da görsel klasörleri değişince farklı olur. Sayfalar içeriklerini
        yalnızca sürüm değişmişse yeniden kurar (aksi hâlde aynı sayfaya dönmek anında olur)."""
        stamps = []
        for folder in (config.CHARACTER_IMG_DIR, config.COVER_IMG_DIR):
            try:
                stamps.append(os.stat(folder).st_mtime_ns)      # Klasöre elle görsel konursa da fark edilir
            except OSError:
                stamps.append(0)
        return (self.store.version, *stamps)

    # =================================================================
    # YÜKLEME
    # =================================================================
    def _load_characters(self):
        for record in self.store.load_collection("characters"):
            record.setdefault("universe", "Diğer")
            for key in ("powers", "allies", "enemies"):
                if not isinstance(record.get(key), list):
                    record[key] = []
            try:
                self.characters.add(record)          # Sözlüğe ekle (O(1))
                self.graph.add_node(record["id"])    # Her karakter grafta bir düğüm
            except (KeyError, ValueError) as error:
                log.warning("Karakter atlandı (%s): %s", record.get("id"), error)

    def _load_relationships(self):
        for record in self.store.load_collection("relationships"):
            a, b = record.get("source"), record.get("target")
            if a not in self.characters or b not in self.characters or a == b:
                log.warning("İlişki atlandı (karakter yok): %s - %s", a, b)
                continue
            self.graph.add_edge(a, b, record.get("type", "dost"),
                                record.get("note", ""), builtin=record["builtin"])

    def _load_comics(self):
        records = self.store.load_collection("comics")
        # Hazır kayıtların klasörleri: data/library/builtin/<id>/ içine konan dosya kayda bağlanır
        seed_ids = [r["id"] for r in records if r.get("builtin") and r.get("id")]
        library.ensure_builtin_folders(seed_ids)
        for record in records:
            library.attach_builtin_files(record)
        known_files = {os.path.normcase(os.path.abspath(config.to_absolute(r["file"])))
                       for r in records if r.get("file")}
        ids = {r.get("id") for r in records}
        # data/library/builtin/ klasörüne elle bırakılan dosyaları da örnek kütüphaneye ekle
        records += library.discover_builtin(known_files, ids)

        for record in records:
            if not record.get("id") or record["id"] in self.comics:
                continue
            if not isinstance(record.get("characters"), list):
                record["characters"] = []
            record["characters"] = [c for c in record["characters"] if c in self.characters]
            self._check_comic_file(record)
            self.comics[record["id"]] = record

    @staticmethod
    def _check_comic_file(record):
        """Dosyanın varlığını ve sayfa sayısını kontrol eder. Sonuç '_' ile başlayan
        geçici alanlara yazılır (dosyaya kaydedilmez)."""
        record["_missing"] = False
        path = config.to_absolute(record.get("file", ""))
        if not record.get("file"):
            record["file_type"] = ""
            return
        record["file_type"] = record.get("file_type") or (
            "pdf" if path.lower().endswith(".pdf") else "images")
        try:
            record["page_count"] = count_pages(path)
        except ComicOpenError as error:
            record["_missing"] = True
            log.warning("Çizgi roman dosyası açılamadı (%s): %s", record["id"], error)

    def _load_events(self):
        """Hazır olaylar (data/seed/events.json) + kullanıcı olayları (data/db/events.json)."""
        for record in self.store.load_collection("events"):
            if not record.get("id") or not record.get("title") or record["id"] in self.events:
                continue
            for key in ("characters", "comics"):
                if not isinstance(record.get(key), list):
                    record[key] = []
            # Artık var olmayan karakter / çizgi roman bağlantılarını at
            record["characters"] = [c for c in record["characters"] if c in self.characters]
            record["comics"] = [c for c in record["comics"] if c in self.comics]
            record.setdefault("universe", "Diğer")
            self.events[record["id"]] = record

    def _load_user(self):
        saved = self.store.load_db("user", default_user_data())
        for key, value in default_user_data().items():   # Eksik anahtarları tamamla
            if not isinstance(saved.get(key), type(value)):
                saved[key] = value
        saved["investigations"] = [i for i in saved["investigations"] if isinstance(i, dict) and i.get("id")]
        for investigation in saved["investigations"]:          # Eksik alanları tamamla
            for key, value in (("title", "Adsız araştırma"), ("question", ""), ("subject_kind", ""),
                               ("subject_id", ""), ("subject_name", ""), ("conclusion", ""),
                               ("created_at", ""), ("updated_at", ""), ("completed_at", "")):
                if not isinstance(investigation.get(key), str):
                    investigation[key] = value
            for key in ("notes", "evidence"):
                if not isinstance(investigation.get(key), list):
                    investigation[key] = []
            if investigation.get("status") not in config.INVESTIGATION_STATUSES:
                investigation["status"] = "acik"
            goal = investigation.get("goal")                    # Dedektif Oyunu vakası (isteğe bağlı)
            if goal is not None and not (isinstance(goal, dict) and isinstance(goal.get("target"), str)):
                investigation.pop("goal")
            elif goal is not None:
                goal["type"] = self.case_type(goal)
                for key in ("optimal", "hints", "stars", "wrong", "seconds"):
                    if not isinstance(goal.get(key), int):
                        goal[key] = 0
                for key in ("solved_at", "level", "last_hint", "rel"):
                    if not isinstance(goal.get(key), str):
                        goal[key] = ""
                for key in ("wrong_keys", "hint_log", "clues_shown", "clue_queue"):
                    if not isinstance(goal.get(key), list):
                        goal[key] = []
                    goal[key] = [item for item in goal[key] if isinstance(item, str)]
                if not isinstance(goal.get("started"), (int, float)):
                    goal["started"] = 0
        cards = saved["games"].get("cards")                       # Kahraman Kartları skorları
        cards = cards if isinstance(cards, dict) else {}
        saved["games"]["cards"] = {key: cards[key] if isinstance(cards.get(key), int) else 0
                                   for key in CARD_RESULT_KEYS}
        whoami = saved["games"].get("whoami")                     # Ben Kimim? skorları
        whoami = whoami if isinstance(whoami, dict) else {}
        best = whoami.get("best") if isinstance(whoami.get("best"), dict) else {}
        saved["games"]["whoami"] = {key: whoami[key] if isinstance(whoami.get(key), int) else 0
                                    for key in WHOAMI_RESULT_KEYS}
        saved["games"]["whoami"]["best"] = {level: best[level] if isinstance(best.get(level), int) else 0
                                            for level in WHOAMI_LEVELS}
        defense = saved["games"].get("defense")                   # Şehir Savunması skorları
        defense = defense if isinstance(defense, dict) else {}
        best = defense.get("best") if isinstance(defense.get("best"), dict) else {}
        saved["games"]["defense"] = {key: defense[key] if isinstance(defense.get(key), int) else 0
                                     for key in DEFENSE_RESULT_KEYS}
        saved["games"]["defense"]["best"] = {level: best[level] if isinstance(best.get(level), int) else 0
                                             for level in WHOAMI_LEVELS}
        self.user = saved
        # Kayıtlı kuyruğu sırasıyla yeniden oluştur (ENQUEUE)
        for item in saved["research_queue"]:
            if isinstance(item, dict) and item.get("id"):
                item.setdefault("kind", "character")      # Aşama 1-2 kayıtlarında tür yoktu
                self.research_queue.enqueue(item)
        # Tamamlanan dosyalar yığınını alttan üste doğru yeniden oluştur (PUSH).
        # Yığın kaydında olmayan tamamlanmış dosyalar (ör. elle düzenlenmiş dosya) en alta konur.
        completed = {i["id"]: i for i in saved["investigations"] if i["status"] == "tamamlandi"}
        saved_order = [i for i in dict.fromkeys(saved["investigation_history"]) if i in completed]
        missing = sorted((i for i in completed if i not in saved_order), key=lambda i: completed[i]["completed_at"])
        for inv_id in missing + saved_order:
            self.investigation_history.push(inv_id)                       # [STACK] PUSH
        # Okuma sırasını baştan sona yeniden kur (ENQUEUE). Yalnızca hâlâ 'Okunacak' olanlar girer; kuyrukta
        # olmayan 'Okunacak' kayıtlar (ör. eski sürümden gelen veri) eklenme zamanına göre sona eklenir.
        to_read = {cid for cid, rec in saved["reading"].items()
                   if isinstance(rec, dict) and rec.get("status") == "okunacak" and cid in self.comics}
        order = [cid for cid in dict.fromkeys(saved["reading_order"]) if cid in to_read]
        order += sorted(to_read - set(order), key=lambda cid: (saved["reading"][cid].get("updated_at", ""), cid))
        for comic_id in order:
            self.reading_order.enqueue(comic_id)                          # [QUEUE] ENQUEUE

    # =================================================================
    # KAYDETME
    # =================================================================
    def save_characters(self):
        self._case_graph = None            # Karma graf bir sonraki vakada yeniden kurulur
        self.store.save_user_records("characters", self.characters.all())

    def save_relationships(self):
        self._case_graph = None
        self.store.save_user_records("relationships", self.graph.edges())

    def save_user(self):
        self.user["research_queue"] = self.research_queue.to_list()
        self.user["investigation_history"] = self.investigation_history.to_list()
        self.user["reading_order"] = self.reading_order.to_list()
        self.store.save_db("user", self.user)

    def save_events(self):
        self._case_graph = None
        self.store.save_user_records("events", list(self.events.values()))

    # =================================================================
    # KARAKTERLER  (CharacterDictionary üzerinden)
    # =================================================================
    def get_character(self, char_id):
        return self.characters.get(char_id)

    def character_name(self, char_id):
        character = self.characters.get(char_id)
        return character["name"] if character else char_id

    def search_characters(self, query="", universe=None, favorites_only=False):
        """ComicVerse araması. Sonuçlar POPÜLERLİK sırasıyla döner (config.CHARACTER_POPULARITY);
        listede olmayanlar en sonda, ada göre."""
        results = self.characters.search(query, universe)      # Ada göre sıralı gelir
        if favorites_only:
            favorites = set(self.user["favorite_characters"])
            results = [c for c in results if c["id"] in favorites]
        # [VERİ YAPISI: DICTIONARY] id -> sıra numarası; her karakterin sırası O(1) ile bulunur.
        # Python'un sort'u kararlıdır: aynı sıradakiler (listede olmayanlar) ad sırasını korur.
        last = len(POPULARITY_RANK)
        results.sort(key=lambda c: POPULARITY_RANK.get(c["id"], last))
        return results

    def can_edit_character(self, char_id):
        character = self.characters.get(char_id)
        return bool(character) and not character.get("builtin")

    def add_character(self, form, image_path=None):
        """Formdan yeni karakter oluşturur. Hata varsa ValueError(mesaj) fırlatır."""
        clean, errors = validate_character(form)
        if not errors and self.characters.get_by_name(clean["name"]):
            errors.append(f"'{clean['name']}' adında bir karakter zaten var.")
        if image_path:
            image_error = validate_image_file(image_path)
            if image_error:
                errors.append(image_error)
        if errors:
            raise ValueError("\n".join(errors))

        char_id = self.characters.make_unique_id(clean["name"])
        character = dict(clean, id=char_id, image="", builtin=False, created_at=now_iso())
        if image_path:
            character["image"] = self._store_character_image(char_id, image_path)

        self.characters.add(character)        # [VERİ YAPISI: DICTIONARY] ekleme
        self.graph.add_node(char_id)          # [VERİ YAPISI: GRAPH] yeni düğüm
        self._sync_text_relations(character)
        self.save_characters()
        self.save_relationships()
        return character

    def update_character(self, char_id, form, image_path=None, remove_image=False):
        if not self.can_edit_character(char_id):
            raise PermissionError("Hazır karakterler düzenlenemez. Sadece kendi eklediğiniz karakterleri düzenleyebilirsiniz.")
        clean, errors = validate_character(form)
        existing = self.characters.get_by_name(clean["name"]) if clean["name"] else None
        if existing and existing["id"] != char_id:
            errors.append(f"'{clean['name']}' adında başka bir karakter var.")
        if image_path:
            image_error = validate_image_file(image_path)
            if image_error:
                errors.append(image_error)
        if errors:
            raise ValueError("\n".join(errors))

        if image_path:
            clean["image"] = self._store_character_image(char_id, image_path)
        elif remove_image:
            self._delete_character_image(self.characters.get(char_id))
            clean["image"] = ""
        clean["updated_at"] = now_iso()
        character = self.characters.update(char_id, clean)   # [VERİ YAPISI: DICTIONARY] güncelleme
        self._sync_text_relations(character)
        self.save_characters()
        self.save_relationships()
        return character

    def delete_character(self, char_id):
        if not self.can_edit_character(char_id):
            raise PermissionError("Hazır karakterler silinemez. Sadece kendi eklediğiniz karakterleri silebilirsiniz.")
        character = self.characters.remove(char_id)   # [VERİ YAPISI: DICTIONARY] silme
        self.graph.remove_node(char_id)               # [VERİ YAPISI: GRAPH] düğüm + kenarları silinir
        if char_id in self.user["favorite_characters"]:
            self.user["favorite_characters"].remove(char_id)
        self._delete_character_image(character)
        # Silinen karakteri bağlı olduğu her yerden çıkar: çizgi romanlar, olaylar,
        # araştırma kuyruğu ve araştırma dosyalarındaki kanıtlar
        for record in list(self.comics.values()) + list(self.events.values()):
            if char_id in record.get("characters", []):
                record["characters"].remove(char_id)
        self._forget_reference("character", char_id)
        self.user["notes"].pop(self._note_key("character", char_id), None)   # Kişisel notu da silinir
        self.save_characters()
        self.save_relationships()
        self.save_comics()
        self.save_events()
        self.save_user()

    def _store_character_image(self, char_id, source_path):
        """Seçilen görseli PNG'ye çevirip data/images/characters/<id>.png olarak kopyalar.
        Göreli yolu döndürür (JSON'a bu yazılır)."""
        target = os.path.join(config.CHARACTER_IMG_DIR, f"{char_id}.png")
        library.store_picture(source_path, target, (900, 1200))
        return config.to_relative(target)

    @staticmethod
    def _delete_character_image(character):
        if not character or not character.get("image"):
            return
        path = config.to_absolute(character["image"])
        if os.path.abspath(path).startswith(os.path.abspath(config.CHARACTER_IMG_DIR)) and os.path.isfile(path):
            try:
                os.remove(path)
            except OSError:
                log.warning("Görsel silinemedi: %s", path)

    # =================================================================
    # GÖRSEL YÖNETİMİ — karakter portreleri ve çizgi roman kapakları
    # Kullanıcı HER karaktere / çizgi romana kendi görselini verebilir. Hazır
    # (salt okunur) kayıtların kendisi DEĞİŞMEZ: görsel ayrı bir dosya olarak
    # data/images/ altında saklanır ve kullanıcı istediği an kaldırabilir.
    # İnternetten otomatik görsel indirilmez (telif hakkı); görsel yoksa
    # program şık bir yer tutucu çizer (bkz. images.py).
    # =================================================================
    def set_character_portrait(self, char_id, image_path):
        character = self.characters.get(char_id)
        if character is None:
            raise ValueError("Karakter bulunamadı.")
        error = validate_image_file(image_path)
        if error:
            raise ValueError(error)
        self._remove_portrait_files(char_id)
        relative = self._store_character_image(char_id, image_path)
        self.store.version += 1                        # Görsel değişti: sayfalar yenilensin
        if not character.get("builtin"):               # Kullanıcı karakterinde kayda da yazılır
            self.characters.update(char_id, {"image": relative})
            self.save_characters()
        return relative

    def remove_character_portrait(self, char_id):
        character = self.characters.get(char_id)
        if character is None:
            raise ValueError("Karakter bulunamadı.")
        removed = self._remove_portrait_files(char_id)
        if not character.get("builtin") and character.get("image"):
            self._delete_character_image(character)
            self.characters.update(char_id, {"image": ""})
            self.save_characters()
            removed = True
        self.store.version += 1                        # Görsel değişti: sayfalar yenilensin
        return removed

    @staticmethod
    def _remove_portrait_files(char_id):
        """data/images/characters/<id>.png|jpg|... dosyalarını siler. Bir şey silindiyse True."""
        removed = False
        for ext in config.IMAGE_EXTENSIONS:
            path = os.path.join(config.CHARACTER_IMG_DIR, char_id + ext)
            if os.path.isfile(path):
                try:
                    os.remove(path)
                    removed = True
                except OSError:
                    log.warning("Görsel silinemedi: %s", path)
        return removed

    @staticmethod
    def cover_override_path(comic_id):
        return os.path.join(config.COVER_IMG_DIR, f"{comic_id}.png")

    def set_comic_cover(self, comic_id, image_path):
        """Çizgi romana kapak verir. Kullanıcı yüklemesinde kapak kendi klasöründe
        değişir; hazır kayıtta ayrı bir kişisel kapak dosyası oluşturulur."""
        comic = self.get_comic(comic_id)
        if comic is None:
            raise ValueError("Çizgi roman bulunamadı.")
        error = validate_image_file(image_path)
        if error:
            raise ValueError(error)
        if self.can_edit_comic(comic_id) and os.path.isdir(library.upload_folder(comic_id)):
            comic["cover"] = library.replace_cover(comic, image_path)
            comic["updated_at"] = now_iso()
            self.save_comics()
            return comic["cover"]
        target = self.cover_override_path(comic_id)
        library.store_picture(image_path, target, (900, 1350))
        self.store.version += 1                        # Aynı adlı dosyanın üstüne yazıldı: sayfalar yenilensin
        return config.to_relative(target)

    def remove_comic_cover(self, comic_id):
        """Kişisel kapağı kaldırır. Kullanıcı yüklemesinde kapak 1. sayfadan yeniden üretilir."""
        comic = self.get_comic(comic_id)
        if comic is None:
            raise ValueError("Çizgi roman bulunamadı.")
        override = self.cover_override_path(comic_id)
        if os.path.isfile(override):
            os.remove(override)
            self.store.version += 1
            return True
        if self.can_edit_comic(comic_id) and self.comic_file_path(comic):
            comic["cover"] = library.replace_cover(comic, None)
            self.save_comics()
            return True
        return False

    def has_custom_cover(self, comic):
        """Kullanıcının verdiği bir kapak var mı? (Yüklemelerde kapak her zaman vardır.)"""
        return os.path.isfile(self.cover_override_path(comic["id"])) or (
            not comic.get("builtin") and bool(comic.get("cover")))

    def _sync_text_relations(self, character):
        """Formdaki 'Dostları' ve 'Düşmanları' alanlarında yazan isimler
        ansiklopedide varsa, grafa otomatik olarak ilişki (kenar) ekler."""
        for names, rel_type in ((character["allies"], "dost"), (character["enemies"], "dusman")):
            for name in names:
                other = self.characters.get_by_name(name)   # Sözlükte isimle O(1) arama
                if other and other["id"] != character["id"]:
                    self.graph.add_edge(character["id"], other["id"], rel_type, "", builtin=False)

    # =================================================================
    # FAVORİLER
    # =================================================================
    def is_favorite_character(self, char_id):
        return char_id in self.user["favorite_characters"]

    def toggle_favorite_character(self, char_id):
        favorites = self.user["favorite_characters"]
        if char_id in favorites:
            favorites.remove(char_id)
            result = False
        else:
            favorites.append(char_id)
            result = True
        self.save_user()
        return result

    def favorite_characters(self):
        return [self.characters.get(i) for i in self.user["favorite_characters"] if i in self.characters]

    # =================================================================
    # İLİŞKİLER  (RelationshipGraph üzerinden)
    # =================================================================
    def relations_of(self, char_id):
        """Bir karakterin bütün ilişkilerini ekranda gösterilecek biçimde döndürür."""
        result = []
        for other_id, edge in self.graph.neighbors(char_id):   # [VERİ YAPISI: GRAPH] komşular
            other = self.characters.get(other_id)
            if not other:
                continue
            label = config.relation_label(edge["type"])
            if edge["type"] == "akil_hocasi":
                label = "Öğrencisi" if edge["source"] == char_id else "Akıl hocası"
            result.append({
                "id": other_id, "name": other["name"], "universe": other.get("universe"),
                "type": edge["type"], "label": label, "note": edge.get("note", ""),
                "builtin": edge.get("builtin", False),
            })
        result.sort(key=lambda r: (list(config.RELATION_TYPES).index(r["type"])
                                   if r["type"] in config.RELATION_TYPES else 99, r["name"]))
        return result

    def add_relationship(self, a, b, rel_type, note=""):
        if not a or not b:
            raise ValueError("İki karakter de seçilmelidir.")
        if a == b:
            raise ValueError("Bir karakter kendisiyle ilişkilendirilemez.")
        if a not in self.characters or b not in self.characters:
            raise ValueError("Seçilen karakter bulunamadı.")
        if rel_type not in config.RELATION_TYPES:
            raise ValueError("Geçerli bir ilişki türü seçin.")
        if self.graph.has_edge(a, b):
            raise ValueError(f"{self.character_name(a)} ile {self.character_name(b)} arasında zaten bir ilişki var.")
        self.graph.add_edge(a, b, rel_type, note.strip()[:200], builtin=False)   # [VERİ YAPISI: GRAPH]
        self.save_relationships()

    def remove_relationship(self, a, b):
        edge = self.graph.get_edge(a, b)
        if edge is None:
            raise ValueError("Bu iki karakter arasında ilişki yok.")
        if edge.get("builtin"):
            raise PermissionError("Hazır ilişkiler silinemez. Sadece kendi eklediğiniz ilişkileri silebilirsiniz.")
        self.graph.remove_edge(a, b)
        self.save_relationships()

    def find_connection(self, a, b, allowed_types=None):
        """İki karakter arasındaki en kısa yolu BFS ile bulur (bkz. graph.py)."""
        return self.graph.find_path(a, b, allowed_types)   # [VERİ YAPISI: GRAPH] BFS

    # =================================================================
    # ORTAK: KARAKTER / OLAY / ÇİZGİ ROMAN REFERANSLARI
    #   Kuyruk elemanları ve kanıtlar {"kind": ..., "id": ...} biçiminde saklanır.
    # =================================================================
    def ref_exists(self, kind, ref_id):
        if kind == "character":
            return ref_id in self.characters
        if kind == "event":
            return ref_id in self.events
        if kind == "comic":
            return ref_id in self.comics
        return False

    def ref_name(self, kind, ref_id):
        """Karakter, olay veya çizgi romanın ekranda gösterilecek adı."""
        if kind == "character":
            return self.character_name(ref_id)
        if kind == "event":
            event = self.events.get(ref_id)
            return event["title"] if event else ref_id
        if kind == "comic":
            comic = self.comics.get(ref_id)
            return self.comic_display_title(comic) if comic else ref_id
        return ref_id

    def _forget_reference(self, kind, ref_id):
        """Silinen bir kaydı araştırma kuyruğundan ve dosyalardaki kanıtlardan çıkarır.
        (Dosyanın KONUSU silinirse dosya kalır; konunun adı dosyada saklı olduğu için görünmeye devam eder.)"""
        self._remove_from_queue(kind, ref_id)
        for investigation in self.user["investigations"]:
            investigation["evidence"] = [e for e in investigation.get("evidence", [])
                                         if not (e.get("kind") == kind and e.get("id") == ref_id)]

    # =================================================================
    # ARAŞTIRMA KUYRUĞU  (Queue üzerinden)
    #   Eleman: {"kind": "character" | "event", "id": ..., "added": "tarih"}
    # =================================================================
    def is_in_research_queue(self, ref_id, kind="character"):
        return any(item["id"] == ref_id and item.get("kind") == kind for item in self.research_queue)

    def enqueue_research(self, ref_id, kind="character"):
        """Karakteri veya olayı araştırma kuyruğunun SONUNA ekler. Zaten sıradaysa False."""
        if kind not in ("character", "event"):
            raise ValueError("Kuyruğa yalnızca karakter veya olay eklenebilir.")
        if not self.ref_exists(kind, ref_id):
            raise ValueError("Karakter bulunamadı." if kind == "character" else "Olay bulunamadı.")
        if self.is_in_research_queue(ref_id, kind):
            return False
        self.research_queue.enqueue({"kind": kind, "id": ref_id, "added": now_iso()})   # [QUEUE] ENQUEUE
        self.save_user()
        return True

    def dequeue_research(self):
        """Kuyruğun BAŞINDAKİ (ilk eklenen) elemanı çıkarır. Kuyruk boşsa None.
        Bu arada silinmiş karakter/olaylar atlanır."""
        while not self.research_queue.is_empty():
            item = self.research_queue.dequeue()                                   # [QUEUE] DEQUEUE
            if self.ref_exists(item.get("kind"), item["id"]):
                self.save_user()
                return item
        self.save_user()
        return None

    def _remove_from_queue(self, kind, ref_id):
        """Belirli bir elemanı kuyruktan çıkarır. Kuyrukta yalnızca baştan çıkarıp
        sona ekleyebildiğimiz için, bütün elemanlar bir tur döndürülür: aranan
        eleman tekrar eklenmez, diğerlerinin sırası değişmez."""
        for _ in range(len(self.research_queue)):
            item = self.research_queue.dequeue()                                   # [QUEUE] DEQUEUE
            if not (item.get("kind") == kind and item["id"] == ref_id):
                self.research_queue.enqueue(item)                                  # [QUEUE] ENQUEUE

    def remove_from_research_queue(self, ref_id, kind="character"):
        self._remove_from_queue(kind, ref_id)
        self.save_user()

    def clear_research_queue(self):
        self.research_queue.clear()
        self.save_user()

    def investigate_next_in_queue(self):
        """'Sıradakini araştır': kuyruğun başındaki karakter/olay çıkarılır (DEQUEUE) ve
        onun için açık bir araştırma dosyası varsa o, yoksa yeni bir dosya açılır.
        Dönüş: (dosya, yeni_mi, kuyruk_elemanı)  —  kuyruk boşsa (None, False, None)."""
        item = self.dequeue_research()
        if item is None:
            return None, False, None
        investigation, created = self.open_or_create_investigation(item["kind"], item["id"])
        return investigation, created, item

    # =================================================================
    # ÇİZGİ ROMANLAR  (Comic Library)
    # =================================================================
    def save_comics(self):
        self._case_graph = None
        self.store.save_user_records("comics", list(self.comics.values()))

    def get_comic(self, comic_id):
        return self.comics.get(comic_id)

    def comics_for_character(self, char_id):
        return sorted((c for c in self.comics.values() if char_id in c.get("characters", [])),
                      key=lambda c: c.get("year") or 0)

    def comic_display_title(self, comic):
        issue = comic.get("issue")
        return f"{comic['title']} #{issue}" if issue and f"#{issue}" not in comic["title"] else comic["title"]

    def comic_file_path(self, comic):
        """Okunabilir dosyanın tam yolu; dosya yoksa/bozuksa None."""
        if not comic or not comic.get("file") or comic.get("_missing"):
            return None
        return config.to_absolute(comic["file"])

    def can_edit_comic(self, comic_id):
        comic = self.comics.get(comic_id)
        return bool(comic) and not comic.get("builtin")

    def search_comics(self, query="", universe=None, only_mine=False, sort="title"):
        q = normalize_text(query)
        results = []
        for comic in self.comics.values():
            if universe and comic.get("universe") != universe:
                continue
            if only_mine and comic.get("builtin"):
                continue
            if q:
                text = " ".join(str(comic.get(k, "")) for k in
                                ("title", "series", "writer", "artist", "publisher", "issue", "year"))
                if q not in normalize_text(text):
                    continue
            results.append(comic)
        if sort == "year":
            results.sort(key=lambda c: (c.get("year") or 9999, normalize_text(c["title"])))
        elif sort == "recent":
            results.sort(key=lambda c: c.get("created_at", ""), reverse=True)
        else:
            results.sort(key=lambda c: (normalize_text(c["title"]), str(c.get("issue", ""))))
        return results

    def _resolve_character_names(self, names):
        """İsim listesini ansiklopedideki ID'lere çevirir. (bulunanlar, bulunamayanlar)"""
        found, unknown = [], []
        for name in names:
            character = self.characters.get_by_name(name)    # [VERİ YAPISI: DICTIONARY] isimle O(1)
            if character:
                if character["id"] not in found:
                    found.append(character["id"])
            else:
                unknown.append(name)
        return found, unknown

    def _unique_comic_id(self, title, issue):
        base = slugify(f"{title} {issue}".strip())
        candidate, number = base, 2
        while candidate in self.comics or os.path.exists(library.upload_folder(candidate)):
            candidate = f"{base}-{number}"
            number += 1
        return candidate

    def add_comic(self, form, file_paths, cover_path=None):
        """Yeni çizgi roman yükler. Dönüş: (kayıt, ansiklopedide bulunamayan isimler).
        Hatalı girişte ValueError(mesaj) fırlatır."""
        clean, errors = validate_comic(form)
        kind, file_errors = library.validate_comic_files(file_paths)
        errors += file_errors
        if cover_path:
            cover_error = validate_image_file(cover_path)
            if cover_error:
                errors.append("Kapak: " + cover_error)
        if errors:
            raise ValueError("\n".join(errors))

        character_ids, unknown = self._resolve_character_names(clean.pop("character_names"))
        comic_id = self._unique_comic_id(clean["title"], clean["issue"])
        try:
            file_info = library.import_comic_files(comic_id, kind, file_paths, cover_path)
        except (OSError, ComicOpenError) as error:
            log.exception("Çizgi roman yüklenemedi")
            raise ValueError(f"Dosya kopyalanamadı: {error}") from error
        comic = dict(clean, id=comic_id, characters=character_ids, builtin=False,
                     created_at=now_iso(), _missing=False, **file_info)
        self.comics[comic_id] = comic
        self.save_comics()
        return comic, unknown

    def update_comic(self, comic_id, form, cover_path=None, reset_cover=False):
        """Kullanıcı çizgi romanının bilgilerini (ve isteğe bağlı kapağını) günceller."""
        if not self.can_edit_comic(comic_id):
            raise PermissionError("Örnek kütüphanedeki çizgi romanlar düzenlenemez. "
                                  "Sadece kendi yüklediklerinizi düzenleyebilirsiniz.")
        clean, errors = validate_comic(form)
        if cover_path:
            cover_error = validate_image_file(cover_path)
            if cover_error:
                errors.append("Kapak: " + cover_error)
        if errors:
            raise ValueError("\n".join(errors))
        comic = self.comics[comic_id]
        character_ids, unknown = self._resolve_character_names(clean.pop("character_names"))
        if cover_path or reset_cover:
            try:
                clean["cover"] = library.replace_cover(comic, cover_path)
            except (OSError, ComicOpenError) as error:
                raise ValueError(f"Kapak kaydedilemedi: {error}") from error
        comic.update(clean, characters=character_ids, updated_at=now_iso())
        self.save_comics()
        return comic, unknown

    def delete_comic(self, comic_id):
        if not self.can_edit_comic(comic_id):
            raise PermissionError("Örnek kütüphanedeki çizgi romanlar silinemez. "
                                  "Sadece kendi yüklediklerinizi silebilirsiniz.")
        library.delete_upload_folder(comic_id)
        del self.comics[comic_id]
        self.user["reading"].pop(comic_id, None)
        self._sync_reading_order(comic_id)
        if comic_id in self.user["favorite_comics"]:
            self.user["favorite_comics"].remove(comic_id)
        for event in self.events.values():          # Olayların çizgi roman listelerinden çıkar
            if comic_id in event.get("comics", []):
                event["comics"].remove(comic_id)
        self._forget_reference("comic", comic_id)
        self.user["ratings"].pop(comic_id, None)                          # Puanı ve kişisel notu da silinir
        self.user["notes"].pop(self._note_key("comic", comic_id), None)
        self.save_comics()
        self.save_events()
        self.save_user()

    def is_favorite_comic(self, comic_id):
        return comic_id in self.user["favorite_comics"]

    def toggle_favorite_comic(self, comic_id):
        favorites = self.user["favorite_comics"]
        if comic_id in favorites:
            favorites.remove(comic_id)
        else:
            favorites.append(comic_id)
        self.save_user()
        return comic_id in favorites

    # =================================================================
    # OKUMA GEÇMİŞİ  (Reading History)
    #   user.json -> "reading": { comic_id: {status, page, total_pages,
    #                                        started_at, finished_at, updated_at, last_opened} }
    # =================================================================
    def reading_record(self, comic_id):
        record = self.user["reading"].get(comic_id)
        return record if isinstance(record, dict) else None

    def _reading_entry(self, comic_id):
        comic = self.comics.get(comic_id)
        if comic is None:
            raise ValueError("Çizgi roman bulunamadı.")
        entry = self.reading_record(comic_id)
        if entry is None:
            entry = {"status": "okunacak", "page": 0, "total_pages": comic.get("page_count", 0),
                     "started_at": "", "finished_at": "", "updated_at": now_iso(), "last_opened": ""}
            self.user["reading"][comic_id] = entry
        return entry

    # ---- Okuma sırası  [VERİ YAPISI: QUEUE] ------------------------------------
    def _remove_from_reading_order(self, comic_id):
        """Çizgi romanı okuma sırasından çıkarır. Kuyruğun başındaysa doğrudan DEQUEUE (O(1));
        ortadaysa kuyruk bir tur döndürülür: her eleman baştan çıkarılıp (aranan hariç) sona eklenir."""
        if self.reading_order.peek() == comic_id:
            self.reading_order.dequeue()                                         # [QUEUE] DEQUEUE
            return
        for _ in range(len(self.reading_order)):
            item = self.reading_order.dequeue()                                  # [QUEUE] DEQUEUE
            if item != comic_id:
                self.reading_order.enqueue(item)                                 # [QUEUE] ENQUEUE

    def _sync_reading_order(self, comic_id):
        """Okuma sırası = 'Okunacak' durumundaki çizgi romanlar. Durum 'Okunacak' olunca sona eklenir
        (ENQUEUE), başka bir duruma geçince (okumaya başlandı, okundu, listeden çıkarıldı) sıradan çıkar."""
        record = self.reading_record(comic_id)
        waiting = bool(record) and record.get("status") == "okunacak"
        queued = comic_id in self.reading_order.to_list()
        if waiting and not queued:
            self.reading_order.enqueue(comic_id)                                 # [QUEUE] ENQUEUE
        elif queued and not waiting:
            self._remove_from_reading_order(comic_id)

    def set_reading_status(self, comic_id, status):
        """Durumu elle değiştirir: 'okunacak', 'okunuyor', 'okundu' veya None (listeden çıkar)."""
        if status is None:
            self.user["reading"].pop(comic_id, None)
            self._sync_reading_order(comic_id)
            self.save_user()
            return
        if status not in config.READING_STATUSES:
            raise ValueError("Geçersiz okuma durumu.")
        entry = self._reading_entry(comic_id)
        entry["status"] = status
        entry["updated_at"] = now_iso()
        if status == "okunuyor" and not entry.get("started_at"):
            entry["started_at"] = now_iso()
        if status == "okundu":
            entry["finished_at"] = now_iso()
            if entry.get("total_pages"):
                entry["page"] = entry["total_pages"]
        self._sync_reading_order(comic_id)
        self.save_user()

    def update_reading_progress(self, comic_id, page, total_pages):
        """Okuyucu her sayfa değiştiğinde çağırır (page 1'den başlar).
        Son sayfaya gelindiyse durum otomatik 'okundu' olur ve True döner."""
        entry = self._reading_entry(comic_id)
        entry.update(page=page, total_pages=total_pages, updated_at=now_iso(), last_opened=now_iso())
        finished_now = False
        if total_pages and page >= total_pages and entry.get("status") != "okundu":
            entry["status"] = "okundu"
            entry["finished_at"] = now_iso()
            finished_now = True
        elif entry.get("status") not in ("okunuyor", "okundu"):
            entry["status"] = "okunuyor"
            entry["started_at"] = entry.get("started_at") or now_iso()
        self._sync_reading_order(comic_id)          # Okumaya başlandı: okuma sırasından çıkar
        self.save_user()
        return finished_now

    def resume_page(self, comic_id):
        """'Kaldığım yerden devam' için 1'den başlayan sayfa numarası.
        Bitmiş bir çizgi roman yeniden açılırsa baştan başlar."""
        entry = self.reading_record(comic_id)
        comic = self.comics.get(comic_id) or {}
        total = comic.get("page_count") or 0
        if not entry or not total:
            return 1
        page = entry.get("page") or 1
        return 1 if page >= total or page < 1 else page

    def reading_progress(self, comic_id):
        """0.0 ile 1.0 arasında ilerleme oranı."""
        entry = self.reading_record(comic_id)
        if not entry or not entry.get("total_pages"):
            return 1.0 if entry and entry.get("status") == "okundu" else 0.0
        return min(1.0, (entry.get("page") or 0) / entry["total_pages"])

    def reading_list(self, status=None):
        """[(çizgi roman, kayıt), ...] — en son güncellenen önce."""
        items = [(self.comics[cid], rec) for cid, rec in self.user["reading"].items()
                 if isinstance(rec, dict) and cid in self.comics and (status is None or rec.get("status") == status)]
        items.sort(key=lambda pair: pair[1].get("updated_at", ""), reverse=True)
        return items

    def recent_reads(self, limit=5):
        """Okuyucuda açılmış çizgi romanlar, en son açılan önce."""
        items = [(self.comics[cid], rec) for cid, rec in self.user["reading"].items()
                 if isinstance(rec, dict) and cid in self.comics and rec.get("last_opened")]
        items.sort(key=lambda pair: pair[1]["last_opened"], reverse=True)
        return items[:limit]

    def continue_reading(self):
        """Dashboard 'Kaldığın Yerden Devam Et': en son açılan, yarım kalmış ve
        dosyası okunabilir çizgi roman -> (çizgi roman, kayıt) ya da None."""
        for comic, record in self.recent_reads(limit=len(self.comics)):
            if record.get("status") == "okunuyor" and self.comic_file_path(comic):
                return comic, record
        return None

    def reading_counts(self):
        counts = {status: 0 for status in config.READING_STATUSES}
        for record in self.user["reading"].values():
            if isinstance(record, dict) and record.get("status") in counts:
                counts[record["status"]] += 1
        return counts

    # =================================================================
    # OLAY DOSYALARI  (Event Files)
    #   Olay: {id, title, universe, publisher, year, end_year, story_order,
    #          issues, creators, description, consequences, characters[], comics[]}
    #   year        = yayın (başlangıç) yılı  -> "Yayın tarihine göre" sıralama
    #   story_order = evren içindeki hikâye sırası -> "Hikâye sırasına göre" sıralama
    # =================================================================
    def get_event(self, event_id):
        return self.events.get(event_id)

    def can_edit_event(self, event_id):
        event = self.events.get(event_id)
        return bool(event) and not event.get("builtin")

    @staticmethod
    def event_period(event):
        """'1985–1986' veya '1988' biçiminde yayın dönemi."""
        start, end = event.get("year"), event.get("end_year")
        if start and end and end != start:
            return f"{start}–{end}"
        return str(start or "?")

    def search_events(self, query="", universe=None, sort="year"):
        """sort = 'year'  : yayın yılına göre (eskiden yeniye)
           sort = 'story' : önce evren, sonra o evrenin hikâye sırasına göre"""
        q = normalize_text(query)
        results = []
        for event in self.events.values():
            if universe and event.get("universe") != universe:
                continue
            if q:
                names = " ".join(self.character_name(c) for c in event.get("characters", []))
                text = " ".join(str(event.get(k, "")) for k in
                                ("title", "issues", "creators", "description", "year")) + " " + names
                if q not in normalize_text(text):
                    continue
            results.append(event)
        if sort == "story":
            universes = list(config.UNIVERSES)
            results.sort(key=lambda e: (universes.index(e["universe"]) if e.get("universe") in universes else 99,
                                        e.get("story_order") or 9999, e.get("year") or 9999,
                                        normalize_text(e["title"])))
        else:
            results.sort(key=lambda e: (e.get("year") or 9999, e.get("story_order") or 9999,
                                        normalize_text(e["title"])))
        return results

    def events_for_character(self, char_id):
        return sorted((e for e in self.events.values() if char_id in e.get("characters", [])),
                      key=lambda e: e.get("year") or 9999)

    def events_for_comic(self, comic_id):
        return sorted((e for e in self.events.values() if comic_id in e.get("comics", [])),
                      key=lambda e: e.get("year") or 9999)

    def _clean_event_form(self, form):
        clean, errors = validate_event(form)
        if errors:
            raise ValueError("\n".join(errors))
        character_ids, unknown = self._resolve_character_names(clean.pop("character_names"))
        clean["characters"] = character_ids
        clean["comics"] = [c for c in dict.fromkeys(clean["comics"]) if c in self.comics]
        return clean, unknown

    def add_event(self, form):
        """Yeni olay ekler. Dönüş: (olay, ansiklopedide bulunamayan isimler)."""
        clean, unknown = self._clean_event_form(form)
        base = slugify(clean["title"])
        event_id, number = base, 2
        while event_id in self.events:
            event_id = f"{base}-{number}"
            number += 1
        event = dict(clean, id=event_id, builtin=False, created_at=now_iso())
        self.events[event_id] = event
        self.save_events()
        return event, unknown

    def update_event(self, event_id, form):
        if not self.can_edit_event(event_id):
            raise PermissionError("Hazır olaylar düzenlenemez. Sadece kendi eklediğiniz olayları düzenleyebilirsiniz.")
        clean, unknown = self._clean_event_form(form)
        event = self.events[event_id]
        event.update(clean, updated_at=now_iso())
        self.save_events()
        return event, unknown

    def delete_event(self, event_id):
        if not self.can_edit_event(event_id):
            raise PermissionError("Hazır olaylar silinemez. Sadece kendi eklediğiniz olayları silebilirsiniz.")
        del self.events[event_id]
        self._forget_reference("event", event_id)
        self.save_events()
        self.save_user()

    # =================================================================
    # ARAŞTIRMA DOSYALARI  (Mystery Investigation)
    #   user.json -> "investigations": [
    #     {id, title, question, subject_kind, subject_id, subject_name,
    #      status: "acik" | "tamamlandi", notes: [{id, text, created_at}],
    #      evidence: [{kind, id}], conclusion, created_at, updated_at, completed_at} ]
    # =================================================================
    def get_investigation(self, inv_id):
        for investigation in self.user["investigations"]:
            if investigation["id"] == inv_id:
                return investigation
        return None

    def list_investigations(self, status=None, query=""):
        """Dosyalar, en son güncellenen önce. Arama başlık, soru, konu ve notlarda yapılır."""
        q = normalize_text(query)
        results = []
        for investigation in self.user["investigations"]:
            if status and investigation.get("status") != status:
                continue
            if q:
                text = " ".join([investigation.get("title", ""), investigation.get("question", ""),
                                 investigation.get("subject_name", ""), investigation.get("conclusion", "")]
                                + [n.get("text", "") for n in investigation.get("notes", [])])
                if q not in normalize_text(text):
                    continue
            results.append(investigation)
        results.sort(key=lambda i: i.get("updated_at", ""), reverse=True)
        return results

    def investigation_counts(self):
        counts = {status: 0 for status in config.INVESTIGATION_STATUSES}
        for investigation in self.user["investigations"]:
            if investigation.get("status") in counts:
                counts[investigation["status"]] += 1
        return counts

    def find_open_investigation(self, kind, ref_id):
        for investigation in self.user["investigations"]:
            if (investigation.get("status") == "acik" and investigation.get("subject_kind") == kind
                    and investigation.get("subject_id") == ref_id):
                return investigation
        return None

    @staticmethod
    def _next_id(prefix, items):
        """prefix + bir sonraki numara (ör. inv-7). Silinen numaralar tekrar kullanılmaz."""
        numbers = [int(i["id"][len(prefix):]) for i in items
                   if str(i.get("id", "")).startswith(prefix) and str(i["id"][len(prefix):]).isdigit()]
        return f"{prefix}{max(numbers, default=0) + 1}"

    def _check_subject(self, clean):
        if clean["subject_kind"] and not self.ref_exists(clean["subject_kind"], clean["subject_id"]):
            raise ValueError("Seçilen konu (karakter/olay) bulunamadı.")
        return self.ref_name(clean["subject_kind"], clean["subject_id"]) if clean["subject_kind"] else ""

    def _open_investigation(self, inv_id):
        """Değiştirilecek dosyayı döndürür. Tamamlanmış (kilitli) dosyada PermissionError."""
        investigation = self.get_investigation(inv_id)
        if investigation is None:
            raise ValueError("Araştırma dosyası bulunamadı.")
        if investigation.get("status") == "tamamlandi":
            raise PermissionError("Bu dosya tamamlandığı için kilitli. Değiştirmek için önce yeniden açılmalı.")
        return investigation

    def _touch(self, investigation):
        investigation["updated_at"] = now_iso()
        self.save_user()

    def create_investigation(self, form):
        clean, errors = validate_investigation(form)
        if errors:
            raise ValueError("\n".join(errors))
        subject_name = self._check_subject(clean)
        investigation = dict(clean, id=self._next_id("inv-", self.user["investigations"]),
                             subject_name=subject_name, status="acik", notes=[], evidence=[],
                             conclusion="", created_at=now_iso(), updated_at=now_iso(), completed_at="")
        self.user["investigations"].append(investigation)
        self.save_user()
        return investigation

    def update_investigation(self, inv_id, form):
        investigation = self._open_investigation(inv_id)
        clean, errors = validate_investigation(form)
        if errors:
            raise ValueError("\n".join(errors))
        if investigation.get("goal"):
            # Vakanın konusu değiştirilemez (soru ve cevap ona göre seçildi)
            clean["subject_kind"], clean["subject_id"] = investigation["subject_kind"], investigation["subject_id"]
        clean["subject_name"] = self._check_subject(clean)
        investigation.update(clean)
        self._touch(investigation)
        return investigation

    def open_or_create_investigation(self, kind, ref_id):
        """Karakter/olay için AÇIK bir dosya varsa onu, yoksa yeni bir dosya döndürür.
        Dönüş: (dosya, yeni_oluşturuldu_mu)"""
        existing = self.find_open_investigation(kind, ref_id)
        if existing:
            return existing, False
        name = self.ref_name(kind, ref_id)
        title = f"{name[:70]} Dosyası"
        return self.create_investigation({"title": title, "subject_kind": kind, "subject_id": ref_id}), True

    def delete_investigation(self, inv_id):
        investigation = self.get_investigation(inv_id)
        if investigation is None:
            raise ValueError("Araştırma dosyası bulunamadı.")
        self.user["investigations"].remove(investigation)
        self._remove_from_history(inv_id)
        self.save_user()

    def add_note(self, inv_id, text):
        investigation = self._open_investigation(inv_id)
        text, error = validate_text(text, "Not", limit=1000)
        if error:
            raise ValueError(error)
        note = {"id": self._next_id("n", investigation["notes"]), "text": text, "created_at": now_iso()}
        investigation["notes"].append(note)
        self._touch(investigation)
        return note

    def delete_note(self, inv_id, note_id):
        investigation = self._open_investigation(inv_id)
        investigation["notes"] = [n for n in investigation["notes"] if n.get("id") != note_id]
        self._touch(investigation)

    def set_conclusion(self, inv_id, text):
        investigation = self._open_investigation(inv_id)
        text, error = validate_text(text, "Sonuç", limit=3000, required=False)
        if error:
            raise ValueError(error)
        investigation["conclusion"] = text
        self._touch(investigation)

    def is_evidence(self, investigation, kind, ref_id):
        return any(e.get("kind") == kind and e.get("id") == ref_id for e in investigation.get("evidence", []))

    def toggle_evidence(self, inv_id, kind, ref_id):
        """Kanıt panosuna ekler / panodan kaldırır. Dönüş: eklendiyse True."""
        investigation = self._open_investigation(inv_id)
        if self.is_evidence(investigation, kind, ref_id):
            if self._locked_answer(investigation, kind, ref_id):
                raise ValueError("Bu kayıt vakanın parçası; panodan kaldırılamaz.")
            investigation["evidence"] = [e for e in investigation["evidence"]
                                         if not (e.get("kind") == kind and e.get("id") == ref_id)]
            added = False
        else:
            if not self.ref_exists(kind, ref_id):
                raise ValueError("Kanıt olarak eklenecek kayıt bulunamadı.")
            if len(investigation["evidence"]) >= 40:
                raise ValueError("Bir dosyada en fazla 40 kanıt olabilir.")
            investigation["evidence"].append({"kind": kind, "id": ref_id})
            self._judge_pin(investigation, kind, ref_id)     # Vakada cevap tahmini mi? (yanlışsa ceza)
            added = True
        self._sync_goal(investigation)
        self._touch(investigation)
        return added

    def investigation_context(self, investigation):
        """Dosyanın konusuna göre İPUÇLARI: ilgili karakterler (Graph komşuları),
        çizgi romanlar ve olaylar."""
        kind, ref_id = investigation.get("subject_kind"), investigation.get("subject_id")
        context = {"characters": [], "comics": [], "events": []}
        if not self.ref_exists(kind, ref_id):
            return context
        if kind == "character":
            context["characters"] = self.relations_of(ref_id)          # [VERİ YAPISI: GRAPH] komşular
            context["comics"] = self.comics_for_character(ref_id)
            context["events"] = self.events_for_character(ref_id)
        elif kind == "event":
            event = self.events[ref_id]
            context["characters"] = [{"id": c, "name": self.character_name(c), "label": "Olayda yer alıyor",
                                      "type": ""} for c in event["characters"]]
            context["comics"] = [self.comics[c] for c in event["comics"] if c in self.comics]
            shared = set(event["characters"])                         # Aynı karakterlerin geçtiği diğer olaylar
            context["events"] = [e for e in self.search_events(sort="year")
                                 if e["id"] != ref_id and shared & set(e.get("characters", []))]
        return context

    def evidence_items(self, investigation):
        """Kanıt panosunda gösterilecek bilgiler. Konu bir karakterse, kanıt olarak
        eklenen her karakter için konuya olan EN KISA bağlantı yolu BFS ile bulunur."""
        items = []
        subject_is_character = (investigation.get("subject_kind") == "character"
                                and investigation.get("subject_id") in self.characters)
        goal = investigation.get("goal") or {}
        # Vaka çözülmeden hedefin BFS yolu gösterilmez (cevabı ele verirdi)
        hidden = goal.get("target") if goal and not goal.get("solved_at") else None
        status = self.goal_status(investigation) if goal else None
        wrong = set(goal.get("wrong_keys", []))
        answers = status["answer_keys"] if status and not status["broken"] and status["type"] != "zincir" else set()
        for evidence in investigation.get("evidence", []):
            kind, ref_id = evidence.get("kind"), evidence.get("id")
            if not self.ref_exists(kind, ref_id):
                continue
            key = self.case_key(kind, ref_id)
            item = {"kind": kind, "id": ref_id, "name": self.ref_name(kind, ref_id), "path": None,
                    "target": bool(goal) and kind == "character" and ref_id == goal.get("target")
                              and (self.case_type(goal) != "supheli" or bool(goal.get("solved_at"))),
                    # Vakada cevap tahmini: "dogru" / "yanlis" / None
                    "verdict": "dogru" if key in answers else "yanlis" if key in wrong else None}
            if (kind == "character" and subject_is_character and ref_id != investigation["subject_id"]
                    and ref_id != hidden):
                path = self.find_connection(investigation["subject_id"], ref_id)   # [VERİ YAPISI: GRAPH] BFS
                item["path"] = [self.character_name(p) for p in path] if path else []
            items.append(item)
        return items

    # ---- Dedektif yardımcıları (ilerleme, toplu iğneleme, analiz, rapor) ------
    def investigation_progress(self, investigation):
        """Dosyanın adım adım ilerlemesi. Dönüş: {"steps": [{key, label, done}], "done", "total", "next"}.
        "next" henüz yapılmamış İLK adımdır (hepsi bittiyse None)."""
        goal = investigation.get("goal")
        evidence_step = ({"key": "evidence", "label": "Vakayı çöz", "done": bool(goal.get("solved_at"))}
                         if goal else
                         {"key": "evidence", "label": "Kanıt iğnele", "done": bool(investigation.get("evidence"))})
        steps = [
            {"key": "question", "label": "Soruyu yaz", "done": bool(investigation.get("question", "").strip())},
            evidence_step,
            {"key": "notes", "label": "Not al", "done": bool(investigation.get("notes"))},
            {"key": "conclusion", "label": "Sonucu yaz", "done": bool(investigation.get("conclusion", "").strip())},
            {"key": "complete", "label": "Dosyayı kapat", "done": investigation.get("status") == "tamamlandi"},
        ]
        done = sum(step["done"] for step in steps)
        upcoming = next((step for step in steps if not step["done"]), None)
        return {"steps": steps, "done": done, "total": len(steps), "next": upcoming}

    def pin_evidence(self, inv_id, refs):
        """Birden çok kaydı panoya iğneler (zaten panodakiler atlanır). refs: [(kind, id), ...].
        Dönüş: eklenen kanıt sayısı. Bir dosyada en fazla 40 kanıt olabilir."""
        investigation = self._open_investigation(inv_id)
        added = 0
        for kind, ref_id in refs:
            if self.is_evidence(investigation, kind, ref_id) or not self.ref_exists(kind, ref_id):
                continue
            if len(investigation["evidence"]) >= 40:
                if not added:
                    raise ValueError("Bir dosyada en fazla 40 kanıt olabilir.")
                break
            investigation["evidence"].append({"kind": kind, "id": ref_id})
            if self._judge_pin(investigation, kind, ref_id) == "dogru":
                self._sync_goal(investigation)       # Çözüldü: aynı toplu iğnelemedeki diğerleri ceza almaz
            added += 1
        if added:
            self._sync_goal(investigation)
            self._touch(investigation)
        return added

    def update_note(self, inv_id, note_id, text):
        """Bir notun metnini değiştirir (tarih korunur)."""
        investigation = self._open_investigation(inv_id)
        text, error = validate_text(text, "Not", limit=1000)
        if error:
            raise ValueError(error)
        for note in investigation["notes"]:
            if note.get("id") == note_id:
                note["text"] = text
                self._touch(investigation)
                return note
        raise ValueError("Not bulunamadı.")

    def _board_characters(self, investigation):
        """Panodaki karakterler (konu bir karakterse o da dahil), sırası korunarak."""
        ids = []
        if investigation.get("subject_kind") == "character" and investigation.get("subject_id") in self.characters:
            ids.append(investigation["subject_id"])
        for evidence in investigation.get("evidence", []):
            if evidence.get("kind") == "character" and evidence.get("id") in self.characters \
                    and evidence["id"] not in ids:
                ids.append(evidence["id"])
        return ids

    def investigation_insights(self, investigation, limit=6):
        """DEDEKTİF ANALİZİ — ilişki ağından (Graph) çıkarımlar:
          roles      : konunun bağlantılarının ilişki türüne göre sayısı (ör. 7 düşman, 3 dost)
          leads      : panoda OLMAYAN ama panodaki EN AZ İKİ karakterle bağlantılı karakterler
                       (ortak komşular). Birden çok kanıtı birbirine bağlayan kişi yeni bir ipucudur.
          unconnected: konuya ilişki ağında hiç bağlanamayan karakter kanıtları (BFS yol bulamadı)
          board_count: panodaki karakter sayısı"""
        board = self._board_characters(investigation)
        on_board = set(board)
        links = {}                                     # aday id -> [panodaki bağlı karakter id'leri]
        for char_id in board:
            for other_id, _edge in self.graph.neighbors(char_id):          # [VERİ YAPISI: GRAPH] komşular
                if other_id not in on_board and other_id in self.characters:
                    links.setdefault(other_id, []).append(char_id)
        leads = [{"id": other_id, "name": self.character_name(other_id),
                  "links": [self.character_name(c) for c in linked]}
                 for other_id, linked in links.items() if len(linked) >= 2]
        leads.sort(key=lambda lead: (-len(lead["links"]), lead["name"]))
        goal = investigation.get("goal")
        hidden = bool(goal) and not goal.get("solved_at")
        if hidden:
            leads = []           # Vaka çözülmeden ortak komşular gösterilmez (cevabı ele verirdi)

        roles = {}
        if investigation.get("subject_kind") == "character" and investigation.get("subject_id") in self.characters:
            for relation in self.relations_of(investigation["subject_id"]):
                roles[relation["type"]] = roles.get(relation["type"], 0) + 1
        unconnected = [item["name"] for item in self.evidence_items(investigation)
                       if item["kind"] == "character" and item["path"] == []]
        return {"roles": roles, "leads": leads[:limit], "unconnected": unconnected, "board_count": len(board),
                "hidden": hidden}

    def investigation_report(self, investigation):
        """Dosyanın okunabilir raporu (Markdown metni). Arayüz bunu kullanıcının seçtiği dosyaya yazar."""
        status = config.INVESTIGATION_STATUSES.get(investigation.get("status"), "")
        lines = [f"# {investigation.get('title', '')}", "",
                 f"* **Dosya:** {case_number(investigation)} ({status})"]
        if investigation.get("subject_kind"):
            lines.append(f"* **Konu:** {config.SUBJECT_KINDS.get(investigation['subject_kind'], '')}: "
                         f"{investigation.get('subject_name', '')}")
        lines.append(f"* **Açıldı:** {investigation.get('created_at', '')}")
        if investigation.get("completed_at"):
            lines.append(f"* **Tamamlandı:** {investigation['completed_at']}")
        lines += ["", "## Araştırma sorusu", "", investigation.get("question", "").strip() or "—", ""]
        status = self.goal_status(investigation)
        if status and not status["broken"]:
            kind = status["type"]
            lines += ["## Vaka hedefi", "", f"* **Oyun:** {status['type_label']} ({status['level_label']})"]
            if kind == "zincir":
                lines.append(f"* **Hedef:** {status['start_name']} → {status['target_name']} "
                             f"(en kısa yol {status['optimal']} adım)")
            elif kind in ("olay", "ortak"):
                lines.append(f"* **Kişiler:** {status['start_name']} & {status['target_name']}")
            else:
                lines += ["* **İpuçları:**"] + [f"    {n}. {clue}" for n, clue in enumerate(status["clues"], 1)]
            lines.append(f"* **Kullanılan ipucu:** {status['hints']} · **Yanlış tahmin:** {status['wrong']}")
            if status["solved"]:
                lines.append(f"* **Durum:** Çözüldü — {'★' * status['stars']}{'☆' * (3 - status['stars'])}"
                             + (f" · süre {format_duration(status['seconds'])}" if status["seconds"] else ""))
                if kind == "zincir":
                    lines.append(f"* **Zincir ({len(status['chain']) - 1} adım):** " + " › ".join(status["chain"]))
                elif status["found"]:
                    lines.append(f"* **Cevap:** {status['found'] if kind != 'supheli' else status['target_name']}")
            else:
                lines.append("* **Durum:** Çözülmedi")
            lines.append("")
        lines += ["## Kanıtlar", ""]
        items = self.evidence_items(investigation)
        for item in items:
            kind_label = {"character": "Karakter", "comic": "Çizgi roman", "event": "Olay"}[item["kind"]]
            text = f"* **{item['name']}** ({kind_label})"
            if item["path"]:
                text += f" — BFS, {len(item['path']) - 1} adım: " + " › ".join(item["path"])
            elif item["path"] == []:
                text += " — konuyla ilişki ağında bağlantısı yok"
            lines.append(text)
        if not items:
            lines.append("—")
        leads = self.investigation_insights(investigation)["leads"]
        if leads:
            lines += ["", "## Dedektif analizi: olası bağlantılar", ""]
            lines += [f"* **{lead['name']}**, panodaki {len(lead['links'])} kişiyle bağlantılı: "
                      f"{', '.join(lead['links'])}" for lead in leads]
        lines += ["", "## Notlar", ""]
        notes = investigation.get("notes", [])
        lines += [f"* _{note.get('created_at', '')}_ — {note.get('text', '')}" for note in notes] or ["—"]
        lines += ["", "## Sonuç", "", investigation.get("conclusion", "").strip() or "—", "",
                  "---", f"_ComicDetective ile oluşturuldu · {now_iso()}_", ""]
        return "\n".join(lines)

    # =================================================================
    # DEDEKTİF OYUNU — vakalar (dosyaya bir AMAÇ verir)
    #   Vaka, araştırma dosyasının "goal" alanıdır. Dört tür vardır (CASE_TYPES):
    #     zincir : konu (A) ile goal["target"] (B) arasına bir BAĞLANTI ZİNCİRİ iğnele.
    #              Halkalar karakter, olay ya da çizgi roman olabilir (karma graf).
    #     olay   : A ile B'nin BİRLİKTE yer aldığı olayı / çizgi romanı iğnele.
    #     ortak  : A ile B'nin İKİSİYLE de bağlantılı karakteri iğnele (ortak komşu).
    #     supheli: konu yoktur; ipuçları bir KUYRUKTAN sırayla açılır, gizli karakteri
    #              (goal["target"]) panoya iğneleyerek suçla.
    #   goal = {type, target, level, hints, wrong, wrong_keys, last_hint, hint_log,
    #           solved_at, stars, started, seconds,  + türe özel alanlar}
    #   Panodaki her kayıt "tür:id" ANAHTARIYLA gösterilir (ör. "event:civil-war").
    # =================================================================
    @staticmethod
    def case_key(kind, ref_id):
        return f"{kind}:{ref_id}"

    @staticmethod
    def split_key(key):
        kind, _sep, ref_id = str(key).partition(":")
        return (kind, ref_id) if ref_id else ("character", kind)    # Eski kayıtlarda yalnızca karakter id'si vardı

    def key_name(self, key):
        return self.ref_name(*self.split_key(key))

    def case_graph(self):
        """[VERİ YAPISI: GRAPH] Vakalar için KARMA graf.
        Düğümler: "character:<id>", "event:<id>", "comic:<id>"
        Kenarlar: karakter–karakter (ilişki türü), karakter–olay ("olay"), karakter–çizgi roman ("cizgi_roman").
        Böylece BFS, iki karakteri bir olay ya da çizgi roman üzerinden de bağlayabilir.
        İlişki ağı (self.graph) ayrı kalır; bu graf ondan TÜRETİLİR ve önbellekte tutulur."""
        if self._case_graph is None:
            graph = RelationshipGraph()
            for character in self.characters.all():
                graph.add_node(self.case_key("character", character["id"]))
            for edge in self.graph.edges():
                graph.add_edge(self.case_key("character", edge["source"]), self.case_key("character", edge["target"]),
                               edge["type"], edge.get("note", ""))
            for kind, records, rel in (("event", self.events, "olay"), ("comic", self.comics, "cizgi_roman")):
                for record in records.values():
                    for char_id in record.get("characters", []):
                        if char_id in self.characters:
                            graph.add_edge(self.case_key("character", char_id), self.case_key(kind, record["id"]), rel)
            self._case_graph = graph
        return self._case_graph

    @staticmethod
    def case_type(goal):
        """Vakanın türü (eski 'baglanti' vakaları 'zincir' sayılır)."""
        kind = CASE_TYPE_ALIASES.get(goal.get("type"), goal.get("type"))
        return kind if kind in CASE_TYPES else "zincir"

    def _board_keys(self, investigation):
        """Panodaki kayıtların anahtarları (konu dahil), sırası korunarak."""
        keys = []
        if investigation.get("subject_kind") and self.ref_exists(investigation["subject_kind"],
                                                                  investigation.get("subject_id")):
            keys.append(self.case_key(investigation["subject_kind"], investigation["subject_id"]))
        for evidence in investigation.get("evidence", []):
            if self.ref_exists(evidence.get("kind"), evidence.get("id")):
                key = self.case_key(evidence["kind"], evidence["id"])
                if key not in keys:
                    keys.append(key)
        return keys

    # ---- Vaka seçimi (her tür için hedef / soru üretimi) ---------------------
    def _shared_records(self):
        """Birlikte yer alınan olay ve çizgi romanlar: (a, b) karakter çifti -> [kayıt anahtarları]."""
        pairs = {}
        for kind, records in (("event", self.events), ("comic", self.comics)):
            for record in records.values():
                members = sorted(set(c for c in record.get("characters", []) if c in self.characters))
                for i, a in enumerate(members):
                    for b in members[i + 1:]:
                        pairs.setdefault((a, b), []).append(self.case_key(kind, record["id"]))
        return pairs

    def _common_neighbors(self, a, b, rel=""):
        """[GRAPH] A ve B'nin ikisine de bağlı karakterler. rel verilirse iki kenar da o türden olmalı."""
        result = set()
        for other, edge in self.graph.neighbors(a):
            if other == b or other not in self.characters:
                continue
            second = self.graph.get_edge(b, other)
            if second and (not rel or (edge["type"] == rel and second["type"] == rel)):
                result.add(other)
        return result

    def _pick_zincir(self, level, rng, start, taken):
        _label, low, high = CASE_LEVELS[level]
        graph = self.case_graph()
        starts = [start] if start else sorted(c["id"] for c in self.characters.all() if self.graph.degree(c["id"]))
        rng.shuffle(starts)
        for start_id in starts:
            levels = dict(graph.bfs_order(self.case_key("character", start_id)))   # [GRAPH] BFS: düğüm -> uzaklık
            candidates = sorted(node for node, steps in levels.items() if low <= steps <= high
                                and node.startswith("character:") and (start_id, node[10:]) not in taken)
            if candidates:
                target_key = rng.choice(candidates)
                return start_id, target_key[10:], {"optimal": levels[target_key]}
        return None

    def _pick_olay(self, level, rng, start, taken):
        pairs = self._shared_records()

        def fits(pair, records):
            if start and start not in pair or pair in taken or (pair[1], pair[0]) in taken:
                return False
            if level == "kolay":
                return len(records) >= 2
            related = self.graph.has_edge(*pair)
            return len(records) == 1 and (related if level == "orta" else not related)

        candidates = sorted(pair for pair, records in pairs.items() if fits(pair, records))
        if not candidates:          # Yedek: en az bir ortak kaydı olan herhangi bir çift
            candidates = sorted(pair for pair in pairs if (not start or start in pair) and pair not in taken)
        if not candidates:
            return None
        a, b = rng.choice(candidates)
        if start == b or (not start and rng.random() < 0.5):
            a, b = b, a
        return a, b, {}

    def _pick_ortak(self, level, rng, start, taken):
        ids = sorted(c["id"] for c in self.characters.all() if self.graph.degree(c["id"]) >= 2)
        wanted = {"kolay": lambda n: n >= 3, "orta": lambda n: n == 2, "zor": lambda n: n == 1}[level]
        # [GRAPH] komşular, ilişki türüne göre: ~11 bin çiftin ortak komşusu, iki kümenin kesişimidir (bkz. _common_neighbors)
        near = {(rel, a): {other for other, edge in self.graph.neighbors(a) if other in self.characters and rel in ("", edge["type"])}
                for a in ids for rel in ("dusman", "dost", "ortak", "")}
        candidates = []
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if start and start not in (a, b) or (a, b) in taken or (b, a) in taken:
                    continue
                for rel in ("dusman", "dost", "ortak", ""):
                    if wanted(len(near[rel, a] & near[rel, b])):
                        candidates.append((a, b, rel))
                        break               # Çift başına bir soru (önce türlü sorular denenir)
        if not candidates:
            return None
        a, b, rel = rng.choice(candidates)
        if start == b or (not start and rng.random() < 0.5):
            a, b = b, a
        return a, b, {"rel": rel}

    def _pick_supheli(self, level, rng, start, taken):
        ranked = [c for c in config.CHARACTER_POPULARITY if c in self.characters]
        ranked += sorted(c["id"] for c in self.characters.all() if c["id"] not in ranked)
        # Kolay: en tanınmış 30 karakter, orta: ilk 60, zor: hepsi
        pool = {"kolay": ranked[:30], "orta": ranked[:60], "zor": ranked}[level]
        pool = [c for c in pool if ("", c) not in taken] or ranked
        target = start or rng.choice(pool)
        clues = self._suspect_clues(target, rng)
        shown = {"kolay": 3, "orta": 2, "zor": 1}[level]
        return "", target, {"clues_shown": clues[:shown], "clue_queue": clues[shown:]}

    def _suspect_clues(self, char_id, rng):
        """Gizli Şüpheli için ipuçları, BELİRSİZDEN BELİRGİNE doğru sıralı. Hepsi kanon veriden
        (karakter kaydı, ilişki ağı, olay dosyaları) üretilir; karakterin adı hiçbir ipucunda geçmez."""
        character = self.characters.get(char_id)
        name_words = [w for w in normalize_text(character["name"]).split() if len(w) > 2]

        def safe(text):                       # Adı ele veren ipucunu atla
            low = normalize_text(text)
            return not any(word in low for word in name_words)

        clues = [f"{character.get('universe', 'Diğer')} evreninden bir karakter."]
        year = re.search(r"(19|20)\d\d", character.get("first_appearance", ""))
        if year:
            clues.append(f"İlk kez {year.group(0)} yılında çizgi romanlarda göründü.")
        place = world_map.get_place(character.get("home"))
        if place:
            clues.append(f"Memleketi / üssü: {place['name']}.")
        events = [e for e in self.events_for_character(char_id) if safe(e["title"])]
        if events:
            event = rng.choice(events)
            clues.append(f"{event['title']} olayında yer aldı ({event.get('year', '?')}).")
        if character.get("team") and safe(character["team"]):
            clues.append(f"Takımı / bağlı olduğu grup: {character['team']}.")
        # İlişki ağından (Graph komşuları) en çok 3 ipucu: her ilişki türünden bir tane
        relations = sorted(self.graph.neighbors(char_id), key=lambda pair: pair[0])
        relation_clues = []
        for rel in ("dost", "ortak", "aile", "akil_hocasi", "dusman"):
            options = [(other, edge) for other, edge in relations if edge["type"] == rel and other in self.characters]
            if not options:
                continue
            other, edge = rng.choice(options)
            other_name = self.character_name(other)
            if rel == "akil_hocasi":
                text = (f"Akıl hocası: {other_name}." if edge["target"] == char_id
                        else f"{other_name} adlı karakterin akıl hocası.")
            else:
                text = {"dusman": "Düşmanlarından biri", "dost": "Dostlarından biri",
                        "ortak": "Birlikte çalıştığı biri", "aile": "Ailesinden biri"}[rel] + f": {other_name}."
            relation_clues.append(text)
        clues += relation_clues[:3]
        powers = [p for p in character.get("powers", []) if safe(p)]
        if powers:
            clues.append(f"Yeteneklerinden biri: {rng.choice(powers)}.")
        real = character.get("real_name", "")
        initials = ". ".join(w[0].upper() for w in real.split() if w[:1].isalpha())
        if initials and normalize_text(real) != normalize_text(character["name"]):
            clues.append(f"Gerçek adının baş harfleri: {initials}.")
        return clues

    def create_case(self, case_type="zincir", level="orta", start=None, rng=None):
        """DEDEKTİF OYUNU: yeni bir vaka açar ve dosyasını döndürür.
        case_type: CASE_TYPES anahtarı, level: CASE_LEVELS anahtarı,
        start: soruda geçecek karakter (None: rastgele), rng: testler için random.Random."""
        case_type = CASE_TYPE_ALIASES.get(case_type, case_type)
        if case_type not in CASE_TYPES:
            raise ValueError("Geçersiz vaka türü.")
        if level not in CASE_LEVELS:
            raise ValueError("Geçersiz zorluk seviyesi.")
        if start is not None and start not in self.characters:
            raise ValueError("Başlangıç karakteri bulunamadı.")
        rng = rng or random.Random()
        taken = {(i.get("subject_id", ""), i["goal"]["target"]) for i in self.user["investigations"]
                 if i.get("goal") and i.get("status") == "acik" and self.case_type(i["goal"]) == case_type}
        picker = {"zincir": self._pick_zincir, "olay": self._pick_olay,
                  "ortak": self._pick_ortak, "supheli": self._pick_supheli}[case_type]
        picked = picker(level, rng, start, taken)
        if not picked:
            raise ValueError("Bu zorlukta uygun bir vaka bulunamadı. Başka bir zorluk deneyin.")
        subject, target, extra = picked
        a, b = self.character_name(subject) if subject else "", self.character_name(target)
        level_label = CASE_LEVELS[level][0]
        if case_type == "zincir":
            title = f"Vaka: {a} → {b}"
            question = (f"{a} ile {b} arasındaki bağlantıyı kanıtla. Aradaki karakterleri, olayları ya da çizgi "
                        "romanları panoya iğnele; zincirdeki her halka bir öncekine doğrudan bağlı olmalı "
                        "(ilişki ağında bağlantı ya da aynı olayda / çizgi romanda yer alma).")
        elif case_type == "olay":
            title = f"Olay Köprüsü: {a} & {b}"
            question = (f"{a} ile {b} hangi olayda ya da çizgi romanda BİRLİKTE yer aldı? Doğru olayı / çizgi "
                        "romanı panoya iğnele. Yanlış tahminler puanı düşürür.")
        elif case_type == "ortak":
            title = f"Ortak Bağlantı: {a} & {b}"
            what = REL_POSSESSIVE.get(extra["rel"])
            question = (f"{a} ve {b}: ikisinin de {what} olan karakter kim?" if what else
                        f"{a} ve {b}: ikisiyle de ilişki ağında doğrudan bağlantılı olan karakter kim?")
            question += " Cevabı panoya iğnele. Yanlış tahminler puanı düşürür."
        else:
            title = f"Gizli Şüpheli ({level_label})"
            question = ("İpuçlarını takip et ve gizli karakteri bul. Bulduğunu düşündüğün karakteri panoya "
                        "iğneleyerek suçla. Her yeni ipucu ve yanlış suçlama puanı düşürür.")
        investigation = self.create_investigation({
            "title": title[:80], "question": question,
            "subject_kind": "character" if subject else "", "subject_id": subject})
        investigation["goal"] = dict({"type": case_type, "target": target, "level": level, "hints": 0, "wrong": 0,
                                      "wrong_keys": [], "last_hint": "", "hint_log": [], "solved_at": "",
                                      "stars": 0, "started": time.time(), "seconds": 0}, **extra)
        if case_type != "supheli":
            investigation["evidence"].append({"kind": "character", "id": target})   # İkinci kişi baştan panoda
        self.save_user()
        return investigation

    def create_connection_case(self, level="orta", start=None, rng=None):
        """Bağlantı Zinciri vakası (create_case kısayolu)."""
        return self.create_case("zincir", level, start, rng)

    # ---- Vakanın durumu -------------------------------------------------------
    def _case_answers(self, investigation, goal, kind):
        """Olay / Ortak vakalarında doğru cevapların anahtarları."""
        a, b = investigation.get("subject_id"), goal["target"]
        if kind == "olay":
            return set(self._shared_records().get(tuple(sorted((a, b))), []))
        if kind == "ortak":
            return {self.case_key("character", c) for c in self._common_neighbors(a, b, goal.get("rel", ""))}
        return {self.case_key("character", goal["target"])}

    def goal_status(self, investigation):
        """Vakanın anlık durumu (vaka değilse None). Ortak alanlar:
          type, type_label, level_label, solved, stars, hints, wrong, penalty, seconds,
          start / start_name (konu), target / target_name (gizli şüpheli çözülmeden '???'),
          hint (iğnelenebilecek öneri {key, kind, id, name} | None), hint_log, wrong_keys,
          answer_keys (çözüldüyse panodaki doğru cevap(lar)), found (bulunan cevap adı)
        Zincir: optimal, chain, chain_keys, start_side, target_side, pins, extra
        Olay / Ortak: answer_count, rel_label · Şüpheli: clues, clues_left"""
        goal = investigation.get("goal")
        if not goal:
            return None
        kind = self.case_type(goal)
        level = CASE_LEVELS.get(goal.get("level"), ("", 0, 0))[0]
        start, target = investigation.get("subject_id", ""), goal.get("target")
        if target not in self.characters or (kind != "supheli" and start not in self.characters):
            return {"broken": True, "type": kind, "type_label": CASE_TYPES[kind][0], "level_label": level}
        board = self._board_keys(investigation)
        on_board = set(board)
        solved_at = goal.get("solved_at")
        hint_key = goal.get("last_hint") or ""
        if hint_key and ":" not in hint_key:
            hint_key = self.case_key("character", hint_key)
        status = {
            "broken": False, "type": kind, "type_label": CASE_TYPES[kind][0], "level_label": level,
            "start": start, "start_name": self.character_name(start) if start else "",
            "target": target, "target_key": self.case_key("character", target),
            "target_name": self.character_name(target) if (kind != "supheli" or solved_at) else "???",
            "hints": goal.get("hints", 0), "wrong": goal.get("wrong", 0),
            "penalty": goal.get("hints", 0) + goal.get("wrong", 0),
            "hint_log": list(goal.get("hint_log", [])), "wrong_keys": set(goal.get("wrong_keys", [])),
            "seconds": goal.get("seconds", 0), "started": goal.get("started", 0),
            "hint": None, "answer_keys": set(), "found": "",
        }
        if hint_key and hint_key not in on_board and self.ref_exists(*self.split_key(hint_key)):
            kind_of, ref_id = self.split_key(hint_key)
            status["hint"] = {"key": hint_key, "kind": kind_of, "id": ref_id, "name": self.key_name(hint_key)}
        if kind == "zincir":
            graph = self.case_graph()
            s_key, t_key = self.case_key("character", start), status["target_key"]
            path = graph.find_path(s_key, t_key, allowed_nodes=on_board)          # [GRAPH] BFS, yalnızca panodakiler
            start_side = graph.reachable(s_key, on_board) - {s_key, t_key}         # [GRAPH] BFS
            target_side = graph.reachable(t_key, on_board) - {s_key, t_key}
            pins = len([k for k in board if k not in (s_key, t_key)])
            optimal = goal.get("optimal", 0)
            extra = pins - max(0, optimal - 1)
            status.update(optimal=optimal, chain=[self.key_name(k) for k in path] if path else None,
                          chain_keys=path or [], start_side=len(start_side), target_side=len(target_side),
                          pins=pins, extra=extra, solved=path is not None)
            live_stars = case_stars(optimal, extra, status["hints"]) if path else 0
            if path:
                status["answer_keys"] = set(path[1:-1])
        else:
            answers = self._case_answers(investigation, goal, kind)
            hits = [k for k in board if k in answers]
            status["solved"] = bool(hits)
            status["answer_count"] = len(answers)
            status["answer_keys"] = set(hits)
            status["found"] = self.key_name(hits[0]) if hits else ""
            status["rel_label"] = REL_POSSESSIVE.get(goal.get("rel", ""), "")
            if kind == "supheli":
                status["clues"] = list(goal.get("clues_shown", []))
                status["clues_left"] = len(goal.get("clue_queue", []))
            live_stars = penalty_stars(status["penalty"], 1 if kind == "supheli" else 0) if hits else 0
        status["stars"] = goal.get("stars", 0) if solved_at else live_stars
        status["solved"] = status["solved"] or bool(solved_at and kind != "zincir")
        return status

    def _judge_pin(self, investigation, kind, ref_id):
        """Olay / Ortak / Şüpheli vakalarında iğnelenen kayıt bir CEVAP TAHMİNİDİR.
        Yanlışsa ceza sayacı artar (aynı yanlış iki kez sayılmaz). Dönüş: "dogru" | "yanlis" | None."""
        goal = investigation.get("goal")
        if not goal or goal.get("solved_at"):
            return None
        case = self.case_type(goal)
        guess_kinds = {"olay": ("event", "comic"), "ortak": ("character",), "supheli": ("character",)}.get(case)
        if not guess_kinds or kind not in guess_kinds:
            return None
        key = self.case_key(kind, ref_id)
        if case == "ortak" and ref_id in (goal["target"], investigation.get("subject_id")):
            return None                     # Sorudaki iki kişi tahmin sayılmaz
        if key in self._case_answers(investigation, goal, case):
            return "dogru"
        if key not in goal.setdefault("wrong_keys", []):
            goal["wrong_keys"].append(key)
            goal["wrong"] = goal.get("wrong", 0) + 1
        return "yanlis"

    def _locked_answer(self, investigation, kind, ref_id):
        """Panodan kaldırılamayan kayıt mı? (ikinci kişi ve çözülmüş vakanın cevabı)"""
        goal = investigation.get("goal")
        if not goal or kind != "character" and not goal.get("solved_at"):
            return False
        case = self.case_type(goal)
        if kind == "character" and ref_id == goal["target"] and (case != "supheli" or goal.get("solved_at")):
            return True
        if goal.get("solved_at") and case != "zincir":
            status = self.goal_status(investigation)
            return bool(status) and self.case_key(kind, ref_id) in status.get("answer_keys", set())
        return False

    def _sync_goal(self, investigation):
        """Pano değişince vakanın çözülüp çözülmediğini günceller. İlk çözüldüğü anda puan ve süre
        sabitlenir; sonuç boşsa otomatik sonuç taslağı yazılır."""
        status = self.goal_status(investigation)
        if not status or status["broken"]:
            return
        goal = investigation["goal"]
        if status["solved"] and not goal["solved_at"]:
            goal["solved_at"] = now_iso()
            goal["stars"] = status["stars"]
            goal["last_hint"] = ""
            started = goal.get("started")
            goal["seconds"] = max(0, int(time.time() - started)) if isinstance(started, (int, float)) and started else 0
            if status["type"] == "supheli":
                investigation["title"] = f"Gizli Şüpheli: {self.character_name(goal['target'])}"[:80]
            if not investigation.get("conclusion", "").strip():
                investigation["conclusion"] = self._case_conclusion(investigation, status)
        elif not status["solved"] and status["type"] == "zincir":
            goal["solved_at"], goal["stars"] = "", 0

    def _case_conclusion(self, investigation, status):
        """Çözülen vakanın otomatik sonuç taslağı."""
        kind, a, b = status["type"], status["start_name"], self.character_name(status["target"])
        if kind == "zincir":
            return f"Bağlantı kanıtlandı ({len(status['chain']) - 1} adım): " + " › ".join(status["chain"]) + "."
        if kind == "olay":
            return f"Olay köprüsü bulundu: {a} ile {b}, {status['found']} içinde birlikte yer aldı."
        if kind == "ortak":
            if status["rel_label"]:
                return f"Ortak bağlantı bulundu: {status['found']}, hem {a} hem {b} için {status['rel_label']}."
            return f"Ortak bağlantı bulundu: {status['found']}, hem {a} hem {b} ile doğrudan bağlantılı."
        return (f"Gizli şüpheli bulundu: {b}. {len(status.get('clues', []))} ipucu açıldı, "
                f"{status['wrong']} yanlış suçlama yapıldı.")

    # ---- İpucu -----------------------------------------------------------------
    @staticmethod
    def _decade(year):
        """1984 -> "1980'li yıllar" (Türkçe ek uyumu ile)."""
        try:
            decade = int(year) // 10 * 10
        except (TypeError, ValueError):
            return "bilinmeyen bir dönem"
        suffix = {0: "'lü" if decade % 100 == 0 and decade % 1000 else "'li", 1: "'lu", 2: "'li", 3: "'lu",
                  4: "'lı", 5: "'li", 6: "'lı", 7: "'li", 8: "'li", 9: "'lı"}[decade // 10 % 10]
        return f"{decade}{suffix} yıllar"

    def case_hint(self, inv_id):
        """Vaka türüne göre bir İPUCU verir; her ipucu puanı düşürür.
        Dönüş: {"text", "key" (iğnelenebilecek öneri ya da None), "name"}."""
        investigation = self._open_investigation(inv_id)
        status = self.goal_status(investigation)
        if not status or status["broken"]:
            raise ValueError("Bu dosya bir vaka değil.")
        if investigation["goal"].get("solved_at") or status["solved"]:
            raise ValueError("Vaka zaten çözüldü.")
        goal = investigation["goal"]
        kind = status["type"]
        key = None
        if kind == "zincir":
            hint = self._chain_hint(investigation, status)
            key, text = hint["key"], (f"{hint['via']} ile {hint['name']} arasında bağlantı var "
                                      f"(zincirde {hint['remaining']} halka eksik).")
        elif kind == "supheli":
            clues = Queue()                                          # [VERİ YAPISI: QUEUE] ipucu kuyruğu
            for clue in goal.get("clue_queue", []):
                clues.enqueue(clue)
            if clues.is_empty():
                raise ValueError("Başka ipucu kalmadı. Elindeki ipuçlarıyla şüpheliyi bul.")
            text = clues.dequeue()                                   # DEQUEUE: sıradaki (daha belirgin) ipucu
            goal["clue_queue"] = clues.to_list()
            goal.setdefault("clues_shown", []).append(text)
        else:
            answers = sorted(self._case_answers(investigation, goal, kind), key=self._answer_sort_key)
            if not answers:
                raise ValueError("Bu sorunun cevabı artık verilerde yok.")
            answer = answers[0]
            if goal["hints"] >= 2:
                raise ValueError("Bu vaka için bütün ipuçlarını aldın; önerilen kaydı panoya iğnele.")
            ref_kind, ref_id = self.split_key(answer)
            if goal["hints"] == 0 and kind == "olay":
                record = self.events.get(ref_id) if ref_kind == "event" else self.comics.get(ref_id)
                text = (f"Aradığın bir {'olay' if ref_kind == 'event' else 'çizgi roman'}; "
                        f"{self._decade((record or {}).get('year'))} içinde.")
            elif goal["hints"] == 0:
                character = self.characters.get(ref_id)
                place = world_map.get_place(character.get("home"))
                text = (f"Aradığın karakter {character.get('universe', 'Diğer')} evreninden"
                        + (f"; memleketi / üssü {place['name']}." if place else "."))
            else:
                key, text = answer, f"Cevap: {self.key_name(answer)}."
        goal["hints"] += 1
        goal["last_hint"] = key or ""
        goal.setdefault("hint_log", []).append(text)
        self._touch(investigation)
        return {"text": text, "key": key, "name": self.key_name(key) if key else ""}

    def _answer_sort_key(self, key):
        kind, ref_id = self.split_key(key)
        record = self.events.get(ref_id) if kind == "event" else self.comics.get(ref_id) if kind == "comic" else None
        return (kind != "event", (record or {}).get("year") or 0, self.key_name(key))

    def _chain_hint(self, investigation, status):
        """Zincir ipucu: başlangıç tarafındaki kanıtlardan hedef tarafındaki kanıtlara giden en kısa
        yolu ÇOK KAYNAKLI BFS ile bulur ve yolun üzerindeki panoda olmayan İLK halkayı önerir."""
        graph = self.case_graph()
        on_board = set(self._board_keys(investigation))
        starts = graph.reachable(self.case_key("character", status["start"]), on_board)
        goals = graph.reachable(status["target_key"], on_board)
        path = graph.find_path_between(starts, goals)                        # [GRAPH] çok kaynaklı BFS
        if not path:
            raise ValueError("Bu iki karakter birbirine bağlanamıyor.")
        index = next(i for i, node in enumerate(path) if node not in on_board)
        return {"key": path[index], "name": self.key_name(path[index]), "via": self.key_name(path[index - 1]),
                "remaining": sum(1 for node in path if node not in on_board)}

    def connection_hint(self, inv_id):
        """Bağlantı Zinciri ipucu (eski arayüz): {id, kind, key, name, via, remaining}."""
        investigation = self._open_investigation(inv_id)
        status = self.goal_status(investigation)
        if not status or status["broken"] or status["type"] != "zincir":
            raise ValueError("Bu dosya bir bağlantı vakası değil.")
        if status["solved"]:
            raise ValueError("Vaka zaten çözüldü.")
        hint = self._chain_hint(investigation, status)
        goal = investigation["goal"]
        goal["hints"] += 1
        goal["last_hint"] = hint["key"]
        goal.setdefault("hint_log", []).append(f"{hint['via']} ile {hint['name']} arasında bağlantı var.")
        self._touch(investigation)
        kind, ref_id = self.split_key(hint["key"])
        return dict(hint, id=ref_id, kind=kind)

    # ---- Oyun istatistikleri -----------------------------------------------------
    def case_stats(self):
        """Dedektif Oyunu özeti: toplam / tür başına çözülen vaka, yıldız, en iyi süre ve rütbe."""
        cases = [i for i in self.user["investigations"] if i.get("goal")]
        solved = [i for i in cases if i["goal"].get("solved_at")]
        stars = sum(i["goal"].get("stars", 0) for i in solved)
        by_type = {key: {"open": 0, "solved": 0, "stars": 0, "best": 0} for key in CASE_TYPES}
        for investigation in cases:
            goal = investigation["goal"]
            entry = by_type[self.case_type(goal)]
            if goal.get("solved_at"):
                entry["solved"] += 1
                entry["stars"] += goal.get("stars", 0)
                seconds = goal.get("seconds", 0)
                if seconds and (not entry["best"] or seconds < entry["best"]):
                    entry["best"] = seconds
            elif investigation.get("status") == "acik":
                entry["open"] += 1
        rank, next_rank, next_need = detective_rank(stars)
        return {"open": sum(e["open"] for e in by_type.values()), "solved": len(solved), "stars": stars,
                "by_type": by_type, "rank": rank, "next_rank": next_rank, "next_need": next_need}

    # ---- Oyun Salonu: Kahraman Kartları skorları -----------------------------------
    def card_game_stats(self):
        """Kahraman Kartları skorları: {played, won, lost, drawn, best} (best = en az elde kazanılan oyun)."""
        return dict(self.user["games"]["cards"])

    def record_card_game(self, winner, rounds):
        """Biten bir oyunu kaydeder. winner: 'player' / 'computer' / None (berabere). Yeni rekorsa True döner."""
        stats = self.user["games"]["cards"]
        stats["played"] += 1
        record = False
        if winner == "player":
            stats["won"] += 1
            if not stats["best"] or rounds < stats["best"]:
                stats["best"] = rounds
                record = True
        elif winner == "computer":
            stats["lost"] += 1
        else:
            stats["drawn"] += 1
        self.save_user()
        return record

    # ---- Oyun Salonu: Ben Kimim? skorları ------------------------------------------
    def whoami_stats(self):
        """Ben Kimim? skorları: {played, solved, cards, best: {kolay, normal, zor}} (best = en yüksek puan)."""
        stats = dict(self.user["games"]["whoami"])
        stats["best"] = dict(stats["best"])
        return stats

    def record_whoami(self, level, score, solved, cards):
        """Biten bir oyunu kaydeder (solved: bilinen kart, cards: toplam kart). Yeni rekorsa True döner."""
        stats = self.user["games"]["whoami"]
        if level not in stats["best"]:
            raise ValueError("Geçersiz zorluk.")
        stats["played"] += 1
        stats["solved"] += solved
        stats["cards"] += cards
        record = score > stats["best"][level]
        if record:
            stats["best"][level] = score
        self.save_user()
        return record

    # ---- Oyun Salonu: Şehir Savunması skorları --------------------------------------
    def defense_stats(self):
        """Şehir Savunması skorları: {played, won, defeated, best: {kolay, normal, zor}} (best = en yüksek skor)."""
        stats = dict(self.user["games"]["defense"])
        stats["best"] = dict(stats["best"])
        return stats

    def record_defense(self, level, won, score, defeated):
        """Biten bir oyunu kaydeder. Yeni rekorsa True döner."""
        stats = self.user["games"]["defense"]
        if level not in stats["best"]:
            raise ValueError("Geçersiz zorluk.")
        stats["played"] += 1
        stats["won"] += 1 if won else 0
        stats["defeated"] += defeated
        record = score > stats["best"][level]
        if record:
            stats["best"][level] = score
        self.save_user()
        return record

    # ---- Tamamlanan dosyalar yığını  [VERİ YAPISI: STACK] -------------------
    def complete_investigation(self, inv_id):
        """Dosyayı kapatır ve yığının ÜSTÜNE koyar (PUSH). Sonuç yazılmadan kapatılamaz."""
        investigation = self._open_investigation(inv_id)
        if investigation.get("goal") and not investigation["goal"].get("solved_at"):
            raise ValueError("Vakayı kapatmadan önce çözün: sorunun cevabını (ya da bağlantı zincirini) "
                             "panoya iğneleyin.")
        if not investigation.get("conclusion", "").strip():
            raise ValueError("Dosyayı tamamlamadan önce 'Sonuç' bölümüne vardığınız sonucu yazıp kaydedin.")
        investigation["status"] = "tamamlandi"
        investigation["completed_at"] = now_iso()
        self.investigation_history.push(inv_id)                           # [STACK] PUSH
        self._touch(investigation)
        return investigation

    def last_completed(self):
        """Yığının üstündeki (en son tamamlanan) dosya; yığın boşsa None."""
        top = self.investigation_history.peek()                           # [STACK] PEEK
        return self.get_investigation(top) if top else None

    def reopen_last_completed(self):
        """EN SON tamamlanan dosyayı yığından çıkarır (POP) ve yeniden açar.
        LIFO: daha önce tamamlananlar, üstlerindekiler açılmadan açılamaz. Yığın boşsa None."""
        while not self.investigation_history.is_empty():
            inv_id = self.investigation_history.pop()                     # [STACK] POP
            investigation = self.get_investigation(inv_id)
            if investigation:
                investigation["status"] = "acik"
                investigation["completed_at"] = ""
                self._touch(investigation)
                return investigation
        self.save_user()
        return None

    def history_list(self):
        """Yığındaki dosyalar ÜSTTEN alta (ilk eleman bir sonraki POP'ta çıkacak olan)."""
        return [inv for inv in (self.get_investigation(i) for i in reversed(self.investigation_history.to_list()))
                if inv]

    def _remove_from_history(self, inv_id):
        """Silinen dosyayı yığından çıkarır. Yığında yalnızca üstten çıkarabildiğimiz için
        aranan elemana kadar olanlar YARDIMCI bir yığına aktarılır, sonra geri konur;
        böylece diğer elemanların sırası bozulmaz."""
        helper = Stack()                                                  # [STACK] yardımcı yığın
        while not self.investigation_history.is_empty():
            top = self.investigation_history.pop()                        # POP
            if top == inv_id:
                break
            helper.push(top)                                              # PUSH (yardımcıya)
        while not helper.is_empty():
            self.investigation_history.push(helper.pop())                 # geri PUSH

    # =================================================================
    # KOLEKSİYON  (My Collection): favori çizgi romanlar, okuma listesi,
    #                              puanlar ve kişisel notlar
    # =================================================================
    def favorite_comics(self):
        return [self.comics[i] for i in self.user["favorite_comics"] if i in self.comics]

    def reading_queue(self):
        """Okuma sırası: [(çizgi roman, kayıt), ...] KUYRUK sırasıyla (baştan sona; ilk eklenen en başta)."""
        return [(self.comics[cid], self.user["reading"][cid]) for cid in self.reading_order   # [QUEUE] baştan sona
                if cid in self.comics and cid in self.user["reading"]]

    def next_to_read(self, exclude=None):
        """Okuma sırasında okunabilir dosyası olan ilk çizgi roman (yoksa None). Dosyasız yer tutucular atlanır.
        exclude: şu an okunan çizgi roman (okuyucudaki "Sıradaki" önerisi kendisini göstermesin)."""
        for comic, _record in self.reading_queue():
            if comic["id"] != exclude and self.comic_file_path(comic):
                return comic
        return None

    # ---- Puanlar: user.json -> "ratings": {comic_id: 1..5} -------------------
    # [VERİ YAPISI: DICTIONARY] Anahtar = çizgi roman id'si, değer = yıldız.
    # Bir çizgi romanın puanını okumak/yazmak O(1)'dir (listede aramak gerekmez).
    def rating(self, comic_id):
        value = self.user["ratings"].get(comic_id)
        return value if isinstance(value, int) and 1 <= value <= config.MAX_RATING else 0

    def set_rating(self, comic_id, stars):
        """Çizgi romana 1-5 yıldız verir; 0 puanı kaldırır."""
        if comic_id not in self.comics:
            raise ValueError("Çizgi roman bulunamadı.")
        if not isinstance(stars, int) or isinstance(stars, bool) or not 0 <= stars <= config.MAX_RATING:
            raise ValueError(f"Puan 0 ile {config.MAX_RATING} arasında bir tam sayı olmalı.")
        if stars == 0:
            self.user["ratings"].pop(comic_id, None)
        else:
            self.user["ratings"][comic_id] = stars
        self.save_user()

    def rated_comics(self):
        """[(çizgi roman, yıldız), ...] — en yüksek puanlı önce."""
        items = [(self.comics[cid], self.rating(cid)) for cid in self.user["ratings"]
                 if cid in self.comics and self.rating(cid)]
        items.sort(key=lambda pair: (-pair[1], normalize_text(pair[0]["title"])))
        return items

    def average_rating(self):
        stars = [s for _c, s in self.rated_comics()]
        return round(sum(stars) / len(stars), 1) if stars else None

    def rating_distribution(self):
        """{5: adet, 4: adet, ... 1: adet}"""
        counts = {s: 0 for s in range(config.MAX_RATING, 0, -1)}
        for _comic, stars in self.rated_comics():
            counts[stars] += 1
        return counts

    # ---- Kişisel notlar: user.json -> "notes": {"comic:<id>": {...}} --------
    # [VERİ YAPISI: DICTIONARY] Anahtar "tür:id" (ör. "character:batman") olduğu için
    # çizgi roman ve karakter notları aynı sözlükte çakışmadan, O(1) erişimle tutulur.
    @staticmethod
    def _note_key(kind, ref_id):
        return f"{kind}:{ref_id}"

    def personal_note(self, kind, ref_id):
        note = self.user["notes"].get(self._note_key(kind, ref_id))
        return note.get("text", "") if isinstance(note, dict) else ""

    def set_personal_note(self, kind, ref_id, text):
        """Çizgi roman veya karaktere kişisel not yazar. Boş metin notu siler.
        Dönüş: not kaydedildiyse True, silindiyse False."""
        if kind not in ("comic", "character"):
            raise ValueError("Not yalnızca çizgi roman veya karaktere eklenebilir.")
        if not self.ref_exists(kind, ref_id):
            raise ValueError("Not eklenecek kayıt bulunamadı.")
        text, error = validate_text(text, "Not", limit=config.MAX_NOTE, required=False)
        if error:
            raise ValueError(error)
        key = self._note_key(kind, ref_id)
        if not text:
            self.user["notes"].pop(key, None)
        else:
            self.user["notes"][key] = {"text": text, "updated_at": now_iso()}
        self.save_user()
        return bool(text)

    def personal_notes(self, query=""):
        """Bütün kişisel notlar (en son düzenlenen önce). Silinmiş kayıtlara ait notlar atlanır."""
        q = normalize_text(query)
        results = []
        for key, note in self.user["notes"].items():
            if not isinstance(note, dict) or ":" not in key:
                continue
            kind, ref_id = key.split(":", 1)
            if not self.ref_exists(kind, ref_id):
                continue
            item = {"kind": kind, "id": ref_id, "name": self.ref_name(kind, ref_id),
                    "text": note.get("text", ""), "updated_at": note.get("updated_at", "")}
            if q and q not in normalize_text(item["name"] + " " + item["text"]):
                continue
            results.append(item)
        results.sort(key=lambda n: n["updated_at"], reverse=True)
        return results

    def collection_stats(self):
        return {
            "favorite_comics": len(self.favorite_comics()),
            "favorite_characters": len(self.favorite_characters()),
            "reading_list": len(self.reading_queue()),
            "rated": len(self.rated_comics()),
            "average_rating": self.average_rating(),
            "notes": len(self.personal_notes()),
        }

    # ---- Temizleme (Settings sayfasından) -----------------------------------
    def clear_reading_history(self):
        self.user["reading"] = {}
        self.reading_order.clear()
        self.save_user()

    def clear_collection(self):
        """Favoriler, puanlar ve kişisel notlar silinir (çizgi romanlar ve karakterler kalır)."""
        for key in ("favorite_comics", "favorite_characters"):
            self.user[key] = []
        self.user["ratings"] = {}
        self.user["notes"] = {}
        self.save_user()

    # =================================================================
    # AYARLAR  (user.json -> "settings")
    # =================================================================
    def setting(self, key):
        """Ayarın değeri; kayıtlı değer geçersizse varsayılan değer döner."""
        value = self.user["settings"].get(key)
        valid = not isinstance(value, bool) and value in config.SETTING_CHOICES.get(key, [])
        return value if valid else config.SETTINGS_DEFAULTS[key]

    def set_setting(self, key, value):
        if key not in config.SETTINGS_DEFAULTS:
            raise ValueError("Bilinmeyen ayar.")
        if isinstance(value, bool) or value not in config.SETTING_CHOICES[key]:
            raise ValueError("Geçersiz ayar değeri.")
        self.user["settings"][key] = value
        self.save_user()

    # =================================================================
    # DASHBOARD İSTATİSTİKLERİ (gerçek verilerden hesaplanır)
    # =================================================================
    def dashboard_stats(self):
        counts = self.reading_counts()
        investigations = self.list_investigations()[:5]
        return {
            "collection": self.collection_stats(),
            "top_rated": self.rated_comics()[:5],
            "continue": self.continue_reading(),
            "next_to_read": self.next_to_read(),
            "events": len(self.events),
            "investigations": self.investigation_counts(),
            "characters": len(self.characters),
            "by_universe": self.characters.count_by_universe(),
            "comics": len(self.comics),
            "relationships": self.graph.edge_count(),
            "read": counts["okundu"],
            "reading": counts["okunuyor"],
            "to_read": counts["okunacak"],
            "favorites": self.favorite_characters(),
            "recent_reads": self.recent_reads(5),
            "recent_investigations": investigations,
            "queue": self.research_queue.to_list(),
            "most_connected": self.graph.most_connected(5),
        }
