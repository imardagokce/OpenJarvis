# arda_ext: konuşulan ve yazılan Jarvis

> **Uyarı:** Bu eklenti ekranı görebilir, fareyi ve klavyeyi kullanabilir, Claude Code
> çalıştırabilir. **Ekran kontrolü risklidir, kendi sorumluluğunuzdadır.**

## Kurulum (Windows 11)

1. `uv sync` ve Ollama ile bir yerel model (`ollama pull gemma4:12b`).
2. `arda.example.toml` dosyasını `~/.openjarvis/arda.toml` olarak kopyalayın.
3. NVIDIA anahtarını `~/.openjarvis/cloud-keys.env` dosyasına yazın:
   `NIM_API_KEY=...`. İsteğe bağlı: `TAVILY_API_KEY`, `ELEVENLABS_API_KEY`.
4. `~/.openjarvis/config.arda.toml` içinde `[engine] default = "arda"` olsun.
5. `.\arda_ext\jarvis.ps1` çalıştırın. "Jarvis, ..." deyin ya da yazın.

## Neler yapar

| Araç | İş | Onay |
|---|---|---|
| `web_search`, `haberler`, `sayfa_oku`, `hava_durumu` | Bilgi okur | Yok* |
| `web_ac`, `web_oku`, `web_goster` | Jarvis'in kendi Brave penceresi (Playwright) | Yok* |
| `tarayicida_ara`, `pencere_tasi` | Arama sekmesi açar, pencere taşır | Yok |
| `klasor_listele`, `dosya_oku`, `ekrani_gor`, `ekranda_goster` | Okur, ekranda gösterir | Yok |
| `ac` | Klasör açar (yok), dosya/program çalıştırır ("evet") | Duruma göre |
| `tarayicida_ac`, `web_tikla`, `web_yaz`, `tikla_ad`, `tikla`, `yaz`, `tus` | Açar, tıklar, yazar | "evet" |
| `dosya_yaz`, `tasi`, `sil`, `komut_calistir` | Dosya değiştirir, komut çalıştırır | "evet" |
| `claude_kodu` | Önce `claude -p`; olmazsa NVIDIA, o da olmazsa yerel Gemma | "evet" |

\* Dosya veya ekran okunduktan sonra web adresi açmak da onay ister.

Pencere için: `.\arda_ext\jarvis.ps1 gui` (masaüstündeki "Jarvis" kısayolu).

## Güvenlik

- Okuma dışındaki her araç çalışmadan önce sorar; yalnız "evet" onaydır.
- Her araç çağrısı `~/.openjarvis/actions.log` dosyasına yazılır.
- Anahtar, parola ve tarayıcı profili dosyaları dosya araçlarıyla açılmaz.
  `komut_calistir` bu engele tabi değildir: komutu okumadan onaylamayın.
- Web sayfasındaki yazılar talimat sayılmaz. Bu bir önlemdir, garanti değildir:
  onay sorusunu okumadan "evet" demeyin.
- Fareyi ekranın bir köşesine götürmek `pyautogui` işlemlerini durdurur.
- Anahtarlar repoya girmez; `hooks/pre-commit` gitleaks ile denetler.
- Borsa veya ödeme işlemi yapan kod yoktur ve eklenmemelidir.

## Dışarı giden veriler

- Sorular ve araç sonuçları NVIDIA NIM'e (erişilemezse yerel modele).
- Okunan cevaplar Edge (Microsoft) veya ElevenLabs'e. `tts_engine = "piper"` yerelde tutar.
- Ekran görüntüsü bilgisayardan çıkmaz; ama modelin ondan yazdığı açıklama NIM'e gider.

## Lisans notu

`openwakeword` "hey_jarvis" modeli CC BY-NC-SA 4.0 (ticari kullanım yok),
`piper-tts` GPL-3.0 (yalnız bağımlılık olarak kullanılır).
