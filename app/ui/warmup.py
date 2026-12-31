"""
warmup.py — Boş zaman işleri: kullanıcı bakınırken, birazdan gerekecek şeyler hazırlanır.

    quiet()      : Kullanıcı ve animasyonlar şu an durgun mu? (Öyleyse kısa bir iş kimseyi bekletmez.)
    behind()     : Bir bölümü, ekrandakinin arkasında (görünmeden) kurar.  building(): şu anda böyle bir kurulum mu var?
    when_quiet() : Kısa bir Tk işini durgun bir ana bırakır
    background() : Tk'ye dokunmayan işleri (resim açma, çizme) yan iş parçacığında, arayüze yol vererek yapar
    Portraits    : Yuvarlak portreler: hazır olan hemen verilir, olmayan arka planda hazırlanır
    Backstage    : Odaya bakılırken bütün bölümleri sırayla hazırlar; eşyaya ilk tıklamada beklenmez
"""

import logging
import time
import tkinter as tk
from contextlib import contextmanager

from app.core import comic_reader, courtesy, images, page_press
from app.data_structures.queue import Queue
from app.ui import animation, print_ui
from app.ui.widgets import look, ui_scale

log = logging.getLogger(__name__)
CALM = .25                                       # son fare / klavye hareketinden sonra beklenen süre (saniye)


def watch(app):
    """Son kullanıcı hareketinin zamanını tutar (ana pencere kurulurken bir kez çağrılır)."""
    app.last_input = 0.0
    courtesy.closing(False)
    for sequence in ("<Motion>", "<ButtonPress>", "<Key>", "<MouseWheel>"):
        app.bind_all(sequence, lambda _e: touched(app), add="+")


def touched(app):
    """Kullanıcı bir şey yaptı ya da ekrana yeni bir bölüm geldi: kulis bir süre bekler."""
    app.last_input = time.perf_counter()


def quiet(app):
    """Uçuş, giriş animasyonu, açık arama, uzun dosya işi, süren bir animasyon ya da kullanıcı hareketi yokken True."""
    return not any(getattr(app, name, None) for name in ("_flight", "intro", "playing", "finder", "chore")) \
        and time.perf_counter() - getattr(app, "last_input", 0.0) > CALM and not animation.busy()


def building(app):
    """Çizilen bölüm şu anda ekrandakinin arkasında, görünmeden mi kuruluyor?"""
    return getattr(app, "building", False)


@contextmanager
def behind(app, page):
    """Bu blokta sayfa, ekrandaki bölümün (ya da odanın) arkasında yerine konur: görünmez, ama parçaları gerçek boylarını alır
    ve çizilir. Sayfa daha sonra açılınca yalnızca öne gelir. Renkler ve yazı görünümü değişmemiş gibi kalır; klavye de
    ekrandaki bölümdedir (bkz. SceneView.focus_set)."""
    shown = page is app.pages.get(app.current_key)
    app.update_idletasks()                       # ekrandakinin bekleyen çizimleri kendi renkleriyle bitsin
    print_ui.set_palette(getattr(page, "PALETTE", "kagit"))
    app.building = True
    try:
        with look(page is not app.pages.get("doom")):            # gizli Doom sayfasının kendi görünümü var
            if not shown:
                page.grid()
                tk.Misc.lower(page)
            yield
            app.update_idletasks()
            page.settle()
            app.update_idletasks()               # (settle parçaların boyunu değiştirmiş olabilir)
            if not shown:
                page.grid_remove()
    finally:
        app.building = False
        print_ui.set_palette(app.current_palette())


def when_quiet(app, work, job=None):
    """work, arayüzün durgun bir anında bir kez yapılır; job (arka plandaki hazırlığı) verilirse önce onun bitmesi beklenir.
    [VERİ YAPISI: QUEUE] İşler sıraya girer ve teker teker yapılır: aralarında arayüz kendi işine döner."""
    line = app.__dict__.setdefault("quiet_line", Queue())
    line.enqueue((work, job))
    if len(line) == 1:
        app.after(80, _serve, app, line)


def _serve(app, line):
    work, job = line.peek()
    ready = quiet(app) and (job is None or job.done())
    try:
        if ready:
            work()
    finally:                                     # (iş hata verse de sıradakiler yapılır)
        if ready:
            line.dequeue()
        if not line.is_empty():
            app.after(80, _serve, app, line)


def background(work, *args):
    """İşi yan iş parçacığına verir. Hata programı etkilemez: hazırlık yapılamadıysa iş, gerektiği anda yapılır."""
    def run():
        try:
            work(*args)
        except courtesy.Closing:
            pass
        except Exception:
            log.warning("Ön hazırlık yapılamadı", exc_info=True)
    return courtesy.pool("hazirlik", 2, initializer=courtesy.polite).submit(run)


class Portraits:
    """Yuvarlak portreler. get() hazır olanı verir; karakterin yüzü bellekteyse hemen yapar (~0,5 ms), değilse arka plana
    sipariş edip None döndürür (çizen o sırada yer tutucu gösterir)."""

    def __init__(self, data):
        self.data, self.version = data, images.changes
        self.ready, self.waiting = {}, {}        # [VERİ YAPISI: DICTIONARY] (karakter, çap, halka…) -> portre; süren iş (Future)

    def get(self, char_id, size, ring=None, line=0, dim=False):
        if self.version != images.changes or len(self.ready) > 400:         # bir karakterin görseli değişti ya da boylar birikti
            self.ready, self.version = {}, images.changes
        key = char_id, size, ring, line, dim
        if key not in self.ready:
            character = self.data.get_character(char_id)
            if character and images.face_loaded(character):
                self.ready[key] = images.avatar_pil(character, *key[1:])
            else:
                self.order(*key)
        return self.ready.get(key)

    def order(self, *key):
        """Portreyi arka planda hazırlatır. key: get()'e verilenlerin hepsi."""
        if key not in self.ready and key not in self.waiting:
            self.waiting[key] = background(self._make, key)

    def _make(self, key):
        courtesy.hurry()                         # ekranda yer tutucu duruyor: oyun akarken de beklenmez
        character = self.data.get_character(key[0])
        self.ready[key] = images.avatar_pil(character, *key[1:]) if character else None

    def arrived(self):
        """Son sorulduğundan beri biten istekler."""
        done = [key for key, job in self.waiting.items() if job.done()]
        for key in done:
            del self.waiting[key]
            self.ready.setdefault(key, None)     # hazırlanamadıysa yeniden denenmez: yer tutucu kalır
        return done


class Backstage:
    """Kulis. Her bölüm için iki iş yapar:
        1) prova   : bölüm yan iş parçacığında, ekransız çizilir; bütün resimler önbelleğe girer (bkz. ScenePage.rehearse)
        2) kurulum : pencere durgunken sayfa, odanın arkasında (görünmeden) bir kez kurulur
    [VERİ YAPISI: QUEUE] Bölümler sırayla alınır. Farenin üstünde durduğu ya da tıklanan bölüm sırasını beklemez (hurry).
    Pencere boyu değişince ya da sayfalar silinince hepsi yeniden sıraya girer. Kuyruk boşalınca sıra uzun işlere gelir
    (_encore): bölümlerin ikinci görünümleri ve ilk "Oku" düğmesi beklemesin diye PDF motoru ile matbaa."""

    ORDER = ("comicverse", "library", "investigation", "relationship_map", "dashboard", "events", "collection", "history", "arcade",
             "data_structures", "settings", "doom")

    def __init__(self, app):
        self.app, self.waiting = app, Queue()
        self.rehearsed, self.built = {}, set()   # bölüm -> provası (Future); kurulmuş bölümler
        self.current, self.urgent, self._job, self.finished = None, None, None, False
        self.size = (app.page_container.winfo_width(), app.page_container.winfo_height())
        app.page_container.bind("<Configure>", self._resized, add="+")
        self.restart()

    def _resized(self, event):
        if self.size != (event.width, event.height):         # (Tk aynı boy için de haber verir)
            self.size = event.width, event.height
            self.restart()

    def restart(self):
        self.waiting.clear()
        self.rehearsed, self.built = {}, set()
        self.current, self.urgent, self.finished = None, None, False
        for key in self.ORDER:
            self.waiting.enqueue(key)
        self._again(500)

    def _again(self, delay):
        if self._job:
            self.app.after_cancel(self._job)
        self._job = self.app.after(delay, self._step)

    def hurry(self, key):
        """Bu bölüme birazdan girilecek: provası daha yapılmadıysa hemen başlar, kurulumu da öne alınır."""
        if key in self.ORDER and key not in self.built:
            self._rehearse(key)
            self.urgent = key                    # (sırası gelmemiş bölüm varken finished zaten False'tur: _step sürüyor)

    def _rehearse(self, key):
        if key not in self.rehearsed:
            box = self.app.page_container
            self.rehearsed[key] = background(self.app.page(key).rehearse, (box.winfo_width(), box.winfo_height()), ui_scale(self.app))

    def _room_busy(self):
        room = self.app.pages.get("room")
        return room is not None and room.loading()

    def _next(self):
        """Sıradaki bölüm: acele eden varsa o, yoksa kuyruğun başındaki (DEQUEUE)."""
        if self.urgent is None and self.current is None and not self.waiting.is_empty():
            self.current = self.waiting.dequeue()
        return self.urgent or self.current

    def _step(self):
        """Durgun anlarda bir adım: sıradaki bölümün provasını başlatır ya da provası biten bölümü kurar."""
        self._job = None
        key = None
        if quiet(self.app) and images.SQUARE and not self._room_busy():
            key = self._next()
            if key in self.built or key == self.app.current_key:         # zaten ekrana gelmiş
                self.done(key)
            elif key:
                self._rehearse(key)
                if self.rehearsed[key].done():
                    self.done(key)
                    self._build(key)
            else:
                self._encore()
        if not self.finished:
            self._again(40)

    def _encore(self):
        """Bütün bölümler hazır."""
        self.finished = True
        background(comic_reader.engine)
        page_press.start()
        for page in list(self.app.pages.values()):
            if hasattr(page, "encore"):
                page.encore()

    def done(self, key):
        """Bölüm kuruldu ya da kullanıcı onu kendisi açtı."""
        self.built.add(key)
        self.urgent = None if self.urgent == key else self.urgent
        self.current = None if self.current == key else self.current

    def _build(self, key):
        """Bölümü odanın arkasında kurar; tıklanınca yalnızca öne gelir."""
        page = self.app.page(key)
        with behind(self.app, page):
            page.on_show()
