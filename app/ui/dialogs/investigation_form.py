"""
investigation_form.py — Yeni araştırma dosyası / dosya bilgilerini düzenleme penceresi (iskeleti: form.py).

Bir araştırmanın konusu bir KARAKTER, bir OLAY ya da GENEL (konusuz) olabilir.
Konu seçilirse Mystery Investigation sayfası o konuyla ilgili ipuçlarını
(Graph komşuları, çizgi romanlar, olaylar) otomatik gösterir.
"""

import customtkinter as ctk

from app import config
from app.core.text_utils import normalize_text
from app.ui.dialogs.form import FormDialog
from app.ui.widgets import font

KIND_BY_LABEL = {label: kind for kind, label in config.SUBJECT_KINDS.items()}


class InvestigationFormDialog(FormDialog):
    NAMES = 130

    def __init__(self, app, investigation=None, on_saved=None, subject_kind="", subject_id="", focus_question=False):
        self.investigation = investigation       # None ise yeni dosya
        self.focus_question = focus_question     # True: imleç "Araştırma sorusu" kutusunda başlar
        source = investigation or {"subject_kind": subject_kind, "subject_id": subject_id}
        self.start_kind, self.start_id = source.get("subject_kind", ""), source.get("subject_id", "")
        super().__init__(app, "Dosyayı Düzenle" if investigation else "Yeni Araştırma Dosyası", (640, 560), (560, 480), on_saved)

    def build(self):
        inv = self.investigation or {}
        self.frame("Dosyayı Düzenle" if self.investigation else "Yeni Araştırma Dosyası",
                   "Bir gizemi araştırın: konu seçin, ipuçlarını kanıt panosuna ekleyin, notlar alın ve sonuca ulaşınca dosyayı kapatın.",
                   "Kaydet" if self.investigation else "Dosyayı Aç")
        title = self.entry("title", "Başlık *", inv.get("title"), "Ör. Joker'in gerçek kimliği ne?")
        kinds = self.choice("kind", "Konu türü", list(config.SUBJECT_KINDS.values()), config.SUBJECT_KINDS.get(self.start_kind, "Genel"),
                            lambda _v: self._refresh_subjects())
        self.subject_box = self.fields["subject"] = self.add("Konu", ctk.CTkComboBox(self.body, values=[], height=32, font=font(13),
                                                                                    dropdown_font=font(12)), below=0)
        self.subject_hint = self.hint("")
        question = self.textbox("question", "Araştırma sorusu", inv.get("question"), 120)
        self.first = question if self.focus_question else title
        self._refresh_subjects(initial=True)
        if inv.get("goal"):
            # Dedektif Oyunu vakası: soru ve cevap konuya göre seçildiği için konu değiştirilemez
            kinds.enable(False)
            self.subject_box.configure(state="disabled")
            self.subject_hint.configure(text="Vakada konu değiştirilemez (soru ona göre seçildi).")

    # ------------------------------------------------------------------
    def _subject_options(self, kind):
        """Seçilebilecek konular: {görünen ad: id}"""
        if kind == "character":
            return {c["name"]: c["id"] for c in self.data.characters.all()}
        if kind == "event":
            return {f"{e['title']} ({self.data.event_period(e)})": e["id"]
                    for e in self.data.search_events(sort="year")}
        return {}

    def _refresh_subjects(self, initial=False):
        kind = KIND_BY_LABEL.get(self.fields["kind"].get(), "")
        self.options = self._subject_options(kind)
        selected = next((name for name, ref in self.options.items() if ref == self.start_id), "") if initial and kind == self.start_kind else ""
        self.subject_box.configure(values=list(self.options), state="normal")
        self.subject_box.set(selected)
        self.subject_box.configure(state="normal" if kind else "disabled")
        self.subject_hint.configure(text="Listeden seçin veya adını yazın." if kind else
                                    "Genel dosyada kanıtları kanıt panosundan kendiniz eklersiniz.")

    def _selected_subject(self, kind):
        text = self.subject_box.get().strip()
        if not kind or not text:
            return ""
        if text in self.options:
            return self.options[text]
        # Yazılan ad listedekilerle (Türkçe karakter ve büyük/küçük harf farkı gözetmeden) eşleşiyor mu?
        wanted = normalize_text(text)
        for name, ref in self.options.items():
            if normalize_text(name) == wanted or normalize_text(name.split(" (")[0]) == wanted:
                return ref
        return None

    def save(self):
        form = self.values()
        kind = KIND_BY_LABEL.get(form["kind"], "")
        subject_id = self._selected_subject(kind)
        if subject_id is None:
            self.problem(f"'{form['subject']}' bulunamadı. Lütfen listeden seçin.")
            return
        form = {"title": form["title"], "question": form["question"], "subject_kind": kind, "subject_id": subject_id}
        saved = self.attempt(lambda: self.data.update_investigation(self.investigation["id"], form) if self.investigation
                             else self.data.create_investigation(form))
        if saved:
            self.finish(saved)
