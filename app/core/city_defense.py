"""
city_defense.py — OYUN SALONU: "Şehir Savunması" şerit savunma oyununun oyun mantığı.

Arayüzden bağımsızdır (app/ui/pages/city_defense_panel.py yalnızca bu sınıfı çağırır ve çizer), bu yüzden
testlerle doğrudan denenebilir (tests/test_city_defense.py). Zaman, update(dt) ile ilerletilir.

KURALLAR
  • Savaş alanında 5 şerit ve her şeritte 8 kare vardır. Kötüler dalgalar halinde sağdan gelir ve sola,
    şehre doğru yürür. Şehre ulaşan kötü 1 can götürür; canlar bitince şehir düşer.
  • ENERJİ KÜRELERİ: Şehrin üstüne düzenli olarak enerji küresi düşer, Stratejist kahramanlar küre üretir,
    yenilen kötüler küre bırakır. Küreler TIKLANARAK toplanır; toplanmayan küre birkaç saniye sonra söner.
  • Enerjiyle kadrodaki kahramanlar karelere yerleştirilir. Her kahramanın gücüne göre bir ROLÜ vardır
    (Nişancı, Muhafız, Dövüşçü, Büyücü, Stratejist) ve her kötünün bir TİPİ vardır (Koşucu, Dev, Uçan,
    Nişancı, Büyücü, Lider, Piyade). Roller ve tipler karakterin kanonik güçlerinden çıkarılır.
  • SÜPER GÜÇ: Sahadaki kahramanın süper güç halkası zamanla dolar; dolunca kahramana tıklanır.
  • GÜÇLENDİRME: Sahadaki bir kahramanın kartına tıklamak onu enerjiyle bir seviye yükseltir (en çok 3).
  • EZELİ DÜŞMAN: Kahraman ile kötü ilişki ağında birbirinin düşmanıysa (ör. Batman ve Joker) 2 kat hasar.
  • Her kahramandan sahada bir tane olabilir; yenilen kahraman bir süre sonra yeniden yerleştirilebilir.
  • Her dalganın son kötüsü bir LİDER'dir (BOSS): çok daha dayanıklıdır. Bütün dalgalar durursa şehir kurtulur.

KAHRAMAN / KÖTÜ AYRIMI (karakter kayıtlarında böyle bir alan yoktur; kanonik veriden çıkarılır)
  1) Takım: Avengers, Justice League, X-Men… kahraman takımları; Brotherhood of Mutants, Legion of Doom…
     kötü takımları.
  2) Takımı bunlardan biri olmayanlar için [GRAPH] ilişki ağı: bir kahraman takımı üyesinin DÜŞMANI olan
     kötüdür (Bane → Batman'in düşmanı); yalnızca kötülerle düşman olan kahramandır (Deadpool → Thanos'un
     düşmanı). Düşmanı olmayanlar dost/ortak oldukları tarafa katılır.

PUANLAR (Kahraman Kartları'ndaki 10–99 puanlardan, yani uygulamanın kendi verisinden; rol/tip katsayıyla çarpılır)
  Kahraman: hasar ← Bağlantı, can ← Deneyim, maliyet ← Şöhret (ünlü kahraman pahalıdır)
  Kötü    : can ← Olay + Bağlantı, hız ← yenilik (yeni karakterler daha hızlı), saldırı ← Şöhret

KULLANILAN VERİ YAPILARI
  [QUEUE]      DALGA SIRASI: gelecek bütün kötüler çıkış zamanına göre bir kuyruktadır; zamanı gelen baştan
               çıkar (dequeue) ve şeridine girer. Ekrandaki "Sıradaki Kötüler" listesi bu kuyruğun başıdır.
               ŞERİTLER: her şerit bir kuyruktur. Kötüler birbirini geçemez, sıraya girer; yeni gelen (Lider'in
               çağırdığı yardakçılar da) sona eklenir (enqueue). Kahramanlar kuyruğu BAŞTAN gezer ve önlerindeki
               ilk kötüye vurur; şehre ulaşan baştaki kötü kuyruktan çıkar (dequeue). Büyücü/süper güç aynı anda
               birkaç kötüyü yenebildiği için yenilenler kuyruk bir tur DÖNDÜRÜLEREK çıkarılır (her eleman
               dequeue edilir, yaşayanlar yeniden enqueue edilir: sıra bozulmaz).
  [GRAPH]      Kahraman/kötü ayrımı, kadronun seçimi (gelecek kötülerin düşmanları) ve 2 kat hasar.
  [DICTIONARY] Savaş alanı: (şerit, kare) -> kahraman, O(1). Karakter id -> puanlar/rol/tip.
               Rol ve tip tabloları da sözlüktür (rol adı -> katsayılar).
  [STACK]      Yerleştirme geçmişi: "Geri Al" son yerleştirilen kahramanı kaldırır (pop), enerjinin yarısı döner.
"""

import random

from app import config
from app.core.card_game import card_stats
from app.data_structures import Queue, Stack

LANES, COLS = 5, 8               # Şerit sayısı, şeritteki kare sayısı
SPAWN_X = COLS + 0.15            # Kötünün sahneye girdiği nokta (sağ kenar)
CITY_X = -0.25                   # Bu noktayı geçen kötü şehre ulaşmış sayılır
SPACING = 0.6                    # Aynı şeritte iki kötü arasındaki en kısa mesafe (birbirini geçemez)
START_LIVES = 5
START_ENERGY = 175
ORB_VALUE = 25                   # Bir enerji küresi
SKY_ORB_EVERY = 6.0              # Şehrin üstüne her 6 sn'de bir küre düşer
ORB_LIFE = 9.0                   # Toplanmayan küre bu kadar saniye sonra söner
BOUNTY = 15                      # Yenilen kötünün bıraktığı küre (Lider/BOSS 3 katı)
RECHARGE = 10.0                  # Yenilen kahraman bu kadar saniye sonra yeniden yerleştirilebilir
ENEMY_MULTIPLIER = 2             # Ezeli düşmana verilen hasar katı
ROSTER_SIZE = 8
FIRST_WAVE_AT = 10.0             # İlk kötünün gelişi (sn) — küre toplayıp kahraman yerleştirmeye zaman kalsın
WAVE_BREAK = 10.0                # Dalgalar arasındaki mola (sn)
SUPER_TIME = 20.0                # Süper güç halkasının dolma süresi (sn)
MAX_LEVEL = 3
SHOT_SPEED = 8.0                 # Mermi hızı (kare/sn)
BOSS_HP, FINAL_BOSS_HP = 2.0, 3.0  # Dalga liderinin can katı (son dalgada daha güçlü)
VILLAIN_RANGE = 2.5              # Nişancı kötü kahramana bu kadar kare kala durup ateş eder
HENCHMAN = "yardakci"            # Lider'in çağırdığı isimsiz yardakçılar (karakter değil, yer tutucu birim)

# Zorluk: anahtar -> (ad, dalgalardaki kötü sayıları, kötü canı katı, kötü havuzu (None = hepsi), çıkış aralığı)
LEVELS = {
    "kolay": ("Kolay", (4, 6, 8), 0.65, 12, 5.0),
    "normal": ("Normal", (6, 9, 12), 1.0, 20, 3.8),
    "zor": ("Zor", (7, 10, 13, 16), 1.25, None, 3.1),
}

# Kanonik takımlar (karakter kayıtlarındaki "team" alanı)
HERO_TEAMS = {"Avengers", "Justice League", "X-Men", "Teen Titans", "Defenders", "Birds of Prey",
              "Green Lantern Corps"}
VILLAIN_TEAMS = {"Apokolips", "Black Order", "Brotherhood of Mutants", "Dark Avengers", "Four Horsemen",
                 "Gotham City Sirens", "HYDRA", "Injustice Gang", "League of Assassins", "Legion of Doom",
                 "Marauders", "Sinestro Corps", "Sinister Six", "Villainy Inc.", "Suicide Squad"}
HERO, VILLAIN = "kahraman", "kotu"

# [VERİ YAPISI: DICTIONARY] Kahraman rolleri: rol -> özellikler. "words": karakterin güçlerinde aranan kelimeler.
# hp/damage: Kahraman Kartları puanlarından gelen can/hasarın katı; every: iki saldırı arası (sn);
# reach: kahramanın önündeki kaç kareye kadar vurabildiği.
HERO_ROLES = {
    "nisanci": {"name": "Nişancı", "desc": "Uzaktan ateş eder; mermisi şeritteki ilk kötüye çarpar.",
                "words": ("ışın", "nişancı", "okçu", "oklar", "silah", "ağ atıcı", "sonik", "çığlık", "kinetik",
                          "fırlat", "lazer", "yüzü", "bomba"),
                "hp": 0.8, "damage": 1.0, "every": 1.4, "reach": COLS, "shot": True, "cost": 0,
                "super": "Yaylım Ateşi", "super_desc": "şeritteki BÜTÜN kötülere 3 kat hasar"},
    "muhafiz": {"name": "Muhafız", "desc": "Çok dayanıklı bir duvar; yanına gelen kötüye vurur.",
                "words": ("süper güç", "dayanıklı", "zırh", "kalkan", "yenilmez", "iyileşme faktörü",
                          "hızlı iyileşme", "gama", "titan", "ölümsüz", "fiziksel güç", "tanrısal", "durdurulamaz",
                          "bilezik", "vibranyum", "herkül"),
                "hp": 2.4, "damage": 0.55, "every": 1.0, "reach": 0.35, "cost": 0,
                "super": "Kalkan Duvarı", "super_desc": "canı dolar, 6 sn kalkan, yakındaki kötüleri iter"},
    "dovuscu": {"name": "Dövüşçü", "desc": "Yakın dövüşte çok hızlı vurur.",
                "words": ("dövüş", "pençe", "kılıç", "akrobasi", "çeviklik", "suikast", "sopa", "asa", "kamçı",
                          "casus", "hız", "mızrak", "jimnastik"),
                "hp": 1.2, "damage": 0.7, "every": 0.55, "reach": 0.9, "cost": 0,
                "super": "Kombo", "super_desc": "öndeki kötüye 5 kat hasar ve 3 sn sersemletme"},
    "buyucu": {"name": "Büyücü", "desc": "Önündeki 2,5 karedeki BÜTÜN kötülere vurur ve onları yavaşlatır.",
               "words": ("büyü", "telepat", "telekinez", "zihin", "manyetizma", "gerçeklik", "kaos", "phoenix",
                         "yanılsama", "hava durumu", "şimşek", "yıldırım", "kozmik", "nekroplazma", "karanlık",
                         "korku", "dondurucu", "bitkileri"),
               "hp": 0.8, "damage": 0.75, "every": 2.2, "reach": 2.5, "area": True, "cost": 0,
               "super": "Fırtına", "super_desc": "3 şeritte 4 karelik alana 2,5 kat hasar, 5 sn yavaşlatma"},
    "stratejist": {"name": "Stratejist", "desc": "Enerji küresi üretir; zayıf da olsa uzaktan ateş eder.",
                   "words": ("dahi", "zekâ", "liderlik", "lider", "strateji", "dedektif", "kral", "hükümdar",
                             "deha", "bilgisayar", "servet"),
                   "hp": 0.9, "damage": 0.45, "every": 1.8, "reach": COLS, "shot": True, "cost": -25,
                   "orb_every": 9.0,
                   "super": "Usta Plan", "super_desc": "+100 enerji, yenilen kahramanlar hemen hazır"},
}
ROLE_ORDER = ("nisanci", "buyucu", "dovuscu", "muhafiz", "stratejist")   # Eşitlikte öndeki rol seçilir

# [VERİ YAPISI: DICTIONARY] Kötü tipleri: tip -> özellikler (hp/speed/dps: puanlardan gelen değerin katı)
VILLAIN_KINDS = {
    "piyade": {"name": "Piyade", "desc": "Yürür, önündeki kahramana saldırır.", "words": (),
               "hp": 1.0, "speed": 1.0, "dps": 1.0},
    "kosucu": {"name": "Koşucu", "desc": "Çok hızlı ama dayanıksız.",
               "words": ("hız", "çeviklik", "akrobasi", "jimnastik", "pençe", "hırsız", "casus", "kılıç",
                         "iyileşme faktörü"),
               "hp": 0.65, "speed": 1.8, "dps": 0.9},
    "dev": {"name": "Dev", "desc": "Yavaş ve çok dayanıklı; zırhı hasarın üçte birini emer.",
            "words": ("süper güç", "titan", "fiziksel güç", "durdurulamaz", "ölümsüz", "zırh", "gövde", "kemik",
                      "simbiyot", "venom ile", "dayanıklı"),
            "hp": 2.2, "speed": 0.65, "dps": 1.4, "armor": 0.35},
    "ucan": {"name": "Uçan", "desc": "Önüne çıkan ilk kahramanın üstünden atlar.",
             "words": ("uçuş", "planör", "ışınlanma"), "hp": 0.9, "speed": 1.15, "dps": 1.0, "jumps": 1},
    "nisanci": {"name": "Nişancı", "desc": "Kahramana 2,5 kare kala durur, 5 kez ateş eder, sonra saldırmaya yürür.",
                "words": ("ışın", "bomba", "silah", "lazer", "manyetizma", "şemsiye", "yüzü"),
                "hp": 0.85, "speed": 1.0, "dps": 0.9, "ammo": 5},
    "buyucu": {"name": "Büyücü", "desc": "Yakınındaki kötüleri iyileştirir.",
               "words": ("büyü", "yanılsama", "zihin", "telepat", "yapılar", "bitki", "feromon", "kozmik",
                         "nekroplazma", "gerçeklik", "zehir", "zehr"),
               "hp": 1.0, "speed": 0.9, "dps": 0.8, "heals": True},
    "lider": {"name": "Lider", "desc": "Sahaya girince yardakçılarını çağırır.",
              "words": ("deha", "dahi", "lider", "strateji", "suç", "hükümdar", "zekâ", "örgüt"),
              "hp": 1.4, "speed": 0.85, "dps": 1.1, "summons": 2},
}
KIND_ORDER = ("lider", "buyucu", "ucan", "nisanci", "dev", "kosucu")
HENCHMAN_INFO = {"name": "Yardakçı", "desc": "Lider'in çağırdığı isimsiz yardakçı.", "hp": 40, "speed": 0.42,
                 "dps": 8}


def _tr_lower(text):
    """Türkçe küçük harf: Python'un lower()'ı 'I' harfini 'i' yapar, Türkçede 'ı' olmalı."""
    return text.replace("I", "ı").replace("İ", "i").lower()


def _best_match(powers, table, order, default):
    """Güç listesinde en çok kelimesi geçen rol/tip. Hiçbiri geçmiyorsa default."""
    # "büyüme" (Ant-Man'in küçülüp büyümesi) bir büyü değildir: aramadan önce çıkarılır
    texts = [_tr_lower(power).replace("büyüme", "") for power in powers]
    scores = {key: sum(1 for text in texts if any(word in text for word in table[key]["words"])) for key in order}
    best = max(order, key=lambda key: (scores[key], -order.index(key)))
    return best if scores[best] else default


def hero_role(character):
    """Kahramanın rolü, kanonik güçlerinden: Iron Man (Repulsor ışınları) → Nişancı, Batman (Dahi, Dedektif) →
    Stratejist, Superman (Süper güç, Yenilmezlik) → Muhafız…"""
    return _best_match(character.get("powers") or [], HERO_ROLES, ROLE_ORDER, "dovuscu")


def villain_kind(character):
    """Kötünün tipi, kanonik güçlerinden: Joker (Kriminal deha) → Lider, Cheetah (Süper hız) → Koşucu…"""
    return _best_match(character.get("powers") or [], VILLAIN_KINDS, KIND_ORDER, "piyade")


def character_sides(data):
    """Her karakterin tarafı: {id: "kahraman" / "kotu"}. Önce takım, sonra [GRAPH] ilişki ağı."""
    graph = data.graph
    sides = {}
    for character in data.characters.all():
        team = character.get("team") or ""
        if team in HERO_TEAMS:
            sides[character["id"]] = HERO
        elif team in VILLAIN_TEAMS:
            sides[character["id"]] = VILLAIN
    seeded_heroes = {cid for cid, side in sides.items() if side == HERO}
    undecided = [c["id"] for c in data.characters.all() if c["id"] not in sides]
    # Düşmanlıklar: bir kahraman takımı üyesinin düşmanı kötüdür; düşmanlarının hepsi kötüyse kahramandır.
    # Sonuç diğer kararları etkileyebileceği için hiçbir şey değişmeyene kadar tekrarlanır.
    changed = True
    while changed:
        changed = False
        for char_id in undecided:
            if char_id in sides:
                continue
            enemies = [other for other, edge in graph.neighbors(char_id) if edge["type"] == "dusman"]
            if not enemies:
                continue
            if any(other in seeded_heroes for other in enemies):
                sides[char_id] = VILLAIN
                changed = True
            elif all(sides.get(other) == VILLAIN for other in enemies):
                sides[char_id] = HERO
                changed = True
    # Hâlâ kararsız olanlar (düşmanı yok ya da karışık): dost/aile/ortak oldukları tarafa katılır
    for char_id in undecided:
        if char_id in sides:
            continue
        votes = {HERO: 0, VILLAIN: 0}
        for other, edge in graph.neighbors(char_id):
            if edge["type"] != "dusman" and other in sides:
                votes[sides[other]] += 1
        sides[char_id] = VILLAIN if votes[VILLAIN] > votes[HERO] else HERO
    return sides


def unit_stats(data):
    """[DICTIONARY] id -> birim değerleri. Kahraman Kartları'nın 10–99 puanlarından ve güçlerden türetilir."""
    stats = {}
    for char_id, values in card_stats(data).items():
        link, events, years, fame = (values[key][0] for key in ("baglanti", "olay", "deneyim", "sohret"))
        character = data.characters.get(char_id) or {}
        stats[char_id] = {
            # Kahraman olarak (rol katsayısından önceki temel değerler)
            "damage": round(15 + link * 0.28),                   # 18..43 vuruş hasarı
            "hero_hp": round(120 + years * 1.5),                 # 135..270 can
            "cost": 50 + 25 * round(fame / 33),                  # 50 / 75 / 100 / 125 enerji
            "role": hero_role(character),
            # Kötü olarak (tip katsayısından önceki temel değerler)
            "villain_hp": round(50 + events * 0.8 + link * 0.6),  # ~65..185 can (zorlukla çarpılır)
            "speed": round(0.22 + (99 - years) / 89 * 0.14, 3),  # 0.22..0.36 kare/sn (yeniler hızlı)
            "dps": round(12 + fame * 0.12, 1),                   # Kahramana saniyede verdiği hasar
            "kind": villain_kind(character),
        }
    return stats


class CityDefenseGame:
    """Bir Şehir Savunması oyunu."""

    def __init__(self, data, level="normal", rng=None, waves=None, roster=None):
        """waves: testler için elle dalga listesi [[(şerit, kötü id), ...], ...] (elle verilen dalgalarda lider
        yoktur); roster: elle kadro."""
        if level not in LEVELS:
            raise ValueError("Geçersiz zorluk.")
        self.data = data
        self.level = level
        self.rng = rng or random.Random()
        name, counts, self.hp_multiplier, pool_size, self.spawn_every = LEVELS[level]
        self.sides = character_sides(data)                       # [GRAPH] ile çıkarılan taraflar
        self.stats = unit_stats(data)                            # [DICTIONARY] id -> değerler
        popularity = {cid: rank for rank, cid in enumerate(config.CHARACTER_POPULARITY)}
        by_fame = sorted(self.stats, key=lambda cid: (popularity.get(cid, 999), cid))
        self.villain_pool = [cid for cid in by_fame if self.sides.get(cid) == VILLAIN]
        if pool_size:
            self.villain_pool = self.villain_pool[:pool_size]
        bosses = waves is None
        if waves is None:
            waves = [[(self.rng.randrange(LANES), self.rng.choice(self.villain_pool)) for _ in range(count - 1)]
                     + [(self.rng.randrange(LANES), self.rng.choice(self.villain_pool[:8]))]   # Son: ünlü bir lider
                     for count in counts]
        self.total_waves = len(waves)
        self.wave_queue = Queue()                                # [QUEUE] dalga sırası (çıkış zamanına göre)
        moment = FIRST_WAVE_AT
        for number, wave in enumerate(waves, 1):
            for index, (lane, villain) in enumerate(wave):
                if not 0 <= lane < LANES or villain not in self.stats:
                    raise ValueError("Geçersiz dalga kaydı.")
                boss = bosses and index == len(wave) - 1
                self.wave_queue.enqueue({"time": round(moment, 2), "lane": lane, "villain": villain,
                                         "wave": number, "boss": boss,
                                         "final": boss and number == len(waves)})
                if index < len(wave) - 1:
                    moment += max(1.5, self.spawn_every - 0.3 * (number - 1))   # Sonraki dalgalar sıkışır
            moment += WAVE_BREAK
        self.total_villains = len(self.wave_queue)
        self.lanes = [Queue() for _ in range(LANES)]             # [QUEUE] her şeritteki kötüler (baştaki öndedir)
        self.grid = {}                                           # [DICTIONARY] (şerit, kare) -> kahraman
        self.placements = Stack()                                # [STACK] yerleştirme geçmişi ("Geri Al")
        self.roster = roster or self._choose_roster(by_fame)
        self.recharge = {}                                       # kahraman id -> kalan bekleme (sn)
        self.orbs = []                                           # Sahadaki enerji küreleri
        self.shots = []                                          # Uçan mermiler (kahramanların ve kötülerin)
        self.time = 0.0
        self.energy = START_ENERGY
        self.lives = START_LIVES
        self.wave = 0
        self.defeated = 0                                        # Yenilen kötü karakterler
        self.henchmen_defeated = 0
        self.bosses_defeated = 0
        self.finished = False
        self.won = False
        self._sky_timer = SKY_ORB_EVERY - 2.0                    # İlk küre oyunun 2. saniyesinde düşer
        self._next_uid = 1

    # ---- Kurulum -------------------------------------------------------------------------
    def _choose_roster(self, by_fame):
        """Kadro: önce gelecek kötülerin EZELİ DÜŞMANLARI ([GRAPH]), sonra eksik roller, sonra ünlüler."""
        incoming = [entry["villain"] for entry in self.wave_queue]
        heroes = [cid for cid in by_fame if self.sides.get(cid) == HERO]
        counter = {hero: sum(1 for villain in incoming if self.is_enemy(hero, villain)) for hero in heroes}
        rivals = sorted((h for h in heroes if counter[h]), key=lambda h: (-counter[h], heroes.index(h)))
        roster = rivals[:ROSTER_SIZE - 3]
        for role in ("stratejist", "muhafiz", "nisanci", "buyucu"):   # Enerji üreten biri mutlaka olsun
            if len(roster) < ROSTER_SIZE and not any(self.role(hero) == role for hero in roster):
                extra = next((hero for hero in heroes if self.role(hero) == role and hero not in roster), None)
                if extra:
                    roster.append(extra)
        for hero in heroes:                                      # Kalan yerler: ünlü kahramanlar
            if len(roster) >= ROSTER_SIZE:
                break
            if hero not in roster:
                roster.append(hero)
        return roster

    # ---- Bilgi ------------------------------------------------------------------------------
    def character(self, char_id):
        return self.data.characters.get(char_id)                 # [DICTIONARY] O(1)

    def role(self, hero):
        return self.stats[hero]["role"]

    def kind(self, villain):
        return "yardakci" if villain == HENCHMAN else self.stats[villain]["kind"]

    def unit_name(self, unit_or_id):
        char_id = unit_or_id["id"] if isinstance(unit_or_id, dict) else unit_or_id
        return HENCHMAN_INFO["name"] if char_id == HENCHMAN else self.data.character_name(char_id)

    def is_enemy(self, hero, villain):
        """[GRAPH] İki karakter arasında 'dusman' kenarı var mı?"""
        if villain == HENCHMAN:
            return False
        edge = self.data.graph.get_edge(hero, villain)
        return bool(edge) and edge["type"] == "dusman"

    def cost(self, hero):
        return max(50, self.stats[hero]["cost"] + HERO_ROLES[self.role(hero)]["cost"])

    def hero_cell(self, hero):
        """Kahraman sahadaysa (şerit, kare), değilse None."""
        for cell, unit in self.grid.items():
            if unit["id"] == hero:
                return cell
        return None

    def hero_unit(self, hero):
        cell = self.hero_cell(hero)
        return self.grid[cell] if cell else None

    def upcoming(self, limit=6):
        """Dalga sırasının başındaki kötüler (önce gelecek olan önce) — [QUEUE] baştan sona."""
        return self.wave_queue.to_list()[:limit]

    def enemy_lanes(self, hero):
        """Kahramanın ezeli düşmanlarının bulunduğu ya da gelmekte olduğu şeritler."""
        lanes = {lane for lane in range(LANES) for unit in self.lanes[lane] if self.is_enemy(hero, unit["id"])}
        lanes |= {entry["lane"] for entry in self.wave_queue if self.is_enemy(hero, entry["villain"])}
        return lanes

    def remaining(self):
        """Henüz yenilmemiş (sahada ya da sırada bekleyen) kötü sayısı."""
        return len(self.wave_queue) + sum(len(lane) for lane in self.lanes)

    def score(self):
        return (self.defeated * 10 + self.henchmen_defeated * 3 + self.bosses_defeated * 40
                + (self.lives * 30 if self.won else 0))

    def can_place(self, hero, lane, col):
        """(bool, sebep). Sebep ekranda gösterilir."""
        if self.finished:
            return False, "Oyun bitti."
        if hero not in self.roster:
            return False, "Bu kahraman kadronda değil."
        if not (0 <= lane < LANES and 0 <= col < COLS):
            return False, "Savaş alanının dışı."
        if (lane, col) in self.grid:
            return False, "Bu kare dolu."
        if self.hero_cell(hero):
            return False, "Bu kahraman zaten sahada (her kahramandan bir tane)."
        if self.recharge.get(hero, 0) > 0:
            return False, f"Kahraman toparlanıyor: {self.recharge[hero]:.0f} sn."
        if self.energy < self.cost(hero):
            return False, f"Yetersiz enerji ({self.cost(hero)} gerekli)."
        if any(col - 0.8 < unit["x"] < col + 1 for unit in self.lanes[lane]):   # Kötü ~0,8 kare yer kaplar
            return False, "Bu karede bir kötü var."
        return True, ""

    def upgrade_cost(self, hero):
        """Sahadaki kahramanı bir seviye yükseltmenin bedeli (en yüksek seviyedeyse None)."""
        unit = self.hero_unit(hero)
        if unit is None or unit["level"] >= MAX_LEVEL:
            return None
        return 25 * round(self.cost(hero) * (0.8 if unit["level"] == 1 else 1.2) / 25)

    # ---- Oyuncu işlemleri ------------------------------------------------------------------
    def place(self, hero, lane, col):
        ok, reason = self.can_place(hero, lane, col)
        if not ok:
            raise ValueError(reason)
        role = self.role(hero)
        spec, base = HERO_ROLES[role], self.stats[hero]
        hp = round(base["hero_hp"] * spec["hp"])
        unit = {"id": hero, "role": role, "lane": lane, "col": col, "level": 1, "hp": hp, "max_hp": hp,
                "damage": round(base["damage"] * spec["damage"]), "every": spec["every"], "cooldown": 0.4,
                "cost": self.cost(hero), "power": 0.0, "orb_timer": spec.get("orb_every", 0) * 0.5,
                "shield": 0.0, "hit": -9.0, "acted": -9.0, "placed": self.time, "upgraded": -9.0}
        self.grid[(lane, col)] = unit                            # [DICTIONARY] kareye yerleştir
        self.energy -= unit["cost"]
        self.placements.push((hero, lane, col))                  # [STACK] PUSH: son yerleştirme üstte
        return unit

    def undo(self):
        """Geri Al: yığının üstündeki yerleştirmeyi kaldırır (POP); enerjinin yarısı geri döner.
        Kahraman o arada yenildiyse kayıt atlanır ve bir alttakine bakılır. Dönüş: kaldırılan kahraman id'si."""
        while not self.placements.is_empty():
            hero, lane, col = self.placements.pop()              # [STACK] POP
            unit = self.grid.get((lane, col))
            if unit and unit["id"] == hero:
                del self.grid[(lane, col)]
                self.energy += unit["cost"] // 2
                return hero
        return None

    def collect(self, orb_id):
        """Tıklanan küreyi toplar: enerji artar. Dönüş: toplanan küre (yoksa None)."""
        for orb in self.orbs:
            if orb["id"] == orb_id:
                self.orbs.remove(orb)
                self.energy += orb["value"]
                return orb
        return None

    def upgrade(self, hero):
        """Sahadaki kahramanı bir seviye yükseltir: hasar ×1,35, can ×1,25 (ve can dolar)."""
        price = self.upgrade_cost(hero)
        if self.finished or price is None:
            raise ValueError("Bu kahraman güçlendirilemez.")
        if self.energy < price:
            raise ValueError(f"Yetersiz enerji ({price} gerekli).")
        unit = self.hero_unit(hero)
        self.energy -= price
        unit["level"] += 1
        unit["damage"] = round(unit["damage"] * 1.35)
        unit["max_hp"] = round(unit["max_hp"] * 1.25)
        unit["hp"] = unit["max_hp"]
        unit["upgraded"] = self.time
        return unit

    def use_super(self, lane, col):
        """Halkası dolan kahramanın süper gücü. Dönüş: olay listesi (ekrandaki efektler için)."""
        unit = self.grid.get((lane, col))
        if self.finished or unit is None or unit["power"] < 1:
            raise ValueError("Süper güç henüz hazır değil.")
        unit["power"] = 0.0
        unit["acted"] = self.time
        events = [("super", {"role": unit["role"], "lane": lane, "col": col, "id": unit["id"]})]
        role, queue = unit["role"], self.lanes[lane]
        if role == "nisanci":                                    # Bütün şerit
            for villain in queue:                                # [QUEUE] baştan sona gezilir
                if villain["x"] >= col + 1 - 1e-6 and self._on_field(villain):
                    self._hit(unit, villain, unit["damage"] * 3, events)
        elif role == "muhafiz":
            unit["hp"] = unit["max_hp"]
            unit["shield"] = 6.0
            self._push_back(lane, col + 1, 1.5, 1.2)
        elif role == "dovuscu":
            target = self._first_ahead(lane, col)
            if target and target["x"] - (col + 1) <= 2.5 and self._on_field(target):
                self._hit(unit, target, unit["damage"] * 5, events)
                target["stun"] = 3.0
        elif role == "buyucu":
            for row in (lane - 1, lane, lane + 1):
                if 0 <= row < LANES:
                    for villain in self.lanes[row]:
                        if col + 1 - 1e-6 <= villain["x"] <= col + 5 and self._on_field(villain):
                            self._hit(unit, villain, unit["damage"] * 2.5, events)
                            villain["slow"] = 5.0
        else:                                                    # Stratejist
            self.energy += 100
            self.recharge.clear()
        for row in range(LANES):
            self._remove_dead(row, events)
        self._check_end(events)
        return events

    # ---- Zaman -----------------------------------------------------------------------------
    def update(self, dt):
        """Oyunu dt saniye ilerletir. Dönüş: olay listesi [(tür, bilgi), ...] (ekrandaki efektler için)."""
        if self.finished or dt <= 0:
            return []
        events = []
        self.time += dt
        for hero in list(self.recharge):
            self.recharge[hero] -= dt
            if self.recharge[hero] <= 0:
                del self.recharge[hero]
        self._tick_orbs(dt, events)
        self._spawn(events)
        for lane in range(LANES):
            self._move_lane(lane, dt, events)
        self._villain_actions(dt, events)
        self._hero_actions(dt, events)
        self._move_shots(dt, events)
        for lane in range(LANES):
            self._remove_dead(lane, events)
        self._check_end(events)
        return events

    def _check_end(self, events):
        if self.finished:
            return
        if self.lives <= 0:
            self.finished, self.won = True, False
            events.append(("bitti", False))
        elif self.wave_queue.is_empty() and all(lane.is_empty() for lane in self.lanes):
            self.finished, self.won = True, True
            events.append(("bitti", True))

    def _add_orb(self, x, row, value, source, events):
        orb = {"id": self._next_uid, "x": x, "row": row, "value": value, "born": self.time, "source": source}
        self._next_uid += 1
        self.orbs.append(orb)
        events.append(("kure", orb))
        return orb

    def _tick_orbs(self, dt, events):
        """Gökten küre düşer; süresi dolan küreler söner."""
        self._sky_timer += dt
        if self._sky_timer >= SKY_ORB_EVERY:
            self._sky_timer -= SKY_ORB_EVERY
            self._add_orb(self.rng.uniform(0.6, COLS - 0.6), self.rng.uniform(0.2, LANES - 0.8), ORB_VALUE,
                          "gok", events)
        for orb in [o for o in self.orbs if self.time - o["born"] > ORB_LIFE]:
            self.orbs.remove(orb)
            events.append(("sondu", orb))

    def _spawn(self, events):
        """Zamanı gelen kötüler dalga sırasının BAŞINDAN çıkar ve şeridinin SONUNA girer."""
        while not self.wave_queue.is_empty() and self.wave_queue.peek()["time"] <= self.time:
            entry = self.wave_queue.dequeue()                    # [QUEUE] DEQUEUE: dalga sırası
            if entry["wave"] != self.wave:
                self.wave = entry["wave"]
                events.append(("dalga", self.wave))
            self._enter(entry["lane"], entry["villain"], events, boss=entry.get("boss"), final=entry.get("final"))

    def _enter(self, lane, villain, events, boss=False, final=False, leader=None):
        """Yeni kötü şeridin SONUNA girer (enqueue). leader: yardakçıyı çağıran Lider."""
        queue = self.lanes[lane]
        last = queue.to_list()[-1] if not queue.is_empty() else None
        x = SPAWN_X if last is None else max(SPAWN_X, last["x"] + SPACING)
        if villain == HENCHMAN:
            kind, spec = "yardakci", {}
            hp, speed, dps = round(HENCHMAN_INFO["hp"] * self.hp_multiplier), HENCHMAN_INFO["speed"], \
                HENCHMAN_INFO["dps"]
        else:
            kind = self.kind(villain)
            spec, base = VILLAIN_KINDS[kind], self.stats[villain]
            hp = base["villain_hp"] * self.hp_multiplier * spec["hp"]
            if boss:
                hp *= FINAL_BOSS_HP if final else BOSS_HP
            hp, speed, dps = round(hp), base["speed"] * spec["speed"], base["dps"] * spec["dps"]
        unit = {"uid": self._next_uid, "id": villain, "kind": kind, "lane": lane, "x": x, "hp": hp, "max_hp": hp,
                "speed": round(speed, 3), "dps": round(dps, 1), "armor": spec.get("armor", 0.0),
                "boss": bool(boss), "leader": leader, "target": None, "slow": 0.0, "stun": 0.0,
                "jumps": spec.get("jumps", 0), "jump": None, "ammo": spec.get("ammo", 0), "summons": spec.get("summons", 0) and 2,
                "timer": 0.6, "hit": -9.0, "acted": -9.0}
        self._next_uid += 1
        queue.enqueue(unit)                                      # [QUEUE] ENQUEUE: şeridin sonuna
        events.append(("geldi", unit))
        return unit

    def _barrier(self, lane, x):
        """Kötünün önündeki (solundaki) en yakın kahramanın sağ kenarı; yoksa None."""
        edges = [col + 1 for (row, col) in self.grid if row == lane and col + 1 <= x + 1e-6]
        return max(edges) if edges else None

    def _move_lane(self, lane, dt, events):
        """Şeritteki kötüleri baştan sona yürütür. Kimse öndekini geçemez (sıra bozulmaz: FIFO)."""
        ahead = None
        for unit in self.lanes[lane]:                            # [QUEUE] baştan sona
            unit["slow"] = max(0.0, unit["slow"] - dt)
            unit["stun"] = max(0.0, unit["stun"] - dt)
            speed = 0.0 if unit["stun"] > 0 else unit["speed"] * (0.5 if unit["slow"] > 0 else 1.0)
            new_x = unit["x"] - speed * dt
            barrier = self._barrier(lane, unit["x"])
            ranged = unit["ammo"] > 0                            # Nişancı kötü (mermisi bitince yakına gelir)
            unit["target"] = None
            stop_at = None
            if barrier is not None:
                # Nişancı kötü menzilde durur ama savaş alanının içinde (geçitte durursa kimse ona vuramazdı)
                stop_at = max(barrier, min(barrier + VILLAIN_RANGE, COLS - 0.6)) if ranged else barrier
                if new_x <= stop_at:
                    if unit["jumps"] and ahead is None:          # Uçan: kahramanın üstünden atlar
                        unit["jumps"] -= 1
                        unit["jump"] = (unit["x"], self.time)
                        new_x = barrier - 1                      # Kahramanın hemen soluna konar
                        events.append(("sicra", unit))
                    else:                                        # Durur ve kahramana saldırır
                        new_x = max(new_x, min(unit["x"], stop_at))
                        unit["target"] = (lane, barrier - 1)
            if ahead is not None and new_x < ahead["x"] + SPACING:
                new_x = ahead["x"] + SPACING                     # Öndekini geçemez: sırada bekler
                if unit["target"] and new_x > stop_at + 1e-6:
                    unit["target"] = None
            unit["x"] = new_x
            ahead = unit
            if unit["target"] in self.grid and not ranged and unit["stun"] <= 0:
                self._hurt(self.grid[unit["target"]], unit["dps"] * dt, events)
        front = self.lanes[lane].peek()
        if front is not None and front["x"] <= CITY_X:
            self.lanes[lane].dequeue()                           # [QUEUE] DEQUEUE: şehre ulaştı
            self.lives = max(0, self.lives - 1)
            events.append(("sehir", front))

    def _hurt(self, hero, amount, events):
        """Kahraman hasar alır (kalkan hasarın %90'ını engeller); canı biterse sahadan çıkar."""
        if hero["shield"] > 0:
            amount *= 0.1
        hero["hp"] -= amount
        hero["hit"] = self.time
        cell = (hero["lane"], hero["col"])
        if hero["hp"] <= 0 and self.grid.get(cell) is hero:
            del self.grid[cell]                                  # Kahraman yenildi
            self.recharge[hero["id"]] = RECHARGE
            events.append(("yenildi", hero))

    def _villain_actions(self, dt, events):
        """Nişancı kötüler ateş eder, Büyücüler iyileştirir, Liderler yardakçı çağırır."""
        for lane in range(LANES):
            for unit in self.lanes[lane]:
                if unit["stun"] > 0 or not self._on_field(unit):
                    continue
                unit["timer"] -= dt
                if unit["timer"] > 0:
                    continue
                kind = unit["kind"]
                if unit["ammo"] and unit["target"] in self.grid:
                    unit["ammo"] -= 1
                    unit["timer"] = 1.6
                    unit["acted"] = self.time
                    hero = self.grid[unit["target"]]
                    self.shots.append({"team": VILLAIN, "lane": lane, "x": unit["x"], "damage": unit["dps"] * 1.6,
                                       "col": hero["col"], "victim": hero["id"], "kind": kind})
                elif kind == "buyucu":
                    unit["timer"] = 3.5
                    healed = False
                    for other in self.lanes[lane]:
                        if abs(other["x"] - unit["x"]) <= 2.0 and 0 < other["hp"] < other["max_hp"]:
                            other["hp"] = min(other["max_hp"], other["hp"] + round(other["max_hp"] * 0.15))
                            healed = True
                    if healed:
                        unit["acted"] = self.time
                        events.append(("sifa", {"lane": lane, "x": unit["x"]}))
                elif kind == "lider" and unit["summons"]:
                    unit["summons"] -= 1
                    unit["timer"] = 14.0
                    unit["acted"] = self.time
                    for _ in range(2):
                        self._enter(lane, HENCHMAN, events, leader=unit["id"])
                    events.append(("cagir", {"lane": lane, "x": unit["x"], "id": unit["id"]}))
                else:
                    unit["timer"] = 1.0

    @staticmethod
    def _on_field(unit):
        """Kötü savaş alanında mı? (Geçitte sırasını bekleyenlere vurulmaz, onlar da saldırmaz.)"""
        return unit["x"] <= COLS + 1e-6

    def _first_ahead(self, lane, col):
        """Kuyruğu BAŞTAN gezerek kahramanın önündeki (sağındaki) ilk yaşayan kötü. Genellikle kuyruğun başıdır;
        Uçan bir kötü kahramanın üstünden atladıysa baştaki arkada kalır ve sıradaki hedef olur."""
        for unit in self.lanes[lane]:                            # [QUEUE] baştan sona
            if unit["hp"] > 0 and unit["x"] >= col + 1 - 1e-6:
                return unit
        return None

    def _hero_actions(self, dt, events):
        """Kahramanlar: süper güç dolar, Stratejist küre üretir, herkes rolüne göre saldırır."""
        for (lane, col), hero in sorted(self.grid.items()):
            spec = HERO_ROLES[hero["role"]]
            hero["cooldown"] = max(0.0, hero["cooldown"] - dt)
            hero["shield"] = max(0.0, hero["shield"] - dt)
            hero["power"] = min(1.0, hero["power"] + dt / SUPER_TIME)
            if spec.get("orb_every"):
                hero["orb_timer"] -= dt
                if hero["orb_timer"] <= 0:
                    hero["orb_timer"] = spec["orb_every"] * (0.85 ** (hero["level"] - 1))
                    self._add_orb(col + 0.5, lane, ORB_VALUE, "kahraman", events)
            if hero["cooldown"] > 0:
                continue
            target = self._first_ahead(lane, col)
            if target is None or not self._on_field(target) or target["x"] - (col + 1) > spec["reach"] + 1e-6:
                continue
            hero["cooldown"] = hero["every"]
            hero["acted"] = self.time
            hero["power"] = min(1.0, hero["power"] + 0.03)
            if spec.get("shot"):                                 # Mermi: çarpınca hasar verir
                self.shots.append({"team": HERO, "lane": lane, "x": col + 0.85, "col": col,
                                   "damage": hero["damage"], "owner": hero["id"], "role": hero["role"]})
            elif spec.get("area"):                               # Büyücü: menzildeki herkes
                for villain in self.lanes[lane]:
                    if col + 1 - 1e-6 <= villain["x"] <= col + 1 + spec["reach"] and self._on_field(villain):
                        self._hit(hero, villain, hero["damage"], events)
                        villain["slow"] = max(villain["slow"], 1.6)
                events.append(("alan", {"lane": lane, "col": col, "reach": spec["reach"]}))
            else:
                self._hit(hero, target, hero["damage"], events)

    def _hit(self, hero, villain, damage, events):
        """Kahraman bir kötüye vurur. Ezeli düşmansa 2 kat ([GRAPH]); Dev'in zırhı hasarı azaltır."""
        if villain["hp"] <= 0:
            return
        bonus = self.is_enemy(hero["id"], villain["id"])         # [GRAPH] ezeli düşman
        damage = round(damage * (ENEMY_MULTIPLIER if bonus else 1) * (1 - villain["armor"]))
        villain["hp"] -= damage
        villain["hit"] = self.time
        events.append(("vurus", {"lane": villain["lane"], "col": hero["col"], "uid": villain["uid"],
                                 "x": villain["x"], "bonus": bonus, "damage": damage,
                                 "role": hero.get("role")}))

    def _move_shots(self, dt, events):
        """Mermiler ilerler. Kahraman mermisi şeritte önündeki ilk kötüye, kötü mermisi kahramana çarpar."""
        flying = []
        for shot in self.shots:
            if shot["team"] == HERO:
                shot["x"] += SHOT_SPEED * dt
                target = self._first_ahead(shot["lane"], shot["col"])
                if target is not None and shot["x"] >= target["x"]:
                    owner = {"id": shot["owner"], "col": shot["col"], "role": shot["role"]}
                    self._hit(owner, target, shot["damage"], events)
                    continue
                if shot["x"] > SPAWN_X + 0.5:
                    continue
            else:
                shot["x"] -= SHOT_SPEED * 0.75 * dt
                if shot["x"] <= shot["col"] + 1:
                    hero = self.grid.get((shot["lane"], shot["col"]))
                    if hero is not None and hero["id"] == shot["victim"]:
                        self._hurt(hero, shot["damage"], events)
                    continue
            flying.append(shot)
        self.shots = flying

    def _push_back(self, lane, edge, within, amount):
        """Muhafız süper gücü: kenara 'within' kareden yakın kötüleri geri iter; arkadakiler de sıra bozulmadan
        geriler (kimse öndekini geçmez)."""
        ahead = None
        for unit in self.lanes[lane]:                            # [QUEUE] baştan sona
            if edge - 1e-6 <= unit["x"] <= edge + within:
                unit["x"] = min(SPAWN_X, unit["x"] + amount)
                unit["stun"] = max(unit["stun"], 1.0)
            if ahead is not None and unit["x"] < ahead["x"] + SPACING:
                unit["x"] = ahead["x"] + SPACING
            ahead = unit

    def _remove_dead(self, lane, events):
        """Yenilen kötüleri şerit kuyruğundan çıkarır. Kuyruğun ortasından eleman silinemez; bu yüzden kuyruk bir
        tur döndürülür: her eleman baştan çıkar (dequeue), yaşayanlar sona geri girer (enqueue). Sıra korunur."""
        queue = self.lanes[lane]
        if all(unit["hp"] > 0 for unit in queue):
            return
        for _ in range(len(queue)):
            unit = queue.dequeue()                               # [QUEUE] DEQUEUE
            if unit["hp"] > 0:
                queue.enqueue(unit)                              # [QUEUE] ENQUEUE (sıra aynı kalır)
            else:
                self._defeat(unit, events)

    def _defeat(self, unit, events):
        if unit["id"] == HENCHMAN:
            self.henchmen_defeated += 1
        else:
            self.defeated += 1
            if unit["boss"]:
                self.bosses_defeated += 1
            self._add_orb(min(COLS - 0.4, max(0.4, unit["x"] + 0.4)), unit["lane"],
                          BOUNTY * (3 if unit["boss"] else 1), "kotu", events)
        events.append(("yendi", unit))
