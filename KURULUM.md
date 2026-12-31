# SigortaPro · PyQt5

## Windows'ta çalıştırma

ZIP dosyasının tamamını yeni, yazılabilir bir klasöre çıkarın. Önceki projenin üzerine çıkarmayın. Bilgisayarda Python 3 kurulu olmalı. Python 3.11 veya 3.12 kullanabilirsiniz.

1. `Baslat.bat` dosyasına çift tıklayın. PyQt5 zaten kuruluysa doğrudan uygulama açılır. Eksikse başlatıcı ilk çalıştırmada proje klasöründe bir `.venv` oluşturup PyQt5'i internetten kurar.
2. Sol menüden sayfaları seçin. Müşteriler ve Poliçeler tablolarında kaydı düzenlemek için satıra çift tıklayın.
3. Ayarlar bölümünden kullanılan veritabanı yolunu görebilir ve yedek alabilirsiniz.

Terminal kullanıyorsanız `Main.py` dosyasının bulunduğu dizinde aşağıdaki komutlar da çalışır.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe Main.py
```

## Qt Designer

Uygulamayı çalıştırmak için Qt Designer kurulumu gerekmez. Formları düzenlemek için Qt 5 Designer'da **File → Open** ile `MainWindow.ui` dosyasını açın. Nesne ağacında `stack` adlı QStackedWidget'ı seçin. Özellikler panelinde `currentIndex` değerini 0 ile 8 arasında değiştirerek her sayfayı görebilirsiniz. İlk sayfa Dashboard, son sayfa Ayarlar'dır.

| Form | İşlev |
|---|---|
| MainWindow.ui | Ana pencere ve dokuz bölüm |
| Client.ui | Müşteri |
| Policy.ui | Poliçe ekleme, düzenleme ve yenileme |
| Quote.ui | Teklif |
| QuoteStatus.ui | Teklif durumu |
| Conversion.ui | Tekliften poliçe oluşturma |
| Payment.ui | Ödeme |
| Company.ui | Sigorta şirketi |
| CommissionRule.ui | Komisyon oranı |

Python kodu her açılışta formları `uic.loadUi()` ile yükler. Değişikliği kaydettikten sonra programı yeniden başlatın. Kodun kullandığı `objectName` değerlerini, tablo sütun sırasını ve aynı dizindeki `.svg` simgelerini koruyun. Designer önizlemesinde gerçek kayıtlar, hatırlatmalar ve grafik görünmez. Bunlar uygulama çalışırken yüklenir.

## Dosyalar ve kayıtlar

`Main.py` ana pencereyi açar. `pages.py` içindeki `connect_ui()` butonların tıklama sinyallerini fonksiyonlara bağlar. `dialogs.py` form pencerelerini yükler. `database.py` SQLite sorgularını yürütür. `utils.py` tarih, sayı, para biçimi ve durum işlemlerini içerir.

Program kendi klasöründeki `sigorta.db` dosyasını kullanır. Dosya yoksa ilk çalıştırmada yeni bir veritabanı oluşturur. İki farklı proje klasörüne girilen kayıtlar kendiliğinden eşitlenmez. Yedek için çalışırken Ayarlar → Şimdi Yedekle seçeneğini kullanın. Açık veritabanının yalnızca .db dosyasını taşımak son kayıtları dışarıda bırakabilir.

GitHub'a yalnızca Python dosyalarını, `.ui` ve `.svg` dosyalarını, bu kılavuzu, `requirements.txt`, `Baslat.bat` ve `.gitignore` dosyalarını yükleyin. Veritabanı, günlük, CSV ve yedek dosyalarını paylaşmayın.
