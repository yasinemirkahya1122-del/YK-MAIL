# YK MAIL

Kendi alan adınla, kendi Cloudflare hesabında çalışan e-posta sistemi. Kurulum sihirbazı gerekli her şeyi senin yerine hazırlar.

## ⬇️ İndir

**[YK MAIL'i indirmek için tıkla](https://ykmail.yksys.dpdns.org)**

## Neler var?

- Süreli (geçici) posta adresleri
- Kullanıcı ve yönetici girişi
- Kalıcı posta kutusu (Mail Pro)
- Süresi dolan kutuların günlük otomatik temizlenmesi

## Gerekenler

- Windows bilgisayar
- [Node.js](https://nodejs.org) 22.19 veya üstü
- [Python 3](https://www.python.org) (yalnızca `main.py` ile çalıştıracaksan; exe için gerekmez)
- Cloudflare hesabı ve bu hesaba eklenmiş bir alan adı
- E-posta için kullanılmayan bir alan adı: üzerinde başka bir e-posta hizmeti (MX/SPF kaydı) veya açık bir catch-all kuralı olmamalı

## Kurulum

1. Zip dosyasını bir klasöre çıkar.
2. Cloudflare panelinde **Workers & Pages** sayfasını bir kez aç ve `workers.dev` alt alan adını oluştur.
3. `YK-MAIL-Installer.exe` dosyasını aç.
4. Sihirbazdaki adımları izle: Cloudflare girişi, alan adı seçimi, yönetici hesabı.
5. Kurulum bitince siteni aç ve başka bir e-posta hesabından test maili gönder.

> ⚠️ Seçtiğin e-posta alan adında gelen **tüm adresler** (catch-all) bu sisteme yönlendirilir.

`app-source` klasörü `main.py` veya exe dosyasıyla aynı yerde durmalıdır.

## Sorun giderme

Kurulum durursa programın yanında oluşan `kurulum-hata.log` dosyasına bak.

## Lisans

Kod [MIT lisansı](LICENSE) ile yayınlanmıştır. `app-source/public/fonts` içindeki yazı tipleri (Manrope, Unbounded, JetBrains Mono) kendi lisanslarına (SIL Open Font License) tabidir.

<div align="center">
  <sub>Developed with ❤️ by <b>Yasin Emir KAHYA</b></sub>
</div>
