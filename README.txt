COMICDETECTIVE
Çizgi roman araştırma ve keşif programı: 3B bir dedektif ofisi.
Windows 10 / 11 (64 bit) içindir.

Programı iki yoldan açabilirsiniz. Yalnızca kullanmak istiyorsanız 1. yol yeterlidir.


1) KURULUMSUZ: ComicDetective.exe
---------------------------------
  1. Klasör zip olarak geldiyse önce tamamını bir yere çıkarın.
  2. ComicDetective.exe dosyasına çift tıklayın.

Python ya da başka bir şey kurmanız gerekmez.

- GitHub'dan yalnızca kodu indirdiyseniz klasörde ComicDetective.exe yoktur. Hazır programı
  sayfanın "Releases" bölümündeki ComicDetective-Windows.zip dosyasından indirin.

- Windows "Kişisel bilgisayarınızı korudu" uyarısı gösterebilir. Bunun nedeni programın
  dijital imzasının olmamasıdır. Açmak için "Ek bilgi" > "Yine de çalıştır".
- ComicDetective.exe'yi klasörden tek başına çıkarmayın: _internal, assets ve data
  klasörleri yanında durmalıdır. Masaüstünden açmak isterseniz exe'ye sağ tıklayıp
  kısayol oluşturun ve kısayolu taşıyın.
- Klasörü "Program Files" içine koymayın: program kayıtlarını kendi klasörüne yazar.


2) KENDİ KURULUMUNUZ: Python ile
--------------------------------
Kodu incelemek ya da değiştirmek isteyenler için.

  1. Python 3.12 kurun (python.org). Kurulumda "Add python.exe to PATH" kutusunu işaretleyin.
  2. Bu klasörde bir komut penceresi açın (Dosya Gezgini'nin adres çubuğuna cmd yazıp Enter).
  3. Bir kez şu iki komutu çalıştırın (internet gerekir):

         python -m venv .venv
         .venv\Scripts\python.exe -m pip install -r requirements.txt

  4. Programı açmak için:

         .venv\Scripts\python.exe main.py

Testleri çalıştırmak için (birkaç dakika sürer):

         .venv\Scripts\python.exe -m unittest discover -s tests


KLASÖRDE NE VAR?
----------------
  ComicDetective.exe   Hazır program
  _internal            Hazır programın parçaları (elle kurulumda kullanılmaz)
  main.py, app         Programın kaynak kodu
  requirements.txt     Elle kurulumda yüklenecek paketlerin listesi
  assets               Yazı tipleri, simge ve 3B odanın resimleri
  data                 Hazır veriler, görseller ve kendi kayıtlarınız
  docs                 Teknik anlatım (mimari, veri yapıları, kararlar)
  tests                Otomatik testler
  tools                3B odanın resimlerini üreten kod

Favorileriniz, notlarınız ve okuma geçmişiniz data\db klasöründe tutulur; internete
hiçbir şey gönderilmez. İki yol da aynı data klasörünü kullanır.

Çizgi roman dosyaları ve Doom videosu yalnızca ComicDetective-Windows.zip içindedir; GitHub'ın kod
sayfasında yoktur (dosyalar çok büyük). Kendi PDF ya da görsellerinizi de programdaki Kütüphane
bölümünden yükleyebilirsiniz.

Sorun olursa ayrıntılar data\logs\app.log dosyasına yazılır.
