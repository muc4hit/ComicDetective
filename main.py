r"""
ComicDetective — Çizgi Roman Araştırma ve Keşif Platformu
=========================================================
Programı başlatmak için masaüstündeki ya da proje klasöründeki "ComicDetective Ofis"
kısayoluna (paylaşılan klasörde ComicDetective.exe'ye) çift tıklayın ya da proje klasöründe:

    .venv\Scripts\python.exe main.py

İlk kurulum (bir kez):

    python -m venv .venv
    .venv\Scripts\python.exe -m pip install -r requirements.txt

Bu dosya sadece üç iş yapar:
  1) Hata günlüğünü (data/logs/app.log) ayarlar
  2) Verileri yükler (DataManager — dört veri yapısı burada oluşturulur)
  3) Ana pencereyi açar
"""

import logging
import os
import platform
import sys
import threading

if __name__ == "__main__" and "--matbaa" in sys.argv:       # hazır program (exe) kendini ikinci kez, penceresiz açtı: bkz. page_press.py
    from app.core import page_press
    page_press.serve()
    sys.exit()

# customtkinter açılırken Windows'un sürümünü sorar ve yanıt ~40 ms sürer: soru şimdi sorulur, tkinter yüklenirken yanıtlanır
threading.Thread(target=platform.uname, daemon=True).start()

from tkinter import messagebox  # noqa: E402

import customtkinter as ctk  # noqa: E402

from app import config  # noqa: E402


def setup_logging():
    config.ensure_folders()
    handlers = [logging.FileHandler(os.path.join(config.LOG_DIR, "app.log"), encoding="utf-8")]
    if sys.stdout is not None:      # Kısayolla (pythonw, konsolsuz) açılınca stdout yoktur
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                        handlers=handlers)


def main():
    setup_logging()
    ctk.set_appearance_mode("dark")
    ctk.set_default_color_theme("dark-blue")

    # İçe aktarmalar burada: bir modülde hata varsa aşağıdaki mesaj kutusu gösterilebilsin
    try:
        from app.core import images
        from app.core.data_manager import DataManager
        data = DataManager()
        from app.ui.office import RoomPage
        if data.setting("start_page") == "room":     # odanın ilk karesi, arayüzün kalanı yüklenirken açılır
            RoomPage.look_ahead(data.setting("ui_scale"))
        from app.ui.main_window import MainWindow
    except Exception as error:   # Açılışta beklenmeyen hata: kullanıcıya anlaşılır mesaj
        logging.exception("Program başlatılamadı")
        messagebox.showerror("ComicDetective başlatılamadı",
                             f"{error}\n\nAyrıntılar: data/logs/app.log")
        return

    app = MainWindow(data, defer_page=True)
    images.warm_up(data.characters.all())        # Portreler arka planda hazırlansın
    app.mainloop()


if __name__ == "__main__":
    main()
