# 🏢 QuakeTech - LoRa Tabanlı Deprem & Yapı Sağlığı İzleme Sistemi

<div align="center">

![Python](https://img.shields.io/badge/Python-3.9+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![ESP32](https://img.shields.io/badge/Hardware-ESP32-E7352C?style=for-the-badge&logo=espressif&logoColor=white)
![LoRa](https://img.shields.io/badge/Wireless-LoRa%20868MHz-00599C?style=for-the-badge)
![CustomTkinter](https://img.shields.io/badge/GUI-CustomTkinter-1f538d?style=for-the-badge)
![License](https://img.shields.io/badge/License-MIT-green?style=for-the-badge)

<p align="center">
  <b>Deprem anında binaların kolon hasarını, sarsıntı seviyesini ve yıkılma durumunu gerçek zamanlı tespit eden LoRa tabanlı kablosuz telemetri ve harita takip sistemi.</b>
</p>

</div>

---

## 📌 Proje Hakkında

**QuakeTech**, deprem ve yapısal afet durumlarında hücresel şebekeler veya internet altyapısı çökse dahi binaların sağlık durumunu kablosuz **LoRa (Long Range)** teknolojisi ile afet koordinasyon merkezine aktaran uçtan uca bir IoT & Masaüstü takip platformudur.

Bina üzerindeki her bir taşıyıcı kolona yerleştirilen MPU6050 sensörleri aracılığıyla sarsıntı şiddeti ve eğilme açıları (vektörel tilt açısı) hesaplanır. Kritik eşik aşıldığında veya yıkılma tespit edildiğinde sistem mühürleme (latching) mekanizması ile durumu kaydeder ve alıcı ağ geçidine (Gateway) iletir. Alınan veriler modern **CustomTkinter** masaüstü uygulamasında canlı harita ve 2D kolon krokisi üzerinde renk kodlarıyla görüntülenir.

---

## 🏗️ Sistem Mimarisi

```
 [Kolon 1..6: MPU6050]
          │  (I2C)
          ▼
   [TCA9548A Multiplexer (0x70)]
          │
          ▼
   [ESP32 Verici Düğüm (Sender Node)]
          │
          ▼  (LoRa 868MHz / JSON)
          ▲
   [ESP32 Alıcı Ağ Geçidi (Receiver Gateway)]
          │  (USB Serial 115200 Baud)
          ▼
 [Python CustomTkinter Dashboard & Harita]
```

---

## ✨ Temel Özellikler

- **Kablosuz ve Bağımsız İletişim (LoRa):** GSM/İnternet bağlantısına ihtiyaç duymadan uzun menzilli RF iletimi (868 MHz).
- **Çoklu Kolon Takibi (TCA9548A & MPU6050):** Tek bir ESP32 üzerinden 6 farklı kolondan eşzamanlı ivme ve açı telemetrisi.
- **Yıkılma Mühürlemesi (Latching Mechanism):** Kolon yıkılma eşiğini (ör. >45°) aştığında sensör kopsa dahi durum "Yıkıldı" olarak mühürlenir ve veri kaybı önlenir.
- **Asenkron İletim (CSMA Benzeri):** Çakışmaları önlemek için rastgele gecikmeli (random backoff) paket iletimi.
- **Görsel Masaüstü Dashboard:**
  - İnteraktif Harita Entegrasyonu (OpenStreetMap, Google Normal, Google Satellite).
  - Bina bazında 2D kolon yerleşim krokisi (Normal=Yeşil, Sallantı=Turuncu, Yıkıldı=Kırmızı, Veri Yok=Gri).
  - Canlı olay günlüğü (Live Log).
  - Çevrimdışı/Simülasyon test modu.
- **Seri Port Monitörü:** Bağlı tüm COM portlarını eşzamanlı dinleyen çok iş parçacıklı (multithreaded) analiz aracı.

---

## 🔌 Donanım ve Pin Bağlantıları

### ESP32 Pinout (LoRa SX1278 - SPI)
| ESP32 Pin | LoRa Modül Pini | Açıklama |
|---|---|---|
| `GPIO 18` | SCK | SPI Clock |
| `GPIO 19` | MISO | SPI Master In Slave Out |
| `GPIO 23` | MOSI | SPI Master Out Slave In |
| `GPIO 5`  | NSS / CS | Çip Seçimi |
| `GPIO 14` | RST | Reset |
| `GPIO 26` | DIO0 | Kesme Pini |

### ESP32 I2C Bağlantıları (Sender Node)
| ESP32 Pin | Modül / Sensör | Açıklama |
|---|---|---|
| `GPIO 21` | TCA9548A SDA | I2C Veri Hattı |
| `GPIO 22` | TCA9548A SCL | I2C Saat Hattı |

---

## 📂 Dosya Yapısı

```bash
QuakeTech/
├── .gitignore                     # Git tarafından izlenmeyecek dosyalar
├── README.md                      # Proje dokümantasyonu
├── QuakeTech_Dashboard.py         # CustomTkinter harita ve kontrol paneli
├── monitor_network.py             # Çoklu seri port izleme aracı
├── debug_marker.py                # Harita bileşeni test betiği
├── Sender_Node/
│   └── Sender_Node.ino            # ESP32 Verici yazılımı (Sensörler + LoRa)
└── Receiver_Gateway/
    └── Receiver_Gateway.ino       # ESP32 Alıcı yazılımı (LoRa + Serial köprü)
```

---

## 🚀 Kurulum ve Çalıştırma

### 1. Gereksinimler

Python 3.9 veya daha güncel bir sürüm gereklidir. Gerekli kütüphaneleri yükleyin:

```bash
pip install customtkinter tkintermapview pyserial
```

### 2. Donanım Yazılımlarının Yüklenmesi (Arduino IDE)

Arduino IDE üzerinde aşağıdaki kütüphanelerin yüklü olduğundan emin olun:
- **LoRa** (Sandeep Mistry)
- **ArduinoJson** (Benoît Blanchon)
- **Wire** & **SPI** (Dahili)

1. `Sender_Node/Sender_Node.ino` dosyasını verici ESP32 kartına yükleyin.
2. `Receiver_Gateway/Receiver_Gateway.ino` dosyasını bilgisayara bağlı alıcı ESP32 kartına yükleyin.

### 3. Masaüstü Panelini Başlatma

Alıcı ESP32 bilgisayara USB ile bağlıyken arayüzü başlatın:

```bash
python QuakeTech_Dashboard.py
```

- Açılan panelde alıcının bağlı olduğu **COM Portunu** seçip **"Bağlan"** butonuna tıklayın.
- Harita Ordu’nun Altınordu ilçe merkezinde açılır. Tatbikat, Şarkiye, Düz,
  Bahçelievler, Akyazı ve Subaşı mahallelerindeki yaklaşık merkez noktalarını kullanır.
- Donanım olmadan **Tatbikatı başlat** düğmesiyle başlangıç ölçümü, sarsıntı,
  hasar ve cihaz kaybı ile sarsıntı sonrası aşamalarını izleyebilirsiniz.
  Tatbikatın bina kayıtları bellekte tutulur ve gerçek telemetri kaydına yazılmaz.
- Panel, bina listesini müdahale önceliğine göre sıralar. **Kritik** filtresi
  hasar veya yıkılma sinyali bildiren binaları, **Sinyal yok** filtresi
  beklenen paketleri göndermeyen binaları gösterir. **Konumsuz** filtresi
  koordinatı henüz girilmemiş kayıtları bulur.
- Haritada veya listede bir bina seçerek **Dijital ikiz** ekranını açın.
  Ekran altı kolonun şematik durumunu, bina düzeyindeki tepe ivmeyi, en büyük
  eğimi ve varsa bağlantı ölçümlerini gösterir. Kaydırıcıyla bu oturumun son
  120 durum örneği arasında gezebilir, **Canlıya dön** ile yeni paketleri
  izleyebilirsiniz. Tatbikat geçmişi ayrı tutulur. Kolon yerleşimi şematiktir.
- Harita, varsa `harita/offline_tiles.db` dosyasındaki önceden hazırlanmış
  karoları kullanır. Bu dosya olmadan harita zemini internet gerektirir.
  Bina listesi ve seri porttan LoRa takibi yerel olarak çalışır.
- macOS'ta pencere beyaz kalırsa Tk 8.6 içeren bir Python kurulumu kullanın.
  Arayüz, Python 3.13 ve Tk 8.6 ile doğrulandı.

---

## 📡 Veri Paketi Formatı (JSON Telemetri)

Verici düğüm tarafından LoRa üzerinden yayınlanan JSON paketi yapısı:

```json
{
  "id": "B05",
  "s": "S",
  "a": 2.45,
  "cols": ["N", "N", "S", "N", "Y", "N"]
}
```

- **`id`**: Bina Kimliği (ör. `B05`)
- **`s`**: Bina Genel Durumu (`N`: Normal, `S`: Sallantı, `Y`: Yıkıldı)
- **`a`**: Maksimum Hissedilen İvme Sapması ($m/s^2$)
- **`cols`**: 6 Taşıyıcı Kolonun Durum Dizisi (`N`, `S`, `Y`, `K`: Bağlantı Yok)

---

## 👥 Katkıda Bulunma

1. Bu depoyu çatallayın (Fork).
2. Yeni bir özellik dalı oluşturun (`git checkout -b feature/yeni-ozellik`).
3. Değişikliklerinizi kaydedin (`git commit -m 'feat: yeni ozellik eklendi'`).
4. Dalınıza gönderin (`git push origin feature/yeni-ozellik`).
5. Bir Çekme İsteği (Pull Request) açın.

---

## 📄 Lisans

Bu proje [MIT](LICENSE) lisansı altında korunmaktadır.

## Şebeke dışı SOS prototipi

Telefon, yakındaki **SismoAg SOS** düğümüne Bluetooth LE ile bir SOS yazar.
Ayrı bir ESP32 + SX1276 düğümü mesajı LoRa ile **Receiver_Gateway** kartına iletir.
Panel mesajı yerel SQLite dosyasına kaydedip teslim onayını geri gönderir.
GPS verisi yoksa panel, düğüm kimliğini kayıtlı bina konumuyla eşleştirir.

1. **Panelde** ilgili binayı ve koordinatını kaydedin. `Sos_Bridge/Sos_Bridge.ino`
   içindeki `NODE_ID` aynı bina kimliği olmalıdır.
2. PlatformIO ile **gateway** ve **sos_bridge** ortamlarını derleyin.
   Yazılımları iki ayrı ESP32 karta yükleyin. Her iki kart aynı radyo
   ayarlarını ve pin eşlemesini kullanır. Mevcut sensör vericisi üçüncü kartta çalışır.
3. **Android Studio** ile `android-sos` klasörünü açın. JDK 17 ve Android
   SDK 35 ile derleyip Android 12 veya üzeri bir telefona kurun.
4. Panelde alıcı seri portuna bağlanın. Telefonda Bluetooth açıkken
   **SOS gönder** düğmesine basın. **SOS** kutusu, harita işaretini ve
   konum kaynağını gösterir. Önce mobil veri ve Wi-Fi kapalı, ardından
   konum izni kapalı bir telefonla ayrı ayrı deneyin.

Güncel konum, panelin alım saatinden en fazla 120 saniye önce ölçülmüş
telefon konumudur. Daha eski ölçüm son bilinen konum olarak saat bilgisiyle
gösterilir. Düğüm konumu binayı işaretler. Teslim onayı koordinasyon
panelindeki kaydı doğrular. Tatbikat düğmesi, Altınordu senaryosunda
donanımsız iki örnek SOS gösterir.

### BLE test paketi

Hizmet UUID'si `6a510001-7e5d-4e9d-a86b-3e9d49250001`. Aynı UUID'nin
`0002` son eki yazma, `0003` son eki durum karakteristiğidir. 20 baytlık
yazma verisi sırasıyla 8 bayt rastgele kimlik, little-endian int32 enlem
× 10⁷, little-endian int32 boylam × 10⁷ ve little-endian uint32 Unix
saniyesinden oluşur. Konum yoksa son 12 bayt sıfırdır. Laboratuvar örneği
`0123456789abcdef000000000000000000000000`. Durum 1 ASCII harf ve
16 haneli kimliktir. `D` panel kaydını, `P` beklemeyi, `B` meşgul düğümü,
`F` onaysız deneme sonunu belirtir. Android uygulaması aynı kimlikle tekrar
dener. Düğüm aynı anda bir SOS işler ve tekrarları 75 saniye aralıklarla gönderir.

Bu sürüm kontrollü tatbikat prototipidir. BLE ve LoRa akışında kriptografik
kimlik doğrulama ve şifreleme bulunmaz. Gerçek kişi konumları yerine örnek
koordinatlarla test edin. Saha kullanımı için kapsama, enerji, yük altında
teslim ve güvenlik doğrulaması gerekir.
