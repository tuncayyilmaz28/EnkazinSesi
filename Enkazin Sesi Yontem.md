# Yöntem

**Enkazın Sesi - LoRa Tabanlı SOS ve Bina İzleme Sistemi** projesinde mühendislik tasarım süreci izlenmiştir. Kolon sensörlerinden ve mobil cihazlardan gelen verileri yerel bir koordinasyon panelinde birleştiren bir prototip tasarlanmış, panel ve üç boyutlu dijital ikiz çalıştırılmıştır. Doğrulamada Altınordu yazılım tatbikatı, örnek seri paketlerle yapılan bütünleşme testi ve birim testleri kullanılmıştır.

## 1. Prototipin tasarımı ve yapımı

Prototip, bina vericisi, SOS aktarım düğümü ve koordinasyon alıcısı olmak üzere üç donanım birimi için tasarlanmıştır. Bu birimlerin görevleri ayrı kart yazılımlarında tanımlanmıştır. Sistemin veri akışı ve kullanılan teknolojiler Şekil 1’de, donanım bileşenlerinin bağlantı düzeni Şekil 2’de gösterilmiştir.

![Teknolojileri gösteren yatay akış şeması](<Enkazin Sesi Akis Semasi.png>)

*Şekil 1. Bina telemetrisi ve mobil SOS akışı. Kesikli oklar, kayıt işlemi tamamlandıktan sonra SOS onayının telefona dönüş yolunu gösterir.*

Bina vericisi için altı MPU6050 sensörünün, TCA9548A kanal seçicinin ayrı I²C kanallarına bağlanması öngörülmüştür. ESP32 yazılımı her sensörü sırayla okur. Kalibrasyon sırasında her kanal için 100 okuma dener ve yeterli sayıda geçerli ölçüm alındığında bunların ortalamasını başlangıç referansı olarak kullanır. Ölçüm döngüsünün hedef periyodu 10 ms’dir. Yazılım, referansa göre ivme ve eğim değişimlerini hesaplayarak bina kimliğini, kolon durumlarını, tepe ivmeyi ve en büyük eğimi içeren bir durum paketi oluşturur. Paket SX1276 üzerinden LoRa ile alıcıya iletilir. Alıcı, LoRa paketlerini USB seri bağlantıyla koordinasyon bilgisayarına aktarır.

SOS birimi, Bluetooth Düşük Enerji (BLE) destekleyen akıllı telefon ve tabletler için ortak bir paket biçimi kullanır. Mobil istemci çağrı kimliğini, varsa GPS koordinatlarını ve konumun ölçüm zamanını gönderir. ESP32 SOS düğümü, çağrıyı kendi düğüm kimliğiyle LoRa üzerinden alıcıya iletecek biçimde programlanmıştır. İlk mobil istemcinin kaynak kodu Android için geliştirilmiştir. iOS istemcisi aynı BLE arayüzünü kullanacak şekilde tasarlanmıştır ve geliştirme kapsamındadır.

![Prototip bağlantı şeması](<Enkazin Sesi Prototip Baglantilari.png>)

*Şekil 2. Akıllı telefon veya tablet, bina vericisi, SOS aktarım düğümü ve koordinasyon alıcısının temsili bağlantı düzeni.*

## 2. Koordinasyon paneli ve dijital ikizin gerçekleştirilmesi

Koordinasyon paneli Python ile geliştirilmiştir. Seri girişten okunan bina paketi kayıtlı bina kimliğiyle eşleştirilir ve panelde ilgili harita noktasına işlenir. Beklenen aralıkta paket gelmediğinde iletişim kaybı ayrı bir göstergeyle belirtilir. SOS paketi alındığında panel çağrıyı kimliğine göre SQLite veri tabanına yazar ve kayıt işlemi tamamlandıktan sonra teslim onayını üretir. Aynı kimlikle gelen tekrar iletim, ikinci bir çağrı kaydı oluşturmaz. Panel, telefon konumunu ölçüm saatiyle gösterir. Telefon konumu bulunmadığında çağrıyı kayıtlı bina düğümü koordinatıyla eşleştirir.

Dijital ikiz için altı kolonlu, döndürülebilir bir betonarme kesit modellenmiştir. Her kolon, veri paketindeki karşılık gelen kolon kimliğine bağlanmış ve bildirilen durum model üzerinde renkli etiketle gösterilmiştir. Bina düzeyindeki tepe ivme ve en büyük eğim, örnekler ilerledikçe grafiklere işlenir. Zaman kaydırıcısı ile oturumdaki bir önceki duruma gidildiğinde kolon etiketleri o kayda göre güncellenir. Canlı görünüme dönüldüğünde son durum yeniden gösterilir.

## 3. Veri toplama araçları, deney ve gözlem düzenekleri

Yazılım tatbikatı, Ordu’nun Altınordu ilçesindeki Şarkiye, Düz, Bahçelievler, Akyazı ve Subaşı mahallelerini temsil eden beş bina noktasıyla yürütülmüştür. Veri kaynağı olarak yazılımın ürettiği örnek bina paketleri ve iki örnek SOS çağrısı kullanılmıştır. Tatbikat sırasıyla başlangıç ölçümü, sarsıntı, hasar ve cihaz kaybı ile sarsıntı sonrası aşamalarında çalıştırılmıştır. Her aşamada harita işaretleri, öncelik listesi ve sinyal kaybı göstergesi gözlenmiştir. Şarkiye örneği açılarak kolon renkleri ve grafikler incelenmiş, modelin döndürülmesi, geçmiş bir kaydın seçilmesi ve güncel görünüme dönülmesi sınanmıştır.

![Koordinasyon paneli ekran görüntüsü](<Enkazin Sesi Panel Ekrani.png>)

*Şekil 3. Altınordu yazılım tatbikatında hasar ve cihaz kaybı aşamasındaki koordinasyon paneli.*

![Üç boyutlu dijital ikiz ekran görüntüsü](<Enkazin Sesi Dijital Ikiz Ekrani.png>)

*Şekil 4. Çalışan uygulamada Şarkiye örneğinin üç boyutlu dijital ikizi. Kolon durumları ve grafikler tatbikat verisinden üretilmiştir.*

Seri giriş testinde, alıcının göndermesi beklenen SOS paketleri doğrudan panele verilmiştir. Aynı çağrı kimliğiyle iki paket gönderilerek veri tabanındaki benzersiz kayıt sayısı ve seri porta yazılan onay denetlenmiştir. Konumu olmayan örneğin bina düğümüyle, eski konum içeren örneğin ise ölçüm zamanı ile birlikte son bilinen telefon konumu olarak gösterilmesi kontrol edilmiştir. Veri toplama araçları olarak olay günlüğü, SQLite kayıtları ve uygulama ekran görüntüleri kullanılmıştır.

![SOS kayıtları ekran görüntüsü](<Enkazin Sesi SOS Ekrani.png>)

*Şekil 5. SOS ekranında bina düğümü konumu ve son bilinen telefon konumu örnekleri.*

## 4. Verilerin analiz yöntemi

Yazılım testlerinde, her senaryo için önceden tanımlanan beklenen çıktı, uygulamanın ürettiği çıktı ile karşılaştırılmıştır. Kontrol ölçütleri kolon durumlarının senaryoyla eşleşmesi, veri kesintisinin işaretlenmesi, SOS’un doğru konum kaynağıyla gösterilmesi, aynı çağrının tek kayıt oluşturması ve teslim onayının kayıt sonrasında üretilmesidir. Birim testleri Python test takımıyla, verici yazılımındaki hasar sınıflandırma mantığı ise C++ test takımıyla sınanmıştır.

Fiziksel telefon–ESP32–LoRa bağlantısı için ayrı bir saha deneyi tasarlanmıştır. Bu deneyde mesafe, fiziksel engel ve eş zamanlı bina telemetrisi değiştirilecek, aynı karşılaştırma içindeki radyo ayarları sabit tutulacaktır. Panele kaydedilen benzersiz çağrı sayısının gönderilen benzersiz çağrı sayısına oranı **SOS teslim oranı** olarak hesaplanacaktır. Gönderimden telefonda onayın görünmesine kadar geçen sürenin ortancası **teslim onayı gecikmesi** olarak raporlanacaktır. Onaysız denemeler ayrıca sayılacaktır. Fiziksel kapsama ve gecikme ölçümleri saha doğrulaması kapsamındadır.
