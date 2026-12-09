# Transcript Simulator

Plays an English transcript as if it were spoken **into your microphone** (through a virtual
audio cable), and optionally speaks the other party **through your speakers** — for testing
dictation, ambient-scribe and telehealth apps (web or desktop) with repeatable audio.

- TTS: [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) — free, open source, runs fully
  **offline**; transcripts never leave the machine.
- Virtual microphone: [VB-Audio Virtual Cable](https://vb-audio.com/Cable/) (donationware,
  downloaded from the official site during setup — not redistributed here).

## Kurulum

1. [Releases](../../releases/latest) sayfasından `TranscriptSimulator-Setup-x.y.z.exe` dosyasını indirip çalıştırın.
   Yönetici izni gerekmez.
2. "VB-Audio Virtual Cable'ı indir ve kur" seçeneği işaretli kalsın. Windows bir kez yönetici onayı (UAC) ister.
   Kurulumdan sonra varsayılan ses cihazlarınız otomatik olarak eski haline getirilir.
   Kurulum, uygulamanın sesi gönderdiği kablo cihazını ("CABLE Input") **Virtual Microphone** olarak
   yeniden adlandırır. Cihaza daha önce kendiniz bir ad verdiyseniz o ad korunur.
3. İlk açılışta ses modeli bir kez indirilir (~340 MB).
4. Ardından örnek bir doktor-hasta konuşması eklenir ve **uygulama turu** başlar. Tur, ana pencereyi ve transcript
   editörünü bu örnek üzerinden adım adım anlatır. Örneğin sesi tur sırasında bilgisayarınızda üretilir; kurulum
   dosyasında ses yoktur. Tura sonradan **⋯ → Show tutorial** ile tekrar ulaşabilirsiniz.

Güncellemeler: **Yardım → Güncellemeleri denetle**. Uygulama açılışta da günde iki kez kendisi kontrol eder.
Yeni sürüm indirilir, sessizce kurulur ve uygulama yeniden açılır. Kayıtlarınız korunur.

## Test edilen uygulamada ayarlar

| Ne | Nereden |
|---|---|
| Mikrofon | **CABLE Output (VB-Audio Virtual Cable)** seçin. Web uygulamasında adres çubuğundaki 🔒 → Site ayarları → Mikrofon; masaüstü uygulamasında kendi ses ayarlarından. |
| Karşı taraf | 🔊 Hoparlör kanalındaki satırlar seçilen hoparlörden çalar. Test uygulaması karşı tarafı sistem sesinden (loopback ya da sekme sesi) alıyorsa bunları duyar. |

> **Aynı odadaki iki kişiyi** simüle etmek isterseniz, yani her iki ses de mikrofondan gelecekse, iki konuşmacıyı da 🎤 Mikrofon kanalına alın.

## Kullanım

1. **＋ Yeni** → transcript'i yapıştırın ya da `.txt` dosyasından yükleyin → **Kaydet ve ses oluştur**.
2. **▶ Oynat**. "Başlamadan önce bekle" süresi boyunca test uygulamasında kaydı başlatın.
3. Bir satıra çift tıklarsanız oynatma o satırdan başlar. Kanal hücresine tıklarsanız o konuşmacının kanalı 🎤/🔊 arasında değişir.

### Arka plan gürültüsü

Editördeki konuşmacı tablosunda her konuşmacı için **Background noise** kutucuğu var. İşaretlenen
konuşmacının satırları çalınırken altına gürültü karışır. Gürültü aynı konuşmacının ardışık satırları
arasında kesilmez, başında ve sonunda yumuşak geçiş olur. Tür ve seviye tablonun altından seçilir,
**▶ Listen** ile önizlenir:

| Tür | Açıklama |
|---|---|
| Crowd chatter | Bekleme salonu / kafe uğultusu (8 sentetik ses + oda yankısı, `tools/make_babble.py`) |
| Fan / air conditioning | Alçak frekanslı uğultu + hafif motor sesi |
| Pink / White noise | Standart test gürültüleri |
| Custom audio file | Kendi kaydınız (WAV/FLAC/OGG/MP3), döngüyle çalınır |

Seviye, o konuşmacının konuşma seviyesine göre **SNR** olarak ayarlanır: 20 dB (hafif), 10, 5, 0 dB (çok yoğun).
Gürültü oynatma sırasında karıştırılır, bu yüzden ayar değiştirmek sesi yeniden üretmeyi gerektirmez.

### Dil

Arayüz varsayılan olarak İngilizce açılır. **Language / Dil** menüsünden Türkçe seçilebilir; değişiklik
uygulama yeniden başlatılınca geçerli olur.

### Transcript formatı

```
Doctor: Good morning. What brings you in today?
Patient: I've had a sharp pain in my lower back.
It gets worse when I bend over.          ← etiketsiz satır önceki konuşmacıya aittir
[pause 3]                                ← 3 saniye sessizlik
[00:01:12] Doctor: Any numbness?         ← zaman damgaları atlanır
Dr. Patel (Endocrinologist):             ← parantezli unvan atlanır, "Dr. Patel" olur
```

- Hiç etiket yoksa metnin tamamı tek konuşmacı olarak mikrofondan okunur.
- `[inaudible]`, `[crosstalk]` gibi köşeli parantez içindeki notlar okunmaz.
- Örnek dosya: `samples/doctor_patient.txt`

### Kayıtlar

- Son **50** transcript, sesleriyle birlikte `%LOCALAPPDATA%\TranscriptSimulator\data` klasöründe saklanır.
  51. kayıt eklenince en eskisi silinir (limit: `storage.py` → `MAX_ITEMS`). Ses dakikası başına ~2,8 MB yer kaplar.
- Kayıtlı bir transcript'i seçip doğrudan **Oynat**'a basabilirsiniz; ses yeniden üretilmez.
- **Düzenle** ile değişiklik yapıp kaydettiğinizde yalnızca değişen satırlar yeniden seslendirilir.

## Geliştirme

```powershell
py install 3.13                      # onnxruntime henüz Python 3.15'i desteklemiyor
py -V:3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py    # model ilk açılışta indirilir
```

| Dosya | İçerik |
|---|---|
| `app.py` | Arayüz (customtkinter), model indirme, güncelleme penceresi |
| `theme.py` | Ceiba Buddy tasarım token'ları (renkler, Inter fontu, buton/kart/alan bileşenleri) |
| `i18n.py` / `noise.py` | İngilizce-Türkçe metinler / arka plan gürültüsü |
| `engine.py` | Transcript ayrıştırma, Kokoro TTS, ses üretimi ve önbellek |
| `player.py` | Cihaz listesi ve kanallara göre oynatma |
| `storage.py` | Kayıtlar ve ayarlar |
| `models.py` / `updater.py` | Model indirme (SHA-256 doğrulamalı) / GitHub Releases'tan güncelleme |
| `installer/` | Inno Setup betiği ve VB-Cable kurulum betiği |
| `tools/` | `make_icon.py` (ikon), `make_babble.py` (kalabalık uğultusu) |
| `build.ps1` | PyInstaller + self-test + Inno Setup → `dist\TranscriptSimulator-Setup-x.y.z.exe` |

## Yeni sürüm yayınlama

```powershell
git tag v1.0.1
git push origin v1.0.1
```

GitHub Actions (`.github/workflows/release.yml`) kurulum dosyasını derler, self-test'i çalıştırır ve
`.exe` + `.sha256` dosyalarıyla bir Release oluşturur. Kurulu uygulamalar bu sürümü otomatik görür.
`version.py` içindeki sürüm build sırasında etiketten alınır, elle değiştirmeye gerek yoktur.
