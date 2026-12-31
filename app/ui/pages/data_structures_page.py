"""
data_structures_page.py — Veri Yapıları: ofisteki kara tahta.

Tahtanın tamamında dört çizim durur (Graph, Dictionary, Stack, Queue). Birine tıklayınca tahta silinir ve o yapı
açılır: solda ders notu (sayfa sayfa), sağda uygulamanın GERÇEK verisiyle çalışan canlı gösterim:

  • Graph      : seçilen karakterden BFS adım adım yürür; kuyruğun içi her adımda görünür
  • Dictionary : anahtar yazılır, hangi kovaya (bucket) düştüğü ve kaydı gösterilir
  • Stack      : karakter gezintisi ve kapanan dosyalar yığını + elle push / pop
  • Queue      : araştırma sırası + elle enqueue / dequeue
"""

import math
import time

from app import config
from app.core import print_art
from app.data_structures import Queue, Stack
from app.ui import animation
from app.ui.chalk import BLUE, DIM, GREEN, PINK, SIGNS, WHITE, YELLOW, Chalk
from app.ui.office import SceneView, ScenePage, Slip
from app.ui.widgets import canvas_font, option_menu

C = config.COLORS
NAMES = ["Graph", "Dictionary", "Stack", "Queue"]
COLORS = {"Graph": PINK, "Dictionary": YELLOW, "Stack": BLUE, "Queue": GREEN}
SOFT = (206, 218, 204)                           # silik beyaz tebeşir

# Genel bakış: yapı -> (Türkçesi, neden seçildi, nerede)
OVERVIEW = {
    "Graph": ("çizge", "Karakterler düğüm, ilişkiler kenar. İki kişi arasındaki en kısa yolu BFS bulur.",
              ["İlişki küresi ve yol bulma", "Gizem panosundaki ipuçları", "Oyunlarda ezeli düşman kenarı"]),
    "Dictionary": ("sözlük", "Anahtarı bilince kaydı aramadan bulursun: ortalama O(1).",
                   ["Bütün karakter kayıtları ve arama", "Puanlar ve kişisel notlar", "Savunma oyununda (şerit, kare)"]),
    "Stack": ("yığın", "Son giren ilk çıkar. 'Geri' ve 'geri al' hep böyle çalışır.",
              ["Karakter dosyalarında Geri", "Kapanan araştırmayı geri açma", "Okuyucuda atlanan sayfa"]),
    "Queue": ("kuyruk", "İlk giren ilk çıkar. Sırası gelen baştan alınır.",
              ["Araştırma sırası ve okuma listesi", "BFS'in bekleyen düğümleri", "Oyundaki kart desteleri ve dalgalar"]),
}

TEXTS = {
    "Graph": (
        "GRAPH (GRAF)\n\n"
        "Düğümler (vertex) ve onları bağlayan kenarlardan (edge) oluşur. ComicDetective'te her karakter bir "
        "DÜĞÜM, iki karakter arasındaki dostluk, düşmanlık, ortaklık, aile veya akıl hocalığı ilişkisi bir "
        "KENAR'dır.\n\n"
        "TEMSİL: Komşuluk listesi (adjacency list)\n"
        "  { 'batman': {'joker': {...}, 'robin': {...}}, 'joker': {'batman': {...}} }\n\n"
        "Graf yönsüzdür: kenar eklenince iki tarafa da yazılır.\n\n"
        "BFS (Genişlik Öncelikli Arama) ile iki karakter arasındaki EN KISA bağlantı yolu bulunur. BFS, "
        "ziyaret edilecek düğümleri kendi yazdığımız Queue sınıfında bekletir; katman katman ilerlediği "
        "için bulduğu ilk yol en kısa yoldur.\n\n"
        "OYUN SALONU — Ben Kimim?: İlişki soruları graftan gelir. 'Batman ile bağlantın var mı?' Batman'in "
        "KOMŞULARINA, 'Batman senin düşmanın mı?' KENARIN TÜRÜNE, 'en az 10 bağlantın var mı?' düğümün "
        "DERECESİNE bakar.\n\n"
        "OYUN SALONU — Şehir Savunması: Karakterlerde 'kahraman/kötü' alanı yoktur; taraf takımdan ve graftan "
        "çıkarılır (bir kahraman takımı üyesinin DÜŞMANI kötüdür). Kadro gelecek kötülerin ezeli düşmanlarından "
        "seçilir; 'düşman' kenarı varsa kahraman 2 kat hasar verir.\n\n"
        "Kod:  app/data_structures/graph.py  →  RelationshipGraph\n"
        "Kullanım:  app/ui/pages/relationship_map.py\n\n"
        "add_node / add_edge / has_edge : O(1)\nneighbors : O(derece)\nfind_path (BFS) : O(V + E)"),
    "Dictionary": (
        "DICTIONARY (SÖZLÜK / HASH TABLE)\n\n"
        "Anahtar → değer çiftlerini saklar. Anahtar bir hash fonksiyonundan geçirilerek değerin yeri "
        "doğrudan hesaplanır; bu yüzden arama, ekleme ve silme ortalama O(1)'dir.\n\n"
        "CharacterDictionary üç sözlük kullanır:\n"
        "  1) Ana sözlük      : ID → karakter kaydı\n"
        "  2) İsim indeksi    : sade isim → ID  (isimle O(1) arama, aynı isim engeli)\n"
        "  3) Evren indeksi   : evren → ID kümesi (filtre ve istatistik)\n\n"
        "Liste kullansaydık 'batman' kaydını bulmak için bütün listeyi gezmek gerekirdi: O(n).\n\n"
        "Kod:  app/data_structures/character_dictionary.py  →  CharacterDictionary\n"
        "Kullanım:  app/ui/pages/comicverse.py ve bütün sayfalar\n\n"
        "AYRICA — Koleksiyonum (Python'un hazır dict yapısı):\n"
        "  puanlar : { 'civil-war-1': 5, 'flashpoint-1': 3 }   → çizgi romanın puanı O(1)\n"
        "  notlar  : { 'character:batman': {...}, 'comic:civil-war-1': {...} }\n"
        "Anahtardaki 'tür:' öneki sayesinde karakter ve çizgi roman notları aynı sözlükte çakışmaz.\n"
        "Kod:  app/core/data_manager.py  →  rating / set_rating / personal_note / set_personal_note\n\n"
        "OYUN SALONU — Ben Kimim? soru kataloğu (ters dizin):\n"
        "  { 'evren:DC': {'batman', 'joker', ...}, 'takim:X-Men': {'wolverine', ...}, ... }\n"
        "Her sorunun cevabı EVET olan karakterler oyun başında bir kez hesaplanır. Soru sorulunca adaylar tek "
        "adımda süzülür: EVET → adaylar ∩ küme, HAYIR → adaylar − küme.\n"
        "Kod:  app/core/who_am_i.py  →  build_questions / WhoAmIGame.ask\n\n"
        "OYUN SALONU — Şehir Savunması savaş alanı:\n"
        "  { (2, 1): {'id': 'batman', 'hp': 267, ...}, (0, 0): {...} }   → (şerit, kare) → kahraman\n"
        "Tıklanan karenin dolu olup olmadığı O(1) bulunur. Roller de bir sözlüktür:\n"
        "  { 'nisanci': {'hp': 0.8, 'every': 1.4, 'super': 'Yaylım Ateşi', ...}, 'muhafiz': {...} }\n"
        "Kod:  app/core/city_defense.py  →  CityDefenseGame.grid / HERO_ROLES / VILLAIN_KINDS"),
    "Stack": (
        "STACK (YIĞIN) — LIFO\n\n"
        "Son giren ilk çıkar. Üst üste konmuş tabaklar gibi: sadece en üstteki alınabilir.\n\n"
        "Bir karakterin dosyasındayken ilişkili başka bir karaktere geçtiğinizde, ekrandaki "
        "karakter yığına PUSH edilir. 'Geri' butonu (veya Alt + Sol Ok) POP yaparak en son bakılan "
        "karaktere döner.\n\n"
        "  Batman → Joker → Harley Quinn  gezintisinde yığın:\n"
        "     üst: Joker\n     alt: Batman\n"
        "  Geri → POP → Joker gösterilir.\n\n"
        "Python listesinin sonu yığının üstüdür: append / pop  O(1).\n"
        "Gezinme yığınının kapasitesi 50'dir; dolunca en eski kayıt atılır.\n\n"
        "İKİNCİ KULLANIM — Tamamlanan araştırma dosyaları:\n"
        "Gizem panosunda 'Dosyayı kapat' dosyayı kilitler ve yığına PUSH eder. 'Geri aç' POP yapar: "
        "yalnızca EN SON kapatılan dosya yeniden açılabilir (geri al mantığı). Bu yığın "
        "user.json'da saklanır, program kapanınca kaybolmaz.\n"
        "Bir dosya silinince yığının ortasından çıkarılması gerekir: üstteki elemanlar yardımcı bir yığına "
        "aktarılır (pop/push), dosya atılır, sonra geri konur — sıra bozulmaz.\n\n"
        "OKUYUCUDA SAYFA GEÇMİŞİ: Sayfa numarası yazarak, kaydırıcıyla veya Home/End ile bir sayfaya ATLAYINCA "
        "bulunduğunuz sayfa yığına PUSH edilir. Sol üstteki 'Geri: sayfa N' düğmesi (veya Backspace) POP yapar ve "
        "atlamadan önceki sayfaya döner; düğmedeki sayfa numarası PEEK ile okunur. Ok tuşlarıyla tek tek sayfa "
        "çevirmek atlama sayılmaz.\n\n"
        "ÜÇÜNCÜ KULLANIM — Oyun Salonu (Kahraman Kartları):\n"
        "Her elde açılan iki kart ortadaki yığına PUSH edilir. Berabere biten elde kartlar yığında birikir; "
        "eli kazanan yığını üstten POP ederek alır. 'Son Eller' listesi de kapasiteli bir yığındır (en yeni el "
        "üstte).\n\n"
        "OYUN SALONU — Ben Kimim?: Sorulan her soru, aday listesinin o anki kopyasıyla yığına PUSH edilir "
        "(ekranda en yeni soru üstte). 'Geri Al' POP yapar ve adayları o sorudan önceki haline döndürür.\n\n"
        "OYUN SALONU — Şehir Savunması: Her kahraman yerleştirmesi yığına PUSH edilir. 'Geri Al' POP yapar: en son "
        "yerleştirilen kahraman kalkar, enerjinin yarısı geri döner.\n\n"
        "GİZLİ SAYFA — Pencere teması: Odadaki bozuk televizyon açılınca geçerli tema yığına PUSH edilir "
        "ve pencere başka bir temaya geçer; sayfadan çıkınca POP edilen tema geri yüklenir.\n\n"
        "Kod:  app/data_structures/stack.py  →  Stack\n"
        "Kullanım:  app/ui/pages/comicverse.py  →  open_related_character() / go_back()\n"
        "           app/core/data_manager.py  →  complete_investigation() / reopen_last_completed()"),
    "Queue": (
        "QUEUE (KUYRUK) — FIFO\n\n"
        "İlk giren ilk çıkar. Bir gişe sırası gibi: yeni gelen sona eklenir, sıradaki baştan alınır.\n\n"
        "Araştırmak istediğiniz karakterleri ve olayları 'Sıraya ekle' ile kuyruğa eklersiniz "
        "(ENQUEUE). Gizem panosunda 'Sıradakini araştır' dediğinizde İLK EKLENEN kayıt çıkarılır "
        "(DEQUEUE) ve onun araştırma dosyası açılır. Kuyruk data/db/user.json içinde kalıcıdır.\n\n"
        "Silinen bir karakter kuyruktan çıkarılırken de yalnızca kuyruk işlemleri kullanılır: bütün "
        "elemanlar bir tur dequeue edilip, silinen hariç tekrar enqueue edilir.\n\n"
        "Bağlı liste (linked list) ile yazıldı: her düğüm bir değer ve sonraki düğümün adresini tutar. "
        "Baş (front) ve son (rear) işaretçileri sayesinde enqueue ve dequeue O(1)'dir. (Python listesinde "
        "pop(0) O(n) olurdu.)\n\n"
        "Ayrıca Graph'taki BFS algoritması da bu Queue sınıfını kullanır.\n\n"
        "OKUMA SIRASI: Bir çizgi roman 'Okunacak' işaretlenince okuma sırasının sonuna eklenir (ENQUEUE). Okumaya "
        "başlanınca sıradan çıkar: baştaysa DEQUEUE, ortadaysa kuyruk bir tur döndürülür. Okuyucuda son sayfaya "
        "gelince sıradaki çizgi roman 'Sıradaki: …' düğmesiyle önerilir. Sıra user.json'da kalıcıdır.\n\n"
        "OYUN SALONU — Kahraman Kartları: Her oyuncunun destesi bir kuyruktur. Oynanan kart destenin ÖNÜNDEN "
        "çekilir (dequeue), kazanılan kartlar destenin SONUNA eklenir (enqueue): gerçek bir kart destesi gibi.\n\n"
        "OYUN SALONU — Ben Kimim?: 5 gizli kart bir kuyruktadır; sıradaki kart öndedir (peek). Bilinen kart "
        "çıkar (dequeue). 'Pas' kartı sona gönderir (dequeue + enqueue); sırası gelince yeniden sorulur.\n\n"
        "OYUN SALONU — Şehir Savunması: Gelecek kötüler çıkış zamanına göre bir kuyruktadır; zamanı gelen baştan "
        "çıkar (dequeue) ve şeridine girer. 5 şeridin her biri de bir kuyruktur: kötüler birbirini geçemez, yeni "
        "gelen (Lider'in çağırdığı yardakçılar da) sona eklenir (enqueue), kahraman kuyruğu BAŞTAN gezip önündeki "
        "ilk kötüye vurur, şehre ulaşan baştan çıkar (dequeue). Aynı anda birkaç kötü yenilirse kuyruk bir tur "
        "döndürülür: sıra bozulmadan yenilenler çıkar.\n\n"
        "GİZLİ SAYFA — Intro videoları: data/doom_intro klasöründeki videolar dosya adı sırasıyla kuyruğa "
        "eklenir (enqueue); biri bitince sıradaki baştan çıkarılıp (dequeue) oynatılır.\n\n"
        "Kod:  app/data_structures/queue.py  →  Queue\n"
        "Kullanım:  app/core/data_manager.py  →  enqueue_research() / dequeue_research() /\n"
        "           investigate_next_in_queue()"),
}


class DataStructuresPage(ScenePage):
    TITLE = "Veri Yapıları"
    SUBTITLE = "Dört veri yapısı: ders notu ve gerçek veriyle canlı gösterim"
    PALETTE = "tahta"
    BUCKETS = 12                                 # Sözlük çizimindeki kova sayısı

    def __init__(self, master, app):
        super().__init__(master, app)
        self.sandbox_stack, self.sandbox_queue = Stack(), Queue()      # Deneme alanı (uygulama verisine dokunmaz)
        self.sandbox_counter = 0
        self.topic, self.note_page = None, 0
        self.bfs_start, self.steps, self.step, self._play_job, self._falling = "", [], 0, None, None
        self.lookup = None                       # Sözlükte son aranan: {"call", "key", "record", "us", "name"}
        self.logs = {"Stack": "", "Queue": ""}
        self.boards = {}                         # [VERİ YAPISI: DICTIONARY] tahtanın boyu -> genel bakışın hazır resmi
        self.view = SceneView(self, app, "data_structures", self._compose, app.go_room)
        self.character_menu = option_menu(self.view, ["—"], self._menu_changed, width=210, height=32)
        self.entry = Slip(self.view, bg="#12291F", fg="#F6F3E2")
        self.entry.bind("<Return>", lambda _e: self._enter())
        self.show_view(self.view)

    # ---- Gezinme
    def on_show(self, tab=None, **kwargs):
        if tab:
            self.open(tab)
        elif self.view.w and self.topic:
            self.view.redraw()                   # Gerçek yığın ve kuyruk başka sayfalarda değişmiş olabilir

    def on_hide(self):
        self._stop()

    def open(self, topic):
        """Bir yapıyı açar; None: dört çizimli genel tahta."""
        self._stop()
        self.topic = topic if topic in NAMES else None
        self.note_page = 0
        self.view.back_text = "Tahtayı sil" if self.topic else "Odaya dön"
        self.view.back = (lambda: self.open(None)) if self.topic else self.app.go_room
        names = [c["name"] for c in self.data.characters.all()]
        self.character_menu.configure(values=names)
        if self.character_menu.get() not in names and names:
            self.character_menu.set("Batman" if "Batman" in names else names[0])
        self.entry.delete(0, "end")
        if self.topic == "Graph":
            self._restart()
        if self.view.w:
            self.view.redraw()

    def escape(self):
        if self.topic:
            self.open(None)
            return True
        return False

    def _stop(self):
        if self._play_job:
            self.after_cancel(self._play_job)
            self._play_job = None
        if self._falling:
            self._falling.cancel()
            self._falling = None

    def destroy(self):
        self._stop()
        super().destroy()

    # =================================================================
    # ÇİZİM
    # =================================================================
    def _compose(self, view):
        points = view.surface("board") or [(0, 0), (view.w, view.h)]
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        s = view.s
        self.box = (max(min(xs), 0) + 30 * s, max(min(ys), 0) + 20 * s, min(max(xs), view.w) - 26 * s, min(max(ys), view.h) - 18 * s)
        if self.topic is None:
            self._overview(view)
        else:
            self._topic(view)

    def _overview(self, view):
        s, (x0, y0, x1, y1) = view.s, self.box
        top, gap = y0 + 62 * s, 22 * s
        cw, ch = (x1 - x0 - gap) / 2, (y1 - top - gap) / 2
        places = {name: (x0 + (i % 2) * (cw + gap), top + (i // 2) * (ch + gap)) for i, name in enumerate(NAMES)}
        for name, (x, y) in places.items():
            view.link((x, y, x + cw, y + ch), lambda n=name: self.open(n), color="#%02X%02X%02X" % COLORS[name])
        key = (view.w, view.h, s)
        board = self.boards.get(key)
        if board is None:                            # yazılar ve çizimler hep aynıdır: pencere boyu başına bir kez çizilir
            board = self._draw_overview(view, places, cw, ch, gap)
            self.boards.clear()
            self.boards[key] = board
        view.base = board

    def _draw_overview(self, view, corners, cw, ch, gap):
        s, (x0, y0, x1, y1) = view.s, self.box
        chalk, top = Chalk((view.w, view.h), s), y0 + 62 * s
        chalk.text((x0 + x1) / 2, y0, "Bu ofisi dört veri yapısı ayakta tutuyor", 30, WHITE, "ma")
        for name, (x, y) in corners.items():
            turkish, why, places = OVERVIEW[name]
            color = COLORS[name]
            pic = min(cw * .40, ch * 1.05)
            getattr(self, f"_sketch_{name.lower()}")(chalk, x + pic / 2 + 10 * s, y + ch / 2, pic * .42, color)
            tx, tw = x + pic + 30 * s, cw - pic - 42 * s
            y += ch * .10
            width = chalk.text(tx, y + 14 * s, name, 32, color)
            chalk.text(tx + width + 10 * s, y + 28 * s, turkish, 18, DIM)
            ty = chalk.paragraph(tx, y + 64 * s, why, 18, tw, WHITE, 4) + 10 * s
            for place in places:
                if ty + 22 * s > y + ch * .90:
                    break
                chalk.circle(tx + 5 * s, ty + 12 * s, 2.6 * s, color, 2, 220)
                chalk.text(tx + 18 * s, ty, place, 17, SOFT, width=tw - 18 * s)
                ty += 27 * s
        chalk.line([((x0 + x1) / 2, top + 6 * s), ((x0 + x1) / 2, y1 - 6 * s)], DIM, 1.6, 120)
        chalk.line([(x0 + 10 * s, top + ch + gap / 2), (x1 - 10 * s, top + ch + gap / 2)], DIM, 1.6, 120)
        return chalk.commit(view.base)

    # ---- Genel bakıştaki dört küçük çizim (cx, cy: orta, r: yarıçap)
    @staticmethod
    def _sketch_graph(chalk, cx, cy, r, color):
        nodes = [(0, -.82), (.86, -.22), (.56, .80), (-.56, .80), (-.86, -.22), (.05, .10)]
        points = [(cx + x * r, cy + y * r) for x, y in nodes]
        for a, b in ((0, 1), (1, 2), (2, 3), (3, 4), (4, 0), (5, 0), (5, 2), (5, 4)):
            chalk.line([points[a], points[b]], WHITE, 2)
        chalk.line([points[4], points[0], points[1]], color, 5)
        for i, (x, y) in enumerate(points):
            chalk.circle(x, y, r * .15, color if i in (4, 0, 1) else WHITE, 2.6, 60)

    @staticmethod
    def _sketch_dictionary(chalk, cx, cy, r, color):
        for i, (key, value) in enumerate((("batman", "Bruce Wayne"), ("joker", "?"), ("storm", "Ororo Munroe"))):
            y = cy + (i - 1) * r * .62
            chalk.rect(cx - r, y - r * .22, cx - r * .22, y + r * .22, color, 2.6)
            chalk.text(cx - r * .61, y, key, r * .19 / chalk.s, color, "mm")
            chalk.arrow(cx - r * .16, y, cx + r * .12, y, WHITE, 2.4)
            chalk.text(cx + r * .18, y, value, r * .17 / chalk.s, WHITE, "lm")

    @staticmethod
    def _sketch_stack(chalk, cx, cy, r, color):
        for i in range(4):
            y = cy + r * (.74 - i * .36)
            chalk.rect(cx - r * .62, y - r * .15, cx + r * .62, y + r * .15, color if i == 3 else WHITE, 2.8, 46 if i == 3 else 0)
        chalk.arrow(cx - r * .30, cy - r * .96, cx - r * .30, cy - r * .60, WHITE, 2.6)
        chalk.text(cx - r * .40, cy - r * .82, "push", r * .18 / chalk.s, WHITE, "rm")
        chalk.arrow(cx + r * .30, cy - r * .60, cx + r * .30, cy - r * .96, color, 2.6)
        chalk.text(cx + r * .40, cy - r * .82, "pop", r * .18 / chalk.s, color, "lm")

    @staticmethod
    def _sketch_queue(chalk, cx, cy, r, color):
        for i in range(4):
            x, pen = cx + (i - 1.5) * r * .52, color if i == 0 else WHITE
            chalk.circle(x, cy - r * .16, r * .13, pen, 2.8, 60 if i == 0 else 0)
            chalk.line([(x - r * .17, cy + r * .38), (x - r * .13, cy + r * .06), (x + r * .13, cy + r * .06), (x + r * .17, cy + r * .38)], pen, 2.6)
        chalk.line([(cx - r * 1.04, cy + r * .46), (cx + r * 1.02, cy + r * .46)], WHITE, 2.4)
        chalk.arrow(cx - r * .62, cy - r * .56, cx - r * 1.02, cy - r * .56, color, 2.8)
        chalk.text(cx - r * .56, cy - r * .56, "dequeue", r * .18 / chalk.s, color, "lm")
        chalk.arrow(cx + r * .96, cy + r * .72, cx + r * .58, cy + r * .72, WHITE, 2.4)
        chalk.text(cx + r * .52, cy + r * .72, "enqueue", r * .18 / chalk.s, WHITE, "rm")

    # ---- Bir yapının tahtası
    def _topic(self, view):
        s, (x0, y0, x1, y1) = view.s, self.box
        chalk, color = Chalk((view.w, view.h), s), COLORS[self.topic]
        middle = x0 + (x1 - x0) * .37
        # Üstte diğer yapılara geçiş
        x = x1
        for name in reversed(NAMES):
            width = chalk.text(x, y0, name, 22, COLORS[name] if name == self.topic else DIM, "ra")
            if name == self.topic:
                chalk.line([(x - width, y0 + 33 * s), (x, y0 + 31 * s)], color, 3)
            else:
                view.link((x - width - 8 * s, y0 - 2 * s, x + 8 * s, y0 + 34 * s), lambda n=name: self.open(n), color="#F6F3E2")
            x -= width + 30 * s
        # Ders notu
        _title, _, body = TEXTS[self.topic].partition("\n\n")
        chalk.text(x0, y0 + 42 * s, f"{self.topic}, yani {OVERVIEW[self.topic][0]}", 28, color)
        pages = self._note_pages(body, middle - x0 - 18 * s, y1 - y0 - 134 * s, s)
        self.note_page = min(self.note_page, len(pages) - 1)
        y = y0 + 88 * s
        for row, strong in pages[self.note_page]:
            if row:
                chalk.text(x0, y, row, 16, YELLOW if strong else (228, 232, 218))
            y += 23 * s if row else 12 * s
        if len(pages) > 1:
            by = y1 - 26 * s
            chalk.text(x0, by, f"not {self.note_page + 1} / {len(pages)}", 16, DIM)
            for text, step, bx in (("önceki", -1, x0 + 110 * s), ("sonraki", 1, x0 + 190 * s)):
                if 0 <= self.note_page + step < len(pages):
                    width = chalk.text(bx, by, text, 17, WHITE)
                    view.link((bx - 6 * s, by - 2 * s, bx + width + 6 * s, by + 26 * s), lambda d=step: self._turn_note(d), color="#FAD65C")
        chalk.line([(middle, y0 + 52 * s), (middle, y1 - 4 * s)], DIM, 1.6, 120)
        chalk.commit(view.base)
        self.area = (middle + 24 * s, y0 + 52 * s, x1, y1)
        getattr(self, f"_demo_{self.topic.lower()}")(view)

    def _turn_note(self, step):
        self.note_page += step
        self.view.redraw()

    @staticmethod
    def _note_pages(body, width, height, s):
        """Notu satırlara ve tahtaya sığan sayfalara böler: [[(satır, başlık mı), ...], ...]"""
        face, pages, page, used = print_art.font("balon", 16 * s), [], [], 0
        for block in body.split("\n\n"):
            rows = []
            for part in block.split("\n"):
                head = part.split(":")[0].split("—")[0].strip()
                strong = len(head) > 3 and head == head.upper() and any(c.isalpha() for c in head)
                for row in print_art.wrap(part.strip().translate(SIGNS), face, width) or [""]:
                    rows.append((row, strong))
                    strong = False
            need = len(rows) * 23 * s
            if used and need > height - used and need <= height:      # paragraf bölünmesin: sonraki sayfaya
                pages.append(page)
                page, used = [], 0
            for row in rows:
                if used + 23 * s > height:
                    pages.append(page)
                    page, used = [], 0
                page.append(row)
                used += 23 * s
            page.append(("", False))
            used += 12 * s
        return pages + [page]

    # ---- Ortak: düğme ve tahta bölgesi
    def _buttons(self, x, y, entries, size=14):
        """Yan yana düğmeler. entries: [(yazı, komut, tür)]. Bittiği x'i döndürür."""
        for text, command, kind in entries:
            width, _h = self.view.label_button(x, y, text, command, kind, size)
            x += width + 8 * self.view.s
        return x

    def _region(self, name, x, y, chalk):
        """Değişen bir bölgeyi yerine koyar (tahtanın kalanı yeniden çizilmez)."""
        view, x, y = self.view, int(x), int(y)
        picture = chalk.commit(view.base.crop((x, y, x + chalk.w, y + chalk.h)))      # boş tahta parçası + tebeşir
        photo = view.photos.get(name)
        if photo is not None:
            photo.paste(picture)
        else:
            view.create_image(x, y, anchor="nw", image=view.photo(name, picture), tags=name)

    def _field(self, x, y, width, hint):
        """Yazı alanı: tebeşirle çerçevelenmiş koyu kutu."""
        view, s = self.view, self.view.s
        view.create_rectangle(x, y, x + width, y + 32 * s, fill="#12291F", outline="#CFCDB8", width=max(1, int(2 * s)))
        self.entry.configure(font=canvas_font(view, 15))
        self.entry.hint(hint)
        view.window("giris", self.entry, x + 10 * s, y + 4 * s, width - 20 * s, 24 * s)

    def _enter(self):
        command = {"Dictionary": lambda: self._dict_lookup("id"), "Stack": self._stack_push, "Queue": self._queue_enqueue}.get(self.topic)
        if command:
            command()

    def _menu_changed(self, _name):
        if self.topic == "Graph":
            self._restart()
            self._paint_graph()

    # =================================================================
    # GRAPH: BFS ADIM ADIM
    # =================================================================
    def _restart(self):
        """[VERİ YAPISI: GRAPH + QUEUE] BFS'i baştan sona yürütür ve her adımı kaydeder:
        (çıkarılan düğüm, kuyruğa yeni girenler, kuyruğun o anki içi)."""
        self._stop()
        character = self.data.characters.get_by_name(self.character_menu.get())
        self.step, self.steps, self.parents, self.levels, self.spots = 0, [], {}, {}, {}
        if not character:
            return
        self.bfs_start, graph, queue = character["id"], self.data.graph, Queue()
        self.parents, self.levels = {self.bfs_start: None}, {self.bfs_start: 0}
        queue.enqueue(self.bfs_start)
        while not queue.is_empty():
            current, new = queue.dequeue(), []
            for other, _edge in graph.neighbors(current):
                if other not in self.levels:
                    self.levels[other], self.parents[other] = self.levels[current] + 1, current
                    queue.enqueue(other)
                    new.append(other)
            self.steps.append((current, new, queue.to_list()))
        self._place_nodes()

    def _place_nodes(self):
        """Her seviye bir halka; çocuklar, anne düğümlerinin yönünde dizilir (çizgiler az kesişsin)."""
        self.spots = {self.bfs_start: (0.0, 0.0)}
        depth, angle = max(self.levels.values()) or 1, {self.bfs_start: -math.pi / 2}
        for level in range(1, depth + 1):
            ring = [n for n, at in self.levels.items() if at == level]
            ring.sort(key=lambda n: angle[self.parents[n]])
            first = angle[self.parents[ring[0]]]
            for i, node in enumerate(ring):
                angle[node] = first + 2 * math.pi * i / len(ring)
                reach = math.sqrt(level / depth)                   # iç halka da geniş olsun: en çok ad orada
                self.spots[node] = (math.cos(angle[node]) * reach, math.sin(angle[node]) * reach)

    def _demo_graph(self, view):
        s, (x0, y0, _x1, _y1) = view.s, self.area
        view.window("menu", self.character_menu, x0, y0, 210 * s, 32 * s)
        self._buttons(x0 + 222 * s, y0, [("Oynat", self._play, "red"), ("Bir adım", lambda: (self._stop(), self._advance()), "yellow"),
                                         ("Baştan", lambda: (self._restart(), self._paint_graph()), "white")])
        self._paint_graph()

    def _paint_graph(self):
        s, (x0, y0, x1, y1) = self.view.s, self.area
        top = y0 + 42 * s
        chalk = Chalk((x1 - x0, y1 - top), s)
        w, h = chalk.w, chalk.h
        name, graph = self.data.character_name, self.data.graph
        done = self.steps[:self.step]
        visited = {self.bfs_start} | {n for _c, new, _q in done for n in new}
        current, new, waiting = done[-1] if done else (None, [], [self.bfs_start])
        # Çizge
        strip = 150 * s
        rx, ry = w / 2 - 70 * s, (h - strip) / 2 - 16 * s
        cx, cy = w / 2, (h - strip) / 2
        at = {n: (cx + x * rx, cy + y * ry) for n, (x, y) in self.spots.items()}
        for node, (x, y) in at.items():
            if node not in visited:
                chalk.circle(x, y, 2.4 * s, DIM, 1.4)
        for node in visited:
            parent = self.parents.get(node)
            if parent:
                fresh = node in new
                chalk.line([at[parent], at[node]], PINK if fresh else WHITE, 3 if fresh else 1.3, 235 if fresh else 110, .4)
        for node in visited:
            x, y = at[node]
            hot = node == current
            color = YELLOW if hot else PINK if node in new else BLUE if node in waiting else WHITE
            chalk.circle(x, y, (8 if hot or node == self.bfs_start else 5) * s, color, 2.4, 90)
        for i, node in enumerate([n for n in dict.fromkeys([self.bfs_start, current, *new]) if n]):
            x, y = at[node]
            side = x - cx
            color = YELLOW if node == current else PINK if node in new else WHITE
            if abs(side) < 60 * s:               # üstte / altta: yazı düğümün üstünde ya da altında
                gap = (9 + 17 * (i % 3)) * s if len(new) > 12 else 9 * s       # sık dizilmişlerse kademeli
                chalk.text(x, y + (gap if y >= cy else -gap), name(node), 14, color, "ma" if y >= cy else "md")
            else:
                chalk.text(x + (11 if side > 0 else -11) * s, y, name(node), 14, color, "lm" if side > 0 and x < w - 90 * s else "rm" if side < 0 and x > 90 * s else "md")
        # Kuyruk şeridi
        qy = h - strip + 18 * s
        if not self.steps:
            caption = "Bu karakter grafta yok."
        elif not done:
            caption = f"{name(self.bfs_start)} kuyruğa girdi. 'Bir adım' ile ilk düğümü çıkar."
        elif self.step >= len(self.steps):
            lonely = len(self.data.characters) - len(self.steps)
            caption = f"Kuyruk boşaldı, {len(self.steps)} karaktere ulaşıldı" + (f", {lonely} karaktere yol yok." if lonely else ". Herkes birbirine bağlı.")
        else:
            caption = f"dequeue() → {name(current)} (seviye {self.levels[current]}), kuyruğa {len(new)} yeni komşu girdi"
        chalk.text(0, qy - 14 * s, caption, 17, YELLOW, width=w)
        by, x = qy + 18 * s, 60 * s
        chalk.text(0, by + 8 * s, "kuyruk", 15, DIM)
        if not waiting:
            chalk.text(x, by + 8 * s, "boş", 15, DIM)
        face = print_art.font("balon", 15 * s)
        for i, node in enumerate(waiting):
            width = face.getlength(name(node)) + 16 * s
            if x + width > w - 70 * s:
                chalk.text(x + 4 * s, by + 8 * s, f"+{len(waiting) - i} kişi", 15, DIM)
                break
            fresh = node in new
            chalk.rect(x, by + 4 * s, x + width, by + 34 * s, PINK if fresh else BLUE, 2.4, 40 if i == 0 else 0)
            chalk.text(x + width / 2, by + 19 * s, name(node), 15, PINK if fresh else WHITE, "mm")
            x += width + 7 * s
        # Komşuluk listesi ve sayılar
        focus = current or self.bfs_start
        links = ", ".join(f"{name(o)}: {config.relation_label(e['type']).lower()}" for o, e in graph.neighbors(focus))
        chalk.text(0, by + 48 * s, f"{focus}: {{ {links} }}", 15, WHITE, width=w)
        n, e = graph.node_count(), graph.edge_count()
        chalk.text(0, by + 76 * s, f"{n} düğüm, {e} kenar, düğüm başına ortalama {2 * e / max(1, n):.1f} bağlantı. Adım {self.step} / {len(self.steps)}", 15, DIM, width=w)
        self._region("graf", x0, top, chalk)

    def _advance(self):
        if self.step < len(self.steps):
            self.step += 1
            self._paint_graph()
            return True
        return False

    def _play(self):
        """Kalan adımları kendiliğinden yürütür (baştakiler yavaş, sonrakiler hızlı)."""
        self._stop()
        if self.step >= len(self.steps):
            self.step = 0
        if not animation.enabled(self.app):
            self.step = len(self.steps)
            self._paint_graph()
            return

        def tick():
            self._play_job = None
            if self.topic == "Graph" and self._advance():
                self._play_job = self.after(900 if self.step < 3 else 420 if self.step < 8 else 160, tick)
        tick()

    # =================================================================
    # DICTIONARY: KOVALAR
    # =================================================================
    def _bucket(self, key):
        """Gösterim için basit bir hash: harflerin kodları karıştırılır, kova sayısına bölümünden kalan alınır."""
        value = 0
        for letter in key:
            value = (value * 31 + ord(letter)) % 1_000_003
        return value, value % self.BUCKETS

    def _demo_dictionary(self, view):
        s, (x0, y0, _x1, _y1) = view.s, self.area
        self._field(x0, y0, 230 * s, "batman ya da Harley Quinn")
        self._buttons(x0 + 242 * s, y0, [("get(id)", lambda: self._dict_lookup("id"), "red"),
                                         ("get_by_name(isim)", lambda: self._dict_lookup("name"), "yellow")])
        self._paint_dictionary()

    def _paint_dictionary(self):
        s, (x0, y0, x1, y1) = self.view.s, self.area
        top = y0 + 44 * s
        chalk = Chalk((x1 - x0, y1 - top), s)
        w, h, found = chalk.w, chalk.h, self.lookup
        record = found["record"] if found else None
        hit = self._bucket(found["key"])[1] if found and found["key"] else None
        left = w * .56
        step = (h - 56 * s) / self.BUCKETS
        shelves = {}                             # [VERİ YAPISI: DICTIONARY] kova -> oraya düşen anahtarlar
        for key in self.data.characters.ids():
            shelves.setdefault(self._bucket(key)[1], []).append(key)
        size = min(15, step / s * .52)
        face = print_art.font("balon", size * s)
        for i in range(self.BUCKETS):
            y, hot = i * step, i == hit
            color = YELLOW if hot else WHITE
            chalk.rect(1, y + 2 * s, 34 * s, y + step - 3 * s, color, 2.4, 60 if hot else 0)
            chalk.text(17 * s, y + step / 2, i, 15, color, "mm")
            x = 46 * s
            keys = sorted(shelves.get(i, []), key=lambda k: not (found and k == found["key"]))
            for n, key in enumerate(keys):
                match = bool(found) and key == found["key"]
                label = key + ("," if n < len(keys) - 1 else "")
                width = face.getlength(label)
                if x + width > left - 14 * s:
                    chalk.text(x, y + step / 2, "…", size, DIM, "lm")
                    break
                chalk.text(x, y + step / 2, label, size, YELLOW if match else SOFT, "lm")
                if match:
                    chalk.line([(x - 2 * s, y + step / 2 + size * s * .62), (x + width, y + step / 2 + size * s * .55)], YELLOW, 2.6)
                x += width + 7 * s
        # Sağda: aramanın hesabı ve bulunan kayıt
        x, y, tw = left + 18 * s, 2 * s, w - left - 18 * s
        chalk.line([(left, 4 * s), (left, h - 60 * s)], DIM, 1.4, 110)
        if not found:
            chalk.paragraph(x, y, "Bir anahtar yaz. Hash fonksiyonu onu doğrudan bir kovaya götürür, bütün listeyi gezmek gerekmez.", 17, tw, WHITE)
        else:
            y = chalk.paragraph(x, y, found["call"], 16, tw, PINK) + 4 * s
            if found["name"]:
                y = chalk.paragraph(x, y, f"isim indeksi: {found['name']} → {found['key'] or 'yok'}", 15, tw, BLUE) + 2 * s
            if found["key"]:
                value, bucket = self._bucket(found["key"])
                y = chalk.paragraph(x, y, f"hash = {value}, {value} mod {self.BUCKETS} = {bucket}", 15, tw, WHITE) + 2 * s
                y = chalk.paragraph(x, y, f"{bucket}. kovaya bak", 15, tw, YELLOW) + 8 * s
            if record:
                for label, field in (("ad", "name"), ("gerçek adı", "real_name"), ("evren", "universe"), ("takım", "team"), ("ilk çıkışı", "first_appearance")):
                    if record.get(field) and y < h - 110 * s:
                        chalk.text(x, y, label, 14, DIM)
                        y = chalk.paragraph(x + 78 * s, y, str(record[field]), 15, tw - 78 * s, WHITE, 2) + 2 * s
            else:
                y = chalk.paragraph(x, y, "None: bu anahtar sözlükte yok.", 17, tw, PINK)
            chalk.text(x, min(y + 6 * s, h - 84 * s), f"süre: {found['us']:.1f} mikrosaniye", 15, GREEN)
        counts = self.data.characters.count_by_universe()
        text = f"{len(self.data.characters)} kayıt. Evren indeksi: " + ", ".join(f"{u} {c}" for u, c in sorted(counts.items(), key=lambda i: -i[1]))
        chalk.text(0, h - 42 * s, text, 15, DIM, width=w)
        self._region("sozluk", x0, top, chalk)

    def _dict_lookup(self, mode):
        key = self.entry.get().strip() or "batman"
        started = time.perf_counter_ns()
        if mode == "id":
            record = self.data.characters.get(key)                  # [VERİ YAPISI: DICTIONARY] O(1)
        else:
            record = self.data.characters.get_by_name(key)          # İsim indeksi + ana sözlük: O(1)
        elapsed = (time.perf_counter_ns() - started) / 1000
        self.lookup = {"call": f'characters.get{"" if mode == "id" else "_by_name"}("{key}")', "us": elapsed, "record": record,
                       "key": record["id"] if record else (key if mode == "id" else ""), "name": key if mode == "name" else ""}
        if self.topic == "Dictionary" and self.view.w:
            self._paint_dictionary()

    # =================================================================
    # STACK: YIĞINLAR
    # =================================================================
    def _demo_stack(self, view):
        s, (x0, y0, x1, y1) = view.s, self.area
        third = (x1 - x0) / 3
        comicverse = self.app.pages.get("comicverse")
        current = getattr(comicverse, "current_id", None)
        names = [self.data.character_name(i) for i in self.data.navigation_stack.to_list()]
        titles = [i["title"] for i in reversed(self.data.history_list())]
        chalk = Chalk((third * 2 - 16 * s, y1 - y0), s)
        self._pile(chalk, 2, third - 24 * s, "Karakter gezintisi", f"Açık dosya: {self.data.character_name(current)}" if current else "Geri = pop()",
                   names, "Bir karakterin dosyasında ilişkili kişilere tıkla, yığın dolsun.")
        self._pile(chalk, third, third - 24 * s, "Kapanan dosyalar", "Geri aç = pop()", titles, "Bir araştırmayı tamamlayınca dosyası buraya konur.")
        chalk.commit(view.base, x0, y0)
        for i, (text, key) in enumerate((("Karakterlere git", "comicverse"), ("Panoya git", "investigation"))):
            view.label_button(x0 + i * third, y1 - 32 * s, text, lambda k=key: self.app.show_page(k), "white", 13)
        x = x0 + third * 2
        self._field(x, y0 + 64 * s, x1 - x, "Bir şey yaz")
        self._buttons(x, y0 + 104 * s, [("push", self._stack_push, "red"), ("pop", self._stack_pop, "yellow"),
                                        ("peek", self._stack_peek, "white"), ("sil", self._stack_clear, "white")], 12)
        self._paint_stack()

    def _pile(self, chalk, x, width, title, note, items, empty, bottom=None, lift=0.0):
        """Yığın: en son konan en üstte. lift: yeni konan kutunun havadaki yüksekliği (0: yerinde)."""
        s = chalk.s
        bottom = bottom or chalk.h - 62 * s
        if title:
            chalk.text(x, 0, title, 21, BLUE, width=width)
            chalk.text(x, 30 * s, note, 15, DIM, width=width)
        chalk.line([(x, bottom), (x + width, bottom)], WHITE, 3)
        if not items:
            chalk.paragraph(x, bottom - 70 * s, empty, 15, width, DIM, 3)
            return
        room = int((bottom - (70 if title else 8) * s) // (34 * s))
        hidden = max(0, len(items) - room)
        for i, item in enumerate(items[hidden:]):
            top = i == len(items) - hidden - 1
            y = bottom - (i + 1) * 34 * s - (lift * 60 * s if top else 0)
            chalk.rect(x + 4 * s, y + 3 * s, x + width - 4 * s, y + 31 * s, YELLOW if top else WHITE, 2.6, 46 if top else 0)
            chalk.text(x + 14 * s, y + 17 * s, item, 16, YELLOW if top else WHITE, "lm", width=width - (64 if top else 26) * s)
            if top:
                chalk.text(x + width - 12 * s, y + 17 * s, "üst", 14, YELLOW, "rm")
        if hidden:
            chalk.text(x + width, bottom + 4 * s, f"altta {hidden} tane daha", 14, DIM, "ra")

    def _paint_stack(self, lift=0.0):
        s, (x0, y0, x1, y1) = self.view.s, self.area
        x = x0 + (x1 - x0) * 2 / 3
        chalk = Chalk((x1 - x, y1 - y0 - 146 * s), s)
        self._pile(chalk, 0, chalk.w - 2, "", "", self.sandbox_stack.to_list(), "Deneme yığını boş. push ile bir şey koy.", chalk.h - 62 * s, lift)
        self._region("yigin", x, y0 + 146 * s, chalk)
        self._log("Stack", x, y0, x1 - x)

    def _log(self, topic, x, y, width):
        """Deneme alanının başlığı ve son işlemin sonucu."""
        view, s = self.view, self.view.s
        view.delete("kayit")
        view.create_text(x, y, anchor="nw", text="Kendin dene", fill="#93DDA0", font=canvas_font(view, 21, family="balloon"), tags="kayit")
        view.clipped(x, y + 44 * s, self.logs[topic] or "Uygulamanın verisine dokunmaz.", width, canvas_font(view, 15, family="balloon"),
                     "#FAD65C" if self.logs[topic] else "#A3B9AB", tags="kayit")

    def _sandbox(self, paint, falls=False):
        """Deneme alanını yeniden çizer. falls: yeni eleman yukarıdan ya da sağdan yerine gelir."""
        self._stop()                             # (önceki eleman daha yoldaysa: hepsi yerinde çizilir)
        if falls and animation.enabled(self.app) and self.view.w and self.view.winfo_viewable():
            self._falling = animation.tween(self.view, .22, lambda t: paint(1 - t), None, animation.ease_in_cubic)
        elif self.view.w:
            paint()

    def _value(self, kind):
        value = self.entry.get().strip()
        if not value:
            self.sandbox_counter += 1
            value = f"{kind} {self.sandbox_counter}"
        self.entry.delete(0, "end")
        return value

    def _stack_push(self):
        value = self._value("Karakter")
        self.sandbox_stack.push(value)                              # [VERİ YAPISI: STACK] PUSH
        self.logs["Stack"] = f"push('{value}'), boyut {self.sandbox_stack.size()}"
        self._sandbox(self._paint_stack, falls=True)

    def _stack_pop(self):
        if self.sandbox_stack.is_empty():
            self.logs["Stack"] = "pop(): yığın boş"
        else:
            self.logs["Stack"] = f"pop() → '{self.sandbox_stack.pop()}' (son giren)"      # [VERİ YAPISI: STACK] POP
        self._sandbox(self._paint_stack)

    def _stack_peek(self):
        top = self.sandbox_stack.peek()
        self.logs["Stack"] = f"peek() → {top!r}, yerinde duruyor" if top is not None else "peek() → None"
        self._sandbox(self._paint_stack)

    def _stack_clear(self):
        self.sandbox_stack.clear()
        self.logs["Stack"] = "clear()"
        self._sandbox(self._paint_stack)

    # =================================================================
    # QUEUE: SIRALAR
    # =================================================================
    def _demo_queue(self, view):
        s, (x0, y0, x1, y1) = view.s, self.area
        half = (y1 - y0) / 2
        chalk = Chalk((x1 - x0, half), s)
        chalk.text(0, 0, "Araştırma sırası (gerçek)", 21, GREEN)
        chalk.text(0, 30 * s, "Gizem panosu hep baştakini açar.", 15, DIM)
        chalk.line([(0, half - 8 * s), (chalk.w, half - 8 * s)], DIM, 1.4, 110)
        chalk.commit(view.base, x0, y0)
        view.window("menu", self.character_menu, x0, y0 + 62 * s, 200 * s, 32 * s)
        self._buttons(x0 + 210 * s, y0 + 62 * s, [("enqueue", self._real_enqueue, "red"), ("dequeue, dosyasını aç", self._real_dequeue, "yellow"),
                                                  ("boşalt", self._real_clear, "white")], 13)
        y = y0 + half + 72 * s
        self._field(x0, y, 200 * s, "Bir şey yaz")
        self._buttons(x0 + 210 * s, y, [("enqueue", self._queue_enqueue, "red"), ("dequeue", self._queue_dequeue, "yellow"), ("peek", self._queue_peek, "white")], 13)
        self._paint_real_queue()
        self._paint_queue()

    def _line_up(self, name, x, y, items, empty, slide=0.0):
        """Kuyruk: solda gişe, baştaki ona en yakın. Oklar bağlı listenin 'sonraki' adresleridir."""
        s, (x0, _y0, x1, _y1) = self.view.s, self.area
        chalk = Chalk((x1 - x0, 112 * s), s)
        w, mid = chalk.w, 46 * s
        chalk.rect(2, mid - 40 * s, 74 * s, mid + 44 * s, YELLOW, 2.6)
        chalk.text(37 * s, mid - 18 * s, "gişe", 17, YELLOW, "mm")
        chalk.rect(14 * s, mid + 2 * s, 60 * s, mid + 24 * s, YELLOW, 2)
        if not items:
            chalk.text(96 * s, mid, empty, 16, DIM, "lm", width=w - 100 * s)
        cell = 128 * s
        room = max(1, int((w - 96 * s - 40 * s) // cell))
        for i, item in enumerate(items[:room]):
            last = i == len(items) - 1
            bx = 96 * s + i * cell + (slide * cell if last else 0)
            color = YELLOW if i == 0 else WHITE
            chalk.rect(bx, mid - 22 * s, bx + cell - 28 * s, mid + 22 * s, color, 2.6, 46 if i == 0 else 0)
            chalk.text(bx + (cell - 28 * s) / 2, mid, item, 15, color, "mm", width=cell - 38 * s)
            if i == 0:
                chalk.text(bx + 4 * s, mid + 26 * s, "baş (front)", 14, YELLOW)
            elif last:
                chalk.text(bx + 4 * s, mid + 26 * s, "son (rear)", 14, GREEN)
            if not last:
                chalk.arrow(bx + cell - 25 * s, mid, bx + cell - 5 * s, mid, DIM, 2.2, 7)
        if len(items) > room:
            chalk.text(96 * s + room * cell, mid, f"+{len(items) - room}", 17, DIM, "lm")
        self._region(name, x, y, chalk)

    def _paint_real_queue(self):
        s, (x0, y0, _x1, _y1) = self.view.s, self.area
        items = [self.data.ref_name(i.get("kind"), i["id"]) for i in self.data.research_queue.to_list()]
        self._line_up("gercek", x0, y0 + 112 * s, items, "Sıra boş. Yukarıdan bir karakter ekle.")

    def _paint_queue(self, slide=0.0):
        s, (x0, y0, x1, y1) = self.view.s, self.area
        y = y0 + (y1 - y0) / 2
        self._line_up("deneme", x0, y + 120 * s, self.sandbox_queue.to_list(), "Deneme kuyruğu boş. enqueue ile sona ekle.", slide)
        self._log("Queue", x0, y, x1 - x0)

    def _real_enqueue(self):
        character = self.data.characters.get_by_name(self.character_menu.get())
        if character:
            if self.data.enqueue_research(character["id"]):           # [VERİ YAPISI: QUEUE] ENQUEUE
                self.app.toast(f"{character['name']} sıranın sonuna eklendi", "success")
            else:
                self.app.toast("Bu karakter zaten sırada")
            self._paint_real_queue()

    def _real_dequeue(self):
        # [VERİ YAPISI: QUEUE] DEQUEUE → sıradaki kayıt için araştırma dosyası açılır
        investigation, created, item = self.data.investigate_next_in_queue()
        if investigation is None:
            self.app.toast("Araştırma sırası boş")
            self._paint_real_queue()
            return
        self.app.toast(f"Sıradaki araştırma: {self.data.ref_name(item['kind'], item['id'])}"
                       + (", yeni dosya açıldı" if created else ""), "success")
        self.app.show_page("investigation", investigation_id=investigation["id"])

    def _real_clear(self):
        self.data.clear_research_queue()
        self._paint_real_queue()

    def _queue_enqueue(self):
        value = self._value("Olay")
        self.sandbox_queue.enqueue(value)                            # [VERİ YAPISI: QUEUE] ENQUEUE
        self.logs["Queue"] = f"enqueue('{value}'): sona eklendi, boyut {self.sandbox_queue.size()}"
        self._sandbox(self._paint_queue, falls=True)

    def _queue_dequeue(self):
        if self.sandbox_queue.is_empty():
            self.logs["Queue"] = "dequeue(): kuyruk boş"
        else:
            self.logs["Queue"] = f"dequeue() → '{self.sandbox_queue.dequeue()}' (ilk giren)"      # [VERİ YAPISI: QUEUE] DEQUEUE
        self._sandbox(self._paint_queue)

    def _queue_peek(self):
        front = self.sandbox_queue.peek()
        self.logs["Queue"] = f"peek() → {front!r}, yerinde duruyor" if front is not None else "peek() → None"
        self._sandbox(self._paint_queue)
