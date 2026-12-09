"""UI strings in English (default) and Turkish. Use t("key", **fmt)."""
from __future__ import annotations

LANGUAGES = {"en": "English", "tr": "Türkçe"}
_lang = "en"


def set_language(code: str) -> None:
    global _lang
    _lang = code if code in LANGUAGES else "en"


def get_language() -> str:
    return _lang


def t(key: str, **kw) -> str:
    en, tr = STRINGS.get(key, (key, key))
    text = tr if _lang == "tr" else en
    return text.format(**kw) if kw else text


STRINGS: dict[str, tuple[str, str]] = {
    # --- channels / devices
    "route.mic": ("🎤 Microphone", "🎤 Mikrofon"),
    "route.speaker": ("🔊 Speaker", "🔊 Hoparlör"),
    "device.off": ("(Off)", "(Kapalı)"),
    "devices.title": ("Audio devices", "Ses cihazları"),
    "devices.mic": ("🎤 Microphone channel", "🎤 Mikrofon kanalı"),
    "devices.mic_hint": ("Virtual cable — choose \"CABLE Output\" as the mic in the app under test",
                         "Sanal kablo — test uygulamasında mikrofon olarak \"CABLE Output\" seçin"),
    "devices.speaker": ("🔊 Speaker channel", "🔊 Hoparlör kanalı"),
    "devices.speaker_hint": ("The other party — the app under test must capture system audio",
                             "Karşı taraf — test uygulaması sistem sesini dinlemeli"),
    "devices.monitor": ("🎧 Monitor", "🎧 Dinleme"),
    "devices.monitor_hint": ("Optional — hear the whole conversation yourself",
                             "Opsiyonel — tüm konuşmayı siz de duyarsınız"),
    "devices.refresh": ("⟳ Refresh", "⟳ Yenile"),
    "devices.no_cable": ("⚠ VB-Audio Virtual Cable not found. The microphone channel does not work without it.",
                         "⚠ VB-Audio Virtual Cable bulunamadı. Mikrofon kanalı bu kurulmadan çalışmaz."),
    "devices.install_cable": ("Install VB-Cable", "VB-Cable'ı kur"),
    "devices.error_title": ("Audio devices", "Ses cihazları"),
    "devices.error": ("Could not read audio devices:\n{err}", "Ses cihazları okunamadı:\n{err}"),

    # --- editor
    "editor.title_new": ("New transcript", "Yeni transcript"),
    "editor.title_edit": ("Edit transcript", "Transcript düzenle"),
    "editor.name": ("Title", "Başlık"),
    "editor.transcript": ("Transcript", "Transcript"),
    "editor.playback": ("Playback", "Oynatma"),
    "editor.load_file": ("Load from file…", "Dosyadan yükle…"),
    "editor.pick_file": ("Choose transcript", "Transcript seç"),
    "editor.filetype_text": ("Text", "Metin"),
    "editor.filetype_all": ("All files", "Tümü"),
    "editor.hint": (
        "Single speaker: paste plain text, all of it is read into the microphone.\n"
        "Conversation: start each line with the speaker, e.g. \"Doctor: ...\" / \"Patient: ...\". "
        "Unlabelled lines belong to the previous speaker. Timestamps ([00:12]) and notes like [inaudible] are skipped. "
        "For silence, put [pause 3] on its own line.",
        "Tek kişi: düz metin yapıştırın, hepsi mikrofondan okunur.\n"
        "Karşılıklı konuşma: her satırı konuşmacıyla başlatın, örn. \"Doctor: ...\" / \"Patient: ...\". "
        "Etiketsiz satırlar önceki konuşmacıya aittir. Zaman damgaları ([00:12]) ve [inaudible] gibi notlar atlanır. "
        "Araya sessizlik için ayrı satıra [pause 3] yazın."),
    "editor.speakers": ("Speakers (detected from the transcript)", "Konuşmacılar (transcript'ten otomatik algılanır)"),
    "editor.no_text": ("No text yet.", "Henüz metin yok."),
    "editor.col_speaker": ("Speaker", "Konuşmacı"),
    "editor.col_voice": ("Voice", "Ses"),
    "editor.col_channel": ("Channel", "Kanal"),
    "editor.col_noise": ("Background noise", "Arka plan gürültüsü"),
    "editor.preview": ("▶ Listen", "▶ Dinle"),
    "editor.need_speaker_route": ("Note: to simulate the other party, put one speaker on the 🔊 Speaker channel.",
                                  "Not: Karşı tarafı simüle etmek için bir konuşmacıyı 🔊 Hoparlör kanalına alın."),
    "editor.noise": ("Noise:", "Gürültü:"),
    "editor.noise_level": ("Level:", "Seviye:"),
    "editor.noise_file": ("Choose file…", "Dosya seç…"),
    "editor.noise_pick": ("Choose a noise recording", "Gürültü kaydı seç"),
    "editor.noise_audio": ("Audio", "Ses"),
    "editor.noise_file_missing": ("Choose an audio file for the custom noise.", "Özel gürültü için bir ses dosyası seçin."),
    "editor.speed": ("Speech rate", "Konuşma hızı"),
    "editor.line_gap": ("Between lines (s)", "Satır arası (sn)"),
    "editor.turn_gap": ("On speaker change (s)", "Konuşmacı değişiminde (sn)"),
    "editor.save": ("Save and generate audio", "Kaydet ve ses oluştur"),
    "editor.cancel": ("Cancel", "İptal"),
    "editor.empty_title": ("Empty transcript", "Boş transcript"),
    "editor.empty": ("There is no text to read.", "Okunacak bir metin yok."),

    # --- noise
    "noise.babble": ("Crowd chatter (waiting room / café)", "Kalabalık uğultusu (bekleme salonu / kafe)"),
    "noise.hvac": ("Fan / air conditioning", "Fan / klima"),
    "noise.pink": ("Pink noise", "Pembe gürültü"),
    "noise.white": ("White noise (hiss)", "Beyaz gürültü (cızırtı)"),
    "noise.custom": ("Custom audio file", "Kendi ses dosyanız"),
    "noise.level.20": ("Light (20 dB SNR)", "Hafif (20 dB SNR)"),
    "noise.level.10": ("Moderate (10 dB SNR)", "Orta (10 dB SNR)"),
    "noise.level.5": ("Heavy (5 dB SNR)", "Yoğun (5 dB SNR)"),
    "noise.level.0": ("Very heavy (0 dB SNR)", "Çok yoğun (0 dB SNR)"),
    "noise.tag": ("noise", "gürültü"),
    "noise.missing_file": ("Noise file not found:\n{path}", "Gürültü dosyası bulunamadı:\n{path}"),

    # --- main window
    "app.subtitle": ("Microphone & conversation simulator", "Mikrofon ve konuşma simülatörü"),
    "main.history": ("Recent transcripts", "Son transcriptler"),
    "main.history_count": ("{n} / {max}", "{n} / {max}"),
    "main.empty_history": ("No transcripts yet.\nClick ＋ New to add one.", "Henüz transcript yok.\nEklemek için ＋ Yeni'ye basın."),
    "main.lines": ("{n} lines", "{n} satır"),
    "main.ready_chip": ("Audio ready", "Ses hazır"),
    "main.stale_chip": ("Needs audio", "Ses gerekli"),
    "main.new": ("＋ New", "＋ Yeni"),
    "main.edit": ("✎ Edit", "✎ Düzenle"),
    "main.delete": ("🗑 Delete", "🗑 Sil"),
    "main.details": ("Details", "Detay"),
    "main.col_speaker": ("Speaker", "Konuşmacı"),
    "main.col_channel": ("Channel", "Kanal"),
    "main.col_text": ("Text", "Metin"),
    "main.col_duration": ("Length", "Süre"),
    "main.tip": ("Tip: double-click a line to start playback from there. "
                 "Click a Channel cell to switch that speaker between 🎤/🔊.",
                 "İpucu: bir satıra çift tıklayınca oynatma o satırdan başlar. "
                 "Kanal hücresine tıklayınca o konuşmacının kanalı 🎤/🔊 arasında değişir."),
    "main.channels": ("Channels:", "Kanallar:"),
    "main.none_selected": ("No transcript selected", "Transcript seçilmedi"),
    "main.start_hint": ("Start with ＋ New", "＋ Yeni ile başlayın"),
    "main.ready": ("{lines} lines · {dur}", "{lines} satır · {dur}"),
    "main.stale": ("{lines} lines · audio is generated when you press Play",
                   "{lines} satır · ses, Oynat'a basınca oluşturulur"),
    "main.pause_row": ("— {s} s silence —", "— {s} sn sessizlik —"),
    "main.play": ("▶ Play", "▶ Oynat"),
    "main.pause": ("⏸ Pause", "⏸ Duraklat"),
    "main.resume": ("⏵ Resume", "⏵ Devam"),
    "main.stop": ("■ Stop", "■ Durdur"),
    "main.delay": ("Wait before start (s):", "Başlamadan önce bekle (sn):"),
    "main.delete_title": ("Delete", "Sil"),
    "main.delete_q": ("Delete \"{title}\" and its audio files?", "\"{title}\" ve ses dosyaları silinsin mi?"),
    "main.pruned": ("Oldest entry removed: {title}", "En eski kayıt silindi: {title}"),

    # --- status
    "status.ready": ("Ready.", "Hazır."),
    "status.generating": ("Generating audio…", "Ses oluşturuluyor…"),
    "status.generating_n": ("Generating audio… {n}/{total}", "Ses oluşturuluyor… {n}/{total}"),
    "status.generated": ("Audio ready ✔", "Ses hazır ✔"),
    "status.gen_cancelled": ("Audio generation cancelled.", "Ses oluşturma iptal edildi."),
    "status.gen_failed": ("Audio could not be generated.", "Ses oluşturulamadı."),
    "status.countdown": ("Starting in {n} s… (start recording in the app under test)",
                         "{n} sn içinde başlıyor… (test uygulamasında kaydı başlatın)"),
    "status.playing_short": ("Playing", "Oynatılıyor"),
    "status.paused_short": ("Paused", "Duraklatıldı"),
    "status.stopped": ("Stopped.", "Durduruldu."),
    "status.finished": ("Finished ✔", "Bitti ✔"),
    "status.route_changed": ("{speaker} → {route}", "{speaker} → {route}"),

    # --- playback warnings
    "play.no_mic_title": ("No virtual microphone", "Sanal mikrofon yok"),
    "play.no_mic": ("No virtual cable is selected for the 🎤 Microphone channel.\n\n"
                    "Microphone simulation needs VB-Audio Virtual Cable (Help → Install VB-Audio Virtual Cable). "
                    "Then press ⟳ Refresh and pick \"Virtual Microphone\" (or \"CABLE Input\") for the Microphone channel.\n\n"
                    "To play the whole conversation through the speakers, set the speakers' channel to 🔊 Speaker.",
                    "🎤 Mikrofon kanalı için bir sanal kablo seçilmedi.\n\n"
                    "Mikrofon simülasyonu için VB-Audio Virtual Cable gerekli (Yardım → VB-Audio Virtual Cable'ı kur). "
                    "Kurduktan sonra ⟳ Yenile'ye basın ve Mikrofon kanalında \"Virtual Microphone\" (ya da \"CABLE Input\") seçin.\n\n"
                    "Tüm konuşmayı hoparlörden çalmak istiyorsanız konuşmacıların kanalını 🔊 Hoparlör yapın."),
    "play.no_speaker_title": ("No device selected", "Cihaz seçilmedi"),
    "play.no_speaker": ("Choose an output device for the 🔊 Speaker channel.",
                        "🔊 Hoparlör kanalı için bir çıkış cihazı seçin."),
    "play.same_title": ("Same device", "Aynı cihaz"),
    "play.same": ("The 🎤 Microphone and 🔊 Speaker channels use the same device, so both speakers come out "
                  "of the same place and the app under test cannot tell them apart.\n\nPlay anyway?",
                  "🎤 Mikrofon ve 🔊 Hoparlör kanalları aynı cihaza ayarlı. Bu durumda iki konuşmacı da "
                  "aynı yerden çalar ve test uygulaması ikisini ayırt edemez.\n\nYine de oynatılsın mı?"),
    "play.error_title": ("Playback error", "Oynatma hatası"),
    "gen.error_title": ("Audio generation error", "Ses oluşturma hatası"),
    "model.error_title": ("TTS model could not be loaded", "TTS modeli yüklenemedi"),

    # --- menu
    "menu.help": ("Help", "Yardım"),
    "menu.language": ("Language / Dil", "Language / Dil"),
    "menu.check_updates": ("Check for updates…", "Güncellemeleri denetle…"),
    "menu.install_cable": ("Install VB-Audio Virtual Cable…", "VB-Audio Virtual Cable'ı kur…"),
    "menu.open_data": ("Open data folder", "Kayıt klasörünü aç"),
    "menu.github": ("GitHub page", "GitHub sayfası"),
    "menu.about": ("About", "Hakkında"),
    "about.text": ("{app} {ver}\n\nData: {data}\nTTS: Kokoro-82M (offline)",
                   "{app} {ver}\n\nVeriler: {data}\nTTS: Kokoro-82M (çevrimdışı)"),
    "lang.restart_title": ("Language", "Dil"),
    "lang.restart": ("The language changes after a restart. Restart now?",
                     "Dil, uygulama yeniden başlatıldığında değişir. Şimdi yeniden başlatılsın mı?"),

    # --- updates
    "update.checking": ("Checking for updates…", "Güncellemeler denetleniyor…"),
    "update.latest_title": ("Up to date", "Güncel"),
    "update.latest": ("You are using the latest version ({ver}).", "En son sürümü kullanıyorsunuz ({ver})."),
    "update.available_title": ("Update available", "Güncelleme mevcut"),
    "update.available": ("New version: {new}   (installed: {cur})\n\n{notes}\n\n"
                         "Download and install now? The app closes and reopens; your transcripts are kept.",
                         "Yeni sürüm: {new}   (kurulu: {cur})\n\n{notes}\n\n"
                         "Şimdi indirip kurulsun mu? Uygulama kapanıp yeniden açılır; kayıtlarınız korunur."),
    "update.title": ("Update", "Güncelleme"),
    "update.downloading": ("Downloading {app} {ver}…", "{app} {ver} indiriliyor…"),
    "update.check_failed_status": ("Could not check for updates.", "Güncelleme denetlenemedi."),
    "update.check_failed": ("Could not check for updates:\n{err}", "Güncellemeler denetlenemedi:\n{err}"),
    "update.download_failed": ("The update could not be downloaded:\n{err}", "Güncelleme indirilemedi:\n{err}"),
    "update.failed_status": ("Update failed.", "Güncelleme başarısız."),
    "update.cancelled": ("Update cancelled.", "Güncelleme iptal edildi."),
    "update.no_setup": ("No installer found in release {ver}.", "{ver} sürümünde kurulum dosyası bulunamadı."),
    "update.launch_failed": ("Could not start the installer (code {code}).", "Kurulum başlatılamadı (kod {code})."),

    # --- VB-Cable
    "cable.script_missing": ("Installer script not found:\n{path}", "Kurulum betiği bulunamadı:\n{path}"),
    "cable.confirm": ("VB-Audio Virtual Cable will be downloaded from the official site and installed.\n\n"
                      "Windows will ask for administrator approval (UAC). Your default audio devices are "
                      "restored automatically afterwards.\n\nContinue?",
                      "VB-Audio Virtual Cable resmi siteden indirilip kurulacak.\n\n"
                      "Windows yönetici onayı (UAC) isteyecek. Kurulumdan sonra varsayılan ses cihazlarınız "
                      "otomatik olarak eski haline getirilir.\n\nDevam edilsin mi?"),
    "cable.installing": ("Downloading and installing VB-Cable…", "VB-Cable indiriliyor ve kuruluyor…"),
    "cable.done": ("VB-Cable ready ✔", "VB-Cable hazır ✔"),
    "cable.declined": ("VB-Cable not installed (administrator approval was not given).",
                       "VB-Cable kurulmadı (yönetici onayı verilmedi)."),
    "cable.failed_status": ("VB-Cable could not be installed.", "VB-Cable kurulamadı."),
    "cable.failed": ("Installation failed. Details:\n{log}", "Kurulum başarısız oldu. Ayrıntılar:\n{log}"),

    # --- downloads / first run
    "dl.starting": ("Starting…", "Başlatılıyor…"),
    "dl.cancel": ("Cancel", "İptal"),
    "dl.cancelling": ("Cancelling…", "İptal ediliyor…"),
    "dl.sha_mismatch": ("{name}: the download could not be verified (SHA-256 mismatch).",
                        "{name}: indirilen dosya doğrulanamadı (SHA-256 uyuşmuyor)."),
    "model.first_run": ("The voice model will be downloaded for first use (~{size} MB, one time only).\n\n"
                        "The model runs on your computer; your transcripts are never sent anywhere.",
                        "İlk kullanım için ses modeli indirilecek (~{size} MB, tek seferlik).\n\n"
                        "Model bilgisayarınızda çalışır; transcript'leriniz hiçbir yere gönderilmez."),
    "model.downloading": ("Downloading the voice model…", "Ses modeli indiriliyor…"),
    "model.download_failed": ("The model could not be downloaded:\n{err}\n\n"
                              "Check your internet connection and open the app again.",
                              "Model indirilemedi:\n{err}\n\nİnternet bağlantınızı kontrol edip uygulamayı tekrar açın."),
    "model.missing": ("Model files not found: {path}", "Model dosyaları bulunamadı: {path}"),

    # --- voices
    "voice.af": ("US female", "US kadın"),
    "voice.am": ("US male", "US erkek"),
    "voice.bf": ("UK female", "UK kadın"),
    "voice.bm": ("UK male", "UK erkek"),
}
