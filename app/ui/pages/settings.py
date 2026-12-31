"""
settings.py — Ayarlar: duvardaki elektrik kutusunun içindeki kumanda paneli.

    Üst sıra  : döner düğmeler (arayüz boyutu, açılışta gidilecek yer, karakter girişi) ve kollar (animasyon, okuyucu)
    Sol alt   : KASA — yedek al, geri yükle, otomatik güvenlik yedekleri (bkz. app/core/backup.py)
    Sağ alt   : sarı-siyah şeritli TEHLİKE bölmesi — geçmişi / koleksiyonu temizle, her şeyi sil
    En alt    : sürüm ve veri klasörü künyesi
"""

import math
import os
from tkinter import filedialog, messagebox

from PIL import ImageDraw

from app import config
from app.core import art3d, backup, print_art
from app.core.data_manager import DataManager
from app.ui import animation
from app.ui.chore import Chore
from app.ui.instruments import engrave, hazard, knob, lamp, lever, push_button, recess
from app.ui.office import SceneView, ScenePage, plaque
from app.ui.widgets import load_fonts

SCALE_LABELS = {value: label for label, value in config.UI_SCALES.items()}
RED, CREAM, INK = (198, 34, 26), (226, 214, 182), print_art.INK
BROWN, BLUE = (112, 78, 40), print_art.BLUE

# Kazınmış açıklamalar (kısa: panele sığsın)
NOTES = {
    "ui_scale": "Yazıların ve düğmelerin boyu", "start_page": "Program açılınca gidilecek yer",
    "character_intro": "Dosya açılmadan önceki tanıtım", "animations": "Kamera uçuşu ve hareketler",
    "reader_fit": "Okuyucu böyle açılır",
}


class SettingsPage(ScenePage):
    TITLE = "Ayarlar"
    SUBTITLE = "Görünüm, yedekleme ve temizleme"
    PALETTE = "metal"

    def __init__(self, master, app):
        super().__init__(master, app)
        self.angles, self.tween = {}, None       # düğme/kol -> şu anki açısı (dönerken değişir)
        self.page_of_backups = 0
        self.view = SceneView(self, app, "settings", self._compose, app.go_room)
        self.show_view(self.view)

    def on_show(self, **kwargs):
        if not self.is_current(len(backup.list_backups())):
            self.rebuild()

    def rebuild(self):
        self.mark_current(len(backup.list_backups()))
        if self.view.w:
            self.view.redraw()

    # =================================================================
    # ÇİZİM
    # =================================================================
    def _compose(self, view):
        size = (view.w, view.h)
        (x0, _), (x1, _) = art3d.place((.148, .5), size), art3d.place((.852, .5), size)    # panelin karedeki yeri
        # Panel sabit oranlı bir yüzeydir: ölçüler arayüz boyutundan değil panelin eninden ve boyundan gelir
        u = self.u = min((x1 - x0) / 1000, view.h / 850)
        left = self.left = (x0 + x1) / 2 - 500 * u
        top = (view.h - 850 * u) / 2
        plate = plaque("KUMANDA PANELİ", 25 * u)
        view.base.paste(plate, (int(left + 500 * u - plate.width / 2), int(top + 16 * u)), plate)

        recess(view.base, left + 8 * u, top + 88 * u, 984 * u, 322 * u, u, 34)
        self._dial("ui_scale", "ARAYÜZ BOYUTU", left + 136 * u, top, list(config.UI_SCALES.values()), list(config.UI_SCALES), self._scale_turned)
        self._dial("start_page", "AÇILIŞ", left + 412 * u, top, list(config.START_PAGES), list(config.START_PAGES.values()))
        self._dial("character_intro", "KARAKTER GİRİŞİ", left + 680 * u, top, list(config.INTRO_CHOICES), ["Uzun", "Kısa", "Kapalı"])
        self._lever("animations", "ANİMASYON", left + 846 * u, top, ["on", "off"], ["Açık", "Kapalı"])
        self._lever("reader_fit", "OKUYUCU", left + 944 * u, top, ["page", "width"], ["Sayfa", "Genişlik"])

        self._safe(left + 8 * u, top + 426 * u, 560 * u, 322 * u)
        self._danger(left + 584 * u, top + 426 * u, 408 * u, 322 * u)
        self._nameplate(left + 8 * u, top + 762 * u, 984 * u)

    def _angle(self, key, index, count):
        """Seçeneğin düğme üstündeki açısı (derece, 0 yukarı)."""
        span = min(270, 62 * (count - 1) if count < 5 else 270)
        return -span / 2 + span * index / max(1, count - 1)

    def _dial(self, key, title, cx, top, values, labels, command=None):
        """Döner düğme: çevresindeki yazılardan birine ya da düğmenin kendisine tıklanır."""
        view, u, current = self.view, self.u, self.data.setting(key)
        index = values.index(current) if current in values else 0
        size, cy = int(130 * u), top + 262 * u
        engrave(view.base, cx, top + 100 * u, title, 21 * u)
        engrave(view.base, cx, top + 381 * u, NOTES[key], 14 * u, kind="govde")
        self.angles.setdefault(key, self._angle(key, index, len(values)))
        choose = command or (lambda value: self._save(key, value))
        for i, (value, label) in enumerate(zip(values, labels)):
            a = math.radians(self._angle(key, i, len(values)) - 90)
            lx, ly = cx + math.cos(a) * 76 * u, cy + math.sin(a) * 76 * u
            light = view.picture(lx, ly, lamp(int(26 * u), i == index), anchor="center", name=f"{key}lamba{i}")
            tx, ty = cx + math.cos(a) * 86 * u + (9 * u if math.cos(a) > .25 else -9 * u if math.cos(a) < -.25 else 0), cy + math.sin(a) * 90 * u
            side = "w" if math.cos(a) > .25 else "e" if math.cos(a) < -.25 else "s"
            item = view.create_text(tx, ty, text=label, anchor=side, fill="#FFF8E2" if i != index else "#FFCE1F",
                                    font=view_font(view, 15 * u, True))
            box = view.bbox(item)
            view.spot((min(box[0], lx - 12 * u) - 3, box[1] - 4, max(box[2], lx + 12 * u) + 3, max(box[3], ly + 10 * u) + 2),
                      lambda v=value, n=i, c=len(values): self._turn(key, self._angle(key, n, c), lambda: choose(v)),
                      lambda on, i=item, n=i == index: view.itemconfigure(i, fill="#FFCE1F" if on or n else "#FFF8E2"))
            view.tag_raise(light)
        view.picture(cx, cy, knob(size, self.angles[key]), anchor="center", tags=f"dugme_{key}", name=f"dugme_{key}")
        following = (index + 1) % len(values)
        r = size * .42
        view.spot((cx - r, cy - r, cx + r, cy + r),
                  lambda: self._turn(key, self._angle(key, following, len(values)), lambda: choose(values[following])))

    def _turn(self, key, angle, done):
        """Düğme seçilen yere döner, sonra ayar kaydedilir."""
        if self.tween is not None:
            return
        view, start = self.view, self.angles[key]
        size = int(130 * self.u)

        def finish():
            self.tween, self.angles[key] = None, angle
            done()

        if not animation.enabled(self.app) or not view.winfo_viewable():
            finish()
            return

        def update(t):
            self.angles[key] = start + (angle - start) * t
            view.itemconfigure(f"dugme_{key}", image=view.photo(f"dugme_{key}", knob(size, self.angles[key])))
        self.tween = animation.tween(view, .28, update, finish, animation.ease_out_back)

    def _lever(self, key, title, cx, top, values, labels):
        """İki konumlu kol."""
        view, u = self.view, self.u
        index = values.index(self.data.setting(key))
        w, h, y = int(66 * u), int(156 * u), top + 176 * u
        engrave(view.base, cx, top + 100 * u, title, 18 * u)
        for i, label in enumerate(labels):
            engrave(view.base, cx, y - 24 * u if i == 0 else y + h + 5 * u, label, 15 * u, kind="kalin",
                    color=(255, 206, 31) if i == index else (250, 242, 218))
        for i, part in enumerate(print_art.wrap(NOTES[key], print_art.font("govde", 12 * u), 100 * u)[:2]):
            engrave(view.base, cx, top + (364 + i * 15) * u, part, 12 * u, kind="govde")
        name = f"kol_{key}"
        view.picture(cx - w / 2, y, lever(w, h, index), tags=name, name=name)

        def pull():
            if self.tween is not None:
                return

            def finish():
                self.tween = None
                self._save(key, values[1 - index])
            if not animation.enabled(self.app) or not view.winfo_viewable():
                finish()
                return
            self.tween = animation.tween(
                view, .22, lambda t: view.itemconfigure(name, image=view.photo(name, lever(w, h, index + (1 - 2 * index) * t))), finish)
        view.spot((cx - w / 2, y - 26 * u, cx + w / 2, y + h + 24 * u), pull)

    def _push(self, x, y, w, h, text, size, command, color, ink=(255, 255, 255)):
        view, u = self.view, self.u
        looks = [view.photo(f"bas{text}{i}", push_button(int(w), int(h), text, int(size * u), color, ink, bool(i))) for i in (0, 1)]
        item = view.create_image(int(x), int(y), anchor="nw", image=looks[0])
        view.spot((x, y, x + w, y + h), command, lambda on: view.itemconfigure(item, image=looks[1 if on else 0]))

    def _safe(self, x, y, w, h):
        """KASA: yedekleme. Otomatik yedekler çekmecedeki etiketler gibi durur; tıklayınca o yedeğe dönülür."""
        view, u = self.view, self.u
        recess(view.base, x, y, w, h, u, 52)
        engrave(view.base, x + 18 * u, y + 12 * u, "KASA", 26 * u, "la")
        engrave(view.base, x + 92 * u, y + 20 * u, "Eklediğin her şey ve okuma kayıtların tek bir zip dosyasında", 14 * u, "la", "govde")
        third = (w - 52 * u) / 3
        for i, (text, command, color, ink) in enumerate((("YEDEK AL", self._create_backup, BLUE, (255, 255, 255)),
                                                         ("GERİ YÜKLE", lambda: self._restore(None), BROWN, (255, 240, 214)),
                                                         ("KLASÖRÜ AÇ", lambda: self._open_folder(config.BACKUP_DIR), CREAM, INK))):
            self._push(x + 16 * u + i * (third + 10 * u), y + 52 * u, third, 52 * u, text, 19, command, color, ink)
        engrave(view.base, x + 18 * u, y + 116 * u, "OTOMATİK YEDEKLER", 17 * u, "la")
        engrave(view.base, x + w - 18 * u, y + 118 * u, f"silmeden önce alınır, son {config.AUTO_BACKUP_KEEP} tanesi durur", 13 * u, "ra", "govde")
        items = backup.list_backups()[:config.AUTO_BACKUP_KEEP]
        for i in range(config.AUTO_BACKUP_KEEP):
            ry = y + (142 + i * 34) * u
            if i >= len(items):
                recess(view.base, x + 16 * u, ry, w - 32 * u, 28 * u, u, 40)
                if not items and i == 0:
                    engrave(view.base, x + 28 * u, ry + 6 * u, "Henüz otomatik yedek yok.", 14 * u, "la", "govde")
                continue
            item = items[i]
            view.base.paste(print_art.PAPER, (int(x + 16 * u), int(ry), int(x + w - 16 * u), int(ry + 28 * u)))
            size = f"{item['size_mb']} MB" if item["size_mb"] >= 0.1 else "0.1 MB altı"
            text = print_art.font("kalin", 14 * u)
            draw = ImageDraw.Draw(view.base)
            draw.text((x + 28 * u, ry + 14 * u), item["date"], font=text, fill=INK, anchor="lm")
            draw.text((x + 190 * u, ry + 14 * u), size, font=print_art.font("govde", 14 * u), fill=(87, 76, 61), anchor="lm")
            draw.text((x + w - 28 * u, ry + 14 * u), "Bu yedeğe dön", font=text, fill=RED, anchor="rm")
            view.link((x + 16 * u, ry, x + w - 16 * u, ry + 28 * u), lambda p=item["path"]: self._restore(p))

    def _danger(self, x, y, w, h):
        """TEHLİKE: geri dönüşü olmayan işler (hepsi önce onay ister)."""
        view, u = self.view, self.u
        recess(view.base, x, y, w, h, u, 52)
        view.base.paste(hazard(w - 4 * u, 18 * u), (int(x + 2 * u), int(y + 2 * u)))
        engrave(view.base, x + 18 * u, y + 30 * u, "TEMİZLE", 26 * u, "la")
        rows = [("OKUMA GEÇMİŞİ", "Durumlar ve kaldığın sayfalar silinir.", self._clear_history, CREAM, INK),
                ("KOLEKSİYON", "Favoriler, puanlar ve notlar silinir.", self._clear_collection, CREAM, INK),
                ("HER ŞEYİ SİL", "Eklediğin her şey silinir, hazır kayıtlar kalır. Önce yedek alınır.", self._reset_all, RED, (255, 255, 255))]
        for i, (text, note, command, color, ink) in enumerate(rows):
            ry = y + (72 + i * 82) * u
            self._push(x + 16 * u, ry, 176 * u, 58 * u, text, 18, command, color, ink)
            for k, part in enumerate(print_art.wrap(note, print_art.font("govde", 14 * u), w - 224 * u)[:3]):
                engrave(view.base, x + 206 * u, ry + (4 + k * 18) * u, part, 14 * u, "la", "govde")

    def _nameplate(self, x, y, w):
        """Künye: sürüm, veri klasörü ve kayıt sayıları."""
        view, u = self.view, self.u
        recess(view.base, x, y, w, 62 * u, u, 52)
        mine = lambda records: sum(1 for r in records if not r.get("builtin"))   # noqa: E731
        found = self.data.investigation_counts()
        engrave(view.base, x + 18 * u, y + 8 * u, f"{config.APP_NAME} {config.APP_VERSION}", 20 * u, "la")
        engrave(view.base, x + 18 * u, y + 35 * u, f"Eklediğin: {mine(self.data.characters.all())} karakter, {mine(self.data.events.values())} olay, "
                f"{mine(self.data.comics.values())} çizgi roman. Araştırma: {found['acik']} açık, {found['tamamlandi']} kapalı.", 15 * u, "la", "govde")
        face, path = print_art.font("govde", 13 * u), config.DATA_DIR
        while len(path) > 12 and face.getlength(path) > 330 * u:
            path = "…" + path[2:]
        engrave(view.base, x + w - 190 * u, y + 11 * u, path, 13 * u, "ra", "govde")
        self._push(x + w - 176 * u, y + 8 * u, 164 * u, 46 * u, "VERİ KLASÖRÜ", 16, lambda: self._open_folder(config.DATA_DIR), CREAM, INK)

    # =================================================================
    # AYARLARI KAYDETME
    # =================================================================
    def _save(self, key, value):
        if value != self.data.setting(key):
            self.data.set_setting(key, value)
        self.view.redraw()

    def _scale_turned(self, value):
        self._set_scale(SCALE_LABELS[value])

    def _set_scale(self, label):
        value = config.UI_SCALES[label]
        if value == self.data.setting("ui_scale"):
            self.view.redraw()
            return
        self.data.set_setting("ui_scale", value)
        # Sayfalar yeni boyuta göre yeniden kurulur (callback bittikten sonra)
        self.app.after(50, lambda: (self.app.apply_ui_scale(value), self.app.toast(f"Arayüz boyutu {label}", "success")))

    # =================================================================
    # YEDEKLEME / GERİ YÜKLEME
    # =================================================================
    def _create_backup(self):
        path = filedialog.asksaveasfilename(parent=self.app, title="Yedeği nereye kaydedelim?",
                                            initialfile=backup.default_backup_name(), defaultextension=".zip",
                                            filetypes=[("Zip yedeği", "*.zip")])
        if path:
            self._run("Yedek alınıyor…", lambda: backup.create_backup(path), "Yedek alınamadı",
                      lambda count: messagebox.showinfo("Yedek alındı", f"{count} dosya yedeklendi:\n{path}", parent=self.app))

    def _run(self, text, work, failed, done):
        """Uzun yedekleme işi: pencere donmadan yapılır (bkz. chore.py). Olursa done(sonuç), olmazsa failed başlıklı mesaj."""
        def finished(job):
            try:
                result = job.result()
            except backup.BackupError as error:
                messagebox.showerror(failed, str(error), parent=self.app)
                return
            done(result)
        Chore(self.app, text, work, finished)

    def _replace_data(self, text, work, failed, message):
        """Kullanıcı verilerini diskte değiştiren iş (work güvenlik yedeğinin yolunu döndürür). Ardından veriler, iş yarıda kaldıysa
        bile, diskten yeniden okunur ve bütün sayfalar yeniden kurulur."""
        def change():
            try:
                return True, os.path.basename(work()), DataManager()
            except backup.BackupError as error:
                return False, str(error), DataManager()

        def done(result):
            ok, detail, data = result
            self.app.reload_data("settings", data)
            if ok:
                messagebox.showinfo("Tamamlandı", f"{message}\n{detail}", parent=self.app)
            else:
                messagebox.showerror(failed, detail, parent=self.app)
        self.app.close_reader()
        self._run(text, change, failed, done)

    def _restore(self, path):
        if path is None:
            path = filedialog.askopenfilename(parent=self.app, title="Geri yüklenecek yedeği seçin",
                                              filetypes=[("Zip yedeği", "*.zip"), ("Bütün dosyalar", "*.*")])
            if not path:
                return
        self._run("Yedek kontrol ediliyor…", lambda: backup.inspect_backup(path), "Yedek açılamadı",
                  lambda manifest: self._restore_checked(path, manifest))

    def _restore_checked(self, path, manifest):
        """Yedek sağlam: kullanıcı onaylarsa geri yüklenir."""
        if not messagebox.askyesno(
                "Yedekten geri yükle",
                f"Yedek tarihi: {manifest.get('created_at', '?')}   (sürüm {manifest.get('version', '?')}, "
                f"{manifest.get('files', '?')} dosya)\n\nŞu anki kullanıcı verileriniz bu yedekteki verilerle "
                "DEĞİŞTİRİLECEK.\nİşlemden önce mevcut verileriniz otomatik olarak yedeklenir.\n\nDevam edilsin mi?",
                icon="warning", parent=self.app):
            return
        self._replace_data("Geri yükleniyor…", lambda: backup.restore_backup(path, manifest)[1], "Geri yüklenemedi",
                           "Yedek geri yüklendi.\n\nÖnceki verileriniz şu güvenlik yedeğinde duruyor:")

    # =================================================================
    # TEMİZLEME
    # =================================================================
    def _clear_history(self):
        if messagebox.askyesno("Okuma geçmişini temizle", "Bütün okuma durumları ve sayfa konumları silinsin mi?",
                               parent=self.app):
            self.data.clear_reading_history()
            self.app.toast("Okuma geçmişi temizlendi", "success")

    def _clear_collection(self):
        if messagebox.askyesno("Koleksiyonu temizle", "Favoriler, puanlar ve kişisel notlar silinsin mi?",
                               parent=self.app):
            self.data.clear_collection()
            self.app.toast("Koleksiyon temizlendi", "success")

    def _reset_all(self):
        if not messagebox.askyesno("Bütün kullanıcı verilerini sil",
                                   "Eklediğiniz ve yüklediğiniz HER ŞEY silinecek.\n"
                                   "(Önce otomatik güvenlik yedeği alınır.)\n\nDevam edilsin mi?",
                                   icon="warning", parent=self.app):
            return
        if not messagebox.askyesno("Son onay", "Emin misiniz? Bu işlemden sonra veriler ancak otomatik yedekten "
                                                "geri yüklenebilir.", icon="warning", parent=self.app):
            return
        self._replace_data("Siliniyor…", backup.reset_user_data, "Sıfırlama tamamlanamadı",
                           "Bütün kullanıcı verileri silindi.\n\nSilinmeden önceki verileriniz şu yedekte:")

    def _open_folder(self, path):
        try:
            os.makedirs(path, exist_ok=True)
            os.startfile(path)        # Windows Gezgini'nde açar
        except OSError as error:
            messagebox.showerror("Klasör açılamadı", str(error), parent=self.app)


def view_font(view, pixels, strong):
    """Piksel cinsinden boyuyla tuval yazı tipi (panel arayüz ölçeğinden bağımsız büyür)."""
    return (load_fonts()["FONT"], -int(pixels), "bold" if strong else "normal")
