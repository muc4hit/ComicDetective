"""
comic_form.py — Çizgi roman yükleme / düzenleme penceresi (iskeleti: form.py).

Yeni yüklemede dosya seçimi zorunludur:
  • Tek bir PDF dosyası, YA DA
  • Bir veya birden çok görsel (JPG, JPEG, PNG, WEBP) — her görsel bir sayfa,
    dosya adına göre sıralanır (sayfa2.jpg, sayfa10.jpg'den önce gelir).
Düzenlemede yalnızca bilgiler ve kapak değiştirilebilir; dosyayı değiştirmek
için çizgi romanı silip yeniden yükleyin.
"""

import os
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from app import config
from app.core import images
from app.core.comic_reader import natural_key
from app.core.validators import validate_image_file
from app.ui.chore import Chore
from app.ui.dialogs.form import FormDialog
from app.ui.widgets import font

C = config.COLORS
PREVIEW = (84, 126)


class ComicFormDialog(FormDialog):
    def __init__(self, app, comic=None, on_saved=None, preset=None):
        self.comic = comic                       # None ise yeni yükleme
        # Yeni yüklemede önceden doldurulacak alanlar (ör. Doom Arşivi: karakter = Doctor Doom)
        self.preset = preset or {}
        self.file_paths, self.cover_path, self.reset_cover = [], None, False
        super().__init__(app, "Çizgi Romanı Düzenle" if comic else "Çizgi Roman Yükle", (760, 800), (640, 560), on_saved)

    def build(self):
        c = self.comic or self.preset
        self.frame("Çizgi Romanı Düzenle" if self.comic else "Çizgi Roman Yükle",
                   "* işaretli alanlar zorunludur. Karakter adlarını virgülle ayırın.", "Kaydet" if self.comic else "Yükle")
        if not self.comic:
            self._file_row()
        self.first = self.entry("title", "Çizgi roman adı *", c.get("title"))
        self.entry("series", "Seri", c.get("series"))
        self.entry("issue", "Sayı numarası", c.get("issue"))
        self.entry("writer", "Yazar", c.get("writer"))
        self.entry("artist", "Çizer", c.get("artist"))
        self.entry("publisher", "Yayınevi", c.get("publisher"))
        self.entry("year", "Yayın yılı", c.get("year"))
        self.entry("characters", "İlgili karakterler", ", ".join(self.data.character_name(i) for i in c.get("characters", [])),
                   "Karakterler ansiklopedideki adlarıyla eşleştirilir; karakterin dosyasındaki çizgi romanlar arasında görünür.")
        self.choice("universe", "Evren *", config.UNIVERSES, c.get("universe"))
        self.textbox("description", "Açıklama", c.get("description"), 110)
        self.picture("Kapak görseli", PREVIEW, self._look, [("Kapak Seç…", self._choose_cover), ("İlk sayfayı kapak yap", self._use_first_page)],
                     "İsteğe bağlı. Seçilmezse 1. sayfa kapak olur.")

    def _file_row(self):
        """Yüklenecek dosya: düğme ve seçilenlerin özeti."""
        s = self.s
        box = self.add("Dosya *", tk.Frame(self.body, bg=C["card"], highlightthickness=1, highlightbackground=C["border"]), high=54)
        ctk.CTkButton(box, text=" Dosya Seç…", image=images.icon("upload", 15, "#FFFFFF"), fg_color=C["red"], hover_color=C["red_hover"],
                      font=font(12, "bold"), command=self._choose_files).pack(anchor="w", padx=12, pady=(12, 4))
        self.file_label = self._wrapped(self._text(box, "Tek bir PDF ya da bir veya birden çok görsel (JPG, JPEG, PNG, WEBP) seçin.", 12))
        self.file_label.pack(fill="x", padx=int(12 * s), pady=(int(6 * s), int(14 * s)))

    # ------------------------------------------------------------------
    def _choose_files(self):
        paths = filedialog.askopenfilenames(
            parent=self, title="Çizgi roman dosyası seç (bir PDF veya görsel sayfalar)",
            filetypes=[("Çizgi roman dosyaları", "*.pdf *.jpg *.jpeg *.png *.webp"),
                       ("PDF", "*.pdf"), ("Görseller", "*.jpg *.jpeg *.png *.webp")])
        if not paths:
            return
        self.file_paths = sorted(paths, key=natural_key)
        first, last = (os.path.basename(self.file_paths[i]) for i in (0, -1))
        size = f"({sum(os.path.getsize(p) for p in self.file_paths if os.path.isfile(p)) / (1024 * 1024):.1f} MB)"
        text = f"Seçildi: {first}  {size}" if len(self.file_paths) == 1 else \
            f"Seçildi: {len(self.file_paths)} görsel sayfa  {size}\nİlk: {first}   Son: {last}"
        self.file_label.configure(text=text, fg=C["text"])
        if not self.fields["title"].get().strip():      # Başlığı dosya adından öner
            self.fields["title"].insert(0, os.path.splitext(first)[0].replace("_", " ").replace("-", " ").strip().title())
        self.show_picture()

    def _choose_cover(self):
        path = filedialog.askopenfilename(parent=self, title="Kapak görseli seç",
                                          filetypes=[("Görseller", "*.jpg *.jpeg *.png *.webp")])
        if not path:
            return
        error = validate_image_file(path)
        if error:
            messagebox.showerror("Kapak yüklenemedi", error, parent=self)
            return
        self.cover_path, self.reset_cover = path, False
        self.show_picture()

    def _use_first_page(self):
        self.cover_path, self.reset_cover = None, True
        self.show_picture()

    def _look(self):
        """Önizleme: seçilen kapak, kitabın kapağı ya da ilk sayfa; hiçbiri yoksa yer tutucu kapak."""
        look = None
        if self.cover_path:
            look = images.file_preview(self.cover_path, PREVIEW)
        elif self.comic and not self.reset_cover:
            look = images.comic_ctk_image(self.comic, PREVIEW, 6, C["panel"])
        elif self.file_paths and self.file_paths[0].lower().endswith(config.IMAGE_EXTENSIONS):
            look = images.file_preview(self.file_paths[0], PREVIEW)
        preview = {"id": "__onizleme__", "title": self.fields["title"].get() or "Yeni çizgi roman",
                   "universe": self.fields["universe"].get(), "issue": self.fields["issue"].get()}
        return look or images.make_comic_placeholder(preview, (PREVIEW[0] * 2, PREVIEW[1] * 2))          # 2x: net görünüm

    def save(self):
        form = self.values()
        self.problem()

        def work():
            if self.comic:
                return self.data.update_comic(self.comic["id"], form, self.cover_path, self.reset_cover)
            return self.data.add_comic(form, self.file_paths, self.cover_path)

        def done(job):
            result = self.attempt(job.result)
            if result:
                images.forget_comic(result[0]["id"])
                self.finish(*result)
        Chore(self, "Kaydediliyor…" if self.comic else "Kopyalanıyor…", work, done)
