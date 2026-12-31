"""
event_form.py — Yeni olay ekleme / olay düzenleme penceresi (iskeleti: form.py).

Girişler app/core/validators.py içindeki validate_event ile kontrol edilir.
Hatalı girişte pencere kapanmaz; hatalar üstte kırmızı yazılır.
İlgili çizgi romanlar, kütüphanedeki kayıtlardan onay kutularıyla seçilir.
"""

from app import config
from app.ui.dialogs.form import CheckList, FormDialog


class EventFormDialog(FormDialog):
    def __init__(self, app, event=None, on_saved=None):
        self.event = event                       # None ise yeni olay
        super().__init__(app, "Olayı Düzenle" if event else "Yeni Olay", (760, 820), (640, 560), on_saved)     # on_saved(olay, bulunamayan_isimler)

    def build(self):
        e = self.event or {}
        self.frame("Olayı Düzenle" if self.event else "Yeni Olay Ekle", "* işaretli alanlar zorunludur. Karakter adlarını virgülle ayırın.")
        self.first = self.entry("title", "Olay adı *", e.get("title"))
        self.choice("universe", "Evreni *", config.UNIVERSES, e.get("universe"))
        self.entry("publisher", "Yayınevi", e.get("publisher"))
        self.entry("year", "Başlangıç yılı *", e.get("year"), "Yayına başladığı yıl. 'Yayın tarihine göre' sıralamada kullanılır.")
        self.entry("end_year", "Bitiş yılı", e.get("end_year") if e.get("end_year") != e.get("year") else "")
        self.entry("story_order", "Hikâye sırası", e.get("story_order"),
                   "Evren içindeki kronolojik sıra (1, 2, 3…). 'Hikâye sırasına göre' sıralamada kullanılır.")
        self.entry("issues", "Sayılar", e.get("issues"), "Ör. Civil War #1–7")
        self.entry("creators", "Yazar / çizerler", e.get("creators"))
        self.entry("characters", "İlgili karakterler", ", ".join(self.data.character_name(c) for c in e.get("characters", [])),
                   "Ansiklopedide bulunan isimler olaya bağlanır.")
        self.textbox("description", "Açıklama", e.get("description"), 110)
        self.textbox("consequences", "Sonuçları / etkisi", e.get("consequences"), 80)
        comics = [(c["id"], f"{self.data.comic_display_title(c)}  ({c.get('year') or '—'})") for c in self.data.search_comics(sort="year")]
        self.fields["comics"] = self.add("İlgili çizgi romanlar", CheckList(self.body, comics, e.get("comics", [])))

    def save(self):
        form = self.values()
        result = self.attempt(lambda: self.data.update_event(self.event["id"], form) if self.event else self.data.add_event(form))
        if result:
            self.finish(*result)
