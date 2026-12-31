"""
character_form.py — Yeni karakter ekleme / karakter düzenleme penceresi (iskeleti: form.py).

Girişler kaydedilmeden önce app/core/validators.py ile kontrol edilir.
Hatalı girişte pencere kapanmaz; hatalar pencerenin üstünde kırmızı yazılır.
"""

from tkinter import filedialog, messagebox

import customtkinter as ctk

from app import config
from app.core import images, world_map
from app.core.validators import validate_image_file
from app.ui.chore import Chore
from app.ui.dialogs.form import FormDialog
from app.ui.widgets import font

NO_PLACE = "Belirtilmemiş"
PREVIEW = (90, 118)


class CharacterFormDialog(FormDialog):
    NAMES = 190

    def __init__(self, app, character=None, on_saved=None):
        self.character = character               # None ise yeni karakter
        self.image_path, self.remove_image = None, False         # yeni seçilen görsel; "Görseli Kaldır" dendi mi
        super().__init__(app, "Karakteri Düzenle" if character else "Yeni Karakter", (720, 760), (620, 560), on_saved)

    def build(self):
        c = self.character or {}
        self.frame("Karakteri Düzenle" if self.character else "Yeni Karakter Ekle",
                   "* işaretli alanlar zorunludur. Listeleri virgülle ayırın.")
        self.first = self.entry("name", "Karakter adı *", c.get("name"))
        self.entry("real_name", "Gerçek adı", c.get("real_name"))
        self.choice("universe", "Evreni *", config.UNIVERSES, c.get("universe"), lambda _v: self._refresh_places())
        # Harita konumu: ilişki haritasında karakter bu yerin üstünde gösterilir
        self.home = self.add("Harita konumu", ctk.CTkOptionMenu(self.body, values=[NO_PLACE], height=32, font=font(12), dropdown_font=font(12)), "w")
        self.place_ids = {}
        self._refresh_places(c.get("home", ""))
        self.entry("publisher", "Yayınevi", c.get("publisher"))
        self.entry("first_appearance", "İlk göründüğü çizgi roman", c.get("first_appearance"))
        self.entry("team", "Takımı", c.get("team"))
        self.entry("powers", "Güçleri", ", ".join(c.get("powers", [])))
        self.entry("allies", "Dostları", ", ".join(c.get("allies", [])))
        self.entry("enemies", "Düşmanları", ", ".join(c.get("enemies", [])),
                   "Dost/düşman olarak yazdığınız isimler ansiklopedide varsa, ilişki haritasına otomatik bağlantı olarak eklenir.")
        self.textbox("description", "Açıklama", c.get("description"), 120)
        self.picture("Karakter görseli", PREVIEW, self._look, [("Görsel Seç…", self._choose_image), ("Görseli Kaldır", self._clear_image)],
                     "JPG, JPEG, PNG veya WEBP")

    # ------------------------------------------------------------------
    def _refresh_places(self, selected_id=None):
        """Konum listesi: gerçek yerler + seçili evrenin kurgusal yerleri (ör. DC için Gotham)."""
        current = self.place_ids.get(self.home.get(), "") if selected_id is None else selected_id
        places = world_map.places_for_universe(self.fields["universe"].get())
        self.place_ids = {NO_PLACE: "", **{p["name"]: p["id"] for p in places}}
        self.home.configure(values=list(self.place_ids))
        names = {place_id: name for name, place_id in self.place_ids.items()}
        self.home.set(names.get(current, NO_PLACE))      # Evren değişince uymayan yer seçimi kalkar

    def _choose_image(self):
        path = filedialog.askopenfilename(
            parent=self, title="Karakter görseli seç",
            filetypes=[("Görseller", "*.jpg *.jpeg *.png *.webp"), ("Bütün dosyalar", "*.*")])
        if not path:
            return
        error = validate_image_file(path)
        if error:
            messagebox.showerror("Görsel yüklenemedi", error, parent=self)
            return
        self.image_path, self.remove_image = path, False
        self.show_picture()

    def _clear_image(self):
        self.image_path, self.remove_image = None, True
        self.show_picture()

    def _look(self):
        """Önizleme: yeni seçilen dosya, yoksa karakterin görseli, o da yoksa yer tutucu kapak."""
        look = None
        if self.image_path:
            look = images.file_preview(self.image_path, PREVIEW)
        elif self.character and not self.remove_image:
            look = images.character_ctk_image(self.character, PREVIEW, 8, config.COLORS["panel"])
        name = self.fields["name"].get() or (self.character or {}).get("name") or "?"
        return look or images.make_placeholder(name, self.fields["universe"].get(), (PREVIEW[0] * 2, PREVIEW[1] * 2))   # 2x: net görünüm

    def save(self):
        form = {**self.values(), "home": self.place_ids.get(self.home.get(), "")}
        self.problem()

        def work():
            if self.character:
                return self.data.update_character(self.character["id"], form, self.image_path, self.remove_image)
            return self.data.add_character(form, self.image_path)

        def done(job):
            saved = self.attempt(job.result)
            if saved:
                images.forget_character(saved["id"])
                self.finish(saved)
        Chore(self, "Kaydediliyor…", work, done)
