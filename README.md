# 🛡️ SigortaPro – Sigorta Acente Takip Sistemi

SigortaPro, sigorta acentelerinin müşteri, teklif, poliçe, tahsilat ve komisyon kayıtlarını tek bir masaüstü uygulamasında yönetmesini sağlar. Ana ekranda yaklaşan yenilemeler ve yıllık prim dağılımı görülebilir.

![SigortaPro yönetim paneli](dashboard.png)

## Özellikler

- Müşteri kayıtlarını düzenleme ve müşteriye ait poliçeleri listeleme
- Teklifleri karşılaştırma ve kabul edilen teklifi poliçe kaydına dönüştürme
- Otomatik poliçe numarası oluşturma, poliçe düzenleme ve yenileme
- Yaklaşan ve geciken yenilemeleri filtreleme, risk altındaki primi hesaplama
- Kısmi ödemeleri kaydetme ve kalan bakiyeyi hesaplama
- Şirket ve sigorta türüne göre komisyon oranı tanımlama ve ödeme durumunu izleme
- Tarih aralığına göre raporlama, CSV dışa aktarma ve veritabanını yedekleme

## Kullanılan teknolojiler

Uygulama Python ve PyQt5 ile çalışır. Qt Designer ile düzenlenebilen dokuz `.ui` dosyasını `uic.loadUi()` ile yükler. Kayıtlar yerel bir SQLite veritabanında tutulur. Sigorta şirketlerine ait teklifler elle girilir.

## Kurulum ve çalıştırma

Windows'ta Python 3.11 veya 3.12 kuruluysa **Code → Download ZIP** ile projeyi indirin. Arşivin tamamını yeni bir klasöre çıkarıp `Baslat.bat` dosyasını açın. PyQt5 eksikse başlatıcı ilk açılışta internet üzerinden kurar.

Terminalden çalıştırmak için proje klasöründe aşağıdaki komutları kullanabilirsiniz.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe Main.py
```

İlk açılışta uygulama kendi klasöründe `sigorta.db` oluşturur. Görsellerdeki örnek müşteri kayıtları depoya dahil edilmemiştir.

## Arayüz ve kod yapısı

| Dosya | Görevi |
|---|---|
| [Main.py](Main.py) | Uygulamayı başlatır ve ana pencereyi yükler. |
| [MainWindow.ui](MainWindow.ui) | Ana pencereyi ve dokuz sayfayı içerir. |
| [pages.py](pages.py) | Butonları, tabloları ve ekran güncellemelerini yönetir. |
| [dialogs.py](dialogs.py) | Kayıt ve düzenleme pencerelerini yükler. |
| [database.py](database.py) | SQLite sorgularını ve kayıt işlemlerini yürütür. |
| [utils.py](utils.py) | Tarih, para ve poliçe durumu işlemlerini içerir. |

Qt Designer'da ana formu açtıktan sonra `stack` bileşeninin `currentIndex` değerini 0 ile 8 arasında değiştirerek sayfalar arasında geçiş yapabilirsiniz. Diğer formlar için [kurulum ve düzenleme kılavuzuna](KURULUM.md) bakabilirsiniz.

## Ekran görüntüleri

### Müşteriler

![Müşteri listesi](musteriler.png)

### Poliçe yenilemeleri

![Yenileme takvimi ve poliçe detayı](yenilemeler.png)

### Tahsilat ve ödeme takibi

![Ödeme geçmişi](tahsilat.png)

### Raporlar

![Sigorta türüne ve şirkete göre prim dağılımı](raporlar.png)

### Ayarlar

![Sigorta şirketleri ve komisyon oranları](ayarlar.png)

## Geliştirici

**[Gökay Yılmaz](https://github.com/gokayyilmaz61)**  
Kütahya Dumlupınar Üniversitesi  
Yazılım Mühendisliği  
Görsel Programlama Dönem Projesi · 2026–2027
