# Indirim Botu - Detayli Kurulum

Sonuc: GitHub'a her push'ta testler calisir, basariliysa bot otomatik olarak
Google Cloud sunucusundaki Docker konteynerinde guncellenir.

Gerekenler: Telegram hesabin, GitHub hesabin, Google Cloud Console erisimin.
Tahmini sure: 20-25 dakika.

---

## ADIM 1 - Telegram botu olustur (Telegram uygulamasi)

1. Telegram'da **@BotFather**'i ara, sohbeti ac.
2. `/newbot` yaz.
3. Bota bir isim ver (ornek: `Indirim Avcisi`), sonra kullanici adi ver
   (sonu `bot` ile bitmeli, ornek: `mertindirim_bot`).
4. BotFather sana bir **token** verir (`123456789:AAH...` gibi). Bir yere kopyala.
   Bu sifre gibidir, kimseyle paylasma.
5. Sonra **@userinfobot**'u ac, `/start` yaz. Verdigi **Id** numarasi senin chat ID'in.
   Kopyala.

Elinde 2 sey olmali: TOKEN ve CHAT ID.

---

## ADIM 2 - Sunucuya baglan (Google Cloud Console)

1. https://console.cloud.google.com adresine gir.
2. Sol menu: **Compute Engine > VM instances**.
3. `borsatakip-cloud` satirinda **SSH** dugmesine tikla. Siyah bir terminal penceresi acilir.
   Bu pencere sunucunun kendisi, komutlari buraya yazacaksin.

---

## ADIM 3 - Kurulum scriptini sunucuda calistir (SSH terminali)

1. Pencerenin sag ustundeki **dosya yukleme** ikonuna (veya dislli carki)
   tiklayip `kur.sh` dosyasini yukle. Dosya ana klasorune (`~`) iner.
2. Su komutu yaz:

   ```
   sudo bash kur.sh
   ```

3. Script senden iki sey ister:
   - `Telegram BOT_TOKEN:` -> Adim 1'deki token'i yapistir, Enter.
   - `Senin chat ID'n:` -> Adim 1'deki Id'yi yaz, Enter.
4. Script sonunda ekrana su blogu basar:

   ```
   -----BEGIN OPENSSH PRIVATE KEY-----
   ....
   -----END OPENSSH PRIVATE KEY-----
   ```

   **Hepsini** (BEGIN ve END satirlari dahil) kopyala. Bunu bir sonraki adimda kullanacaksin.
   Ozel anahtar sunucuda saklanmaz, bu ekrandan kapatirsan bir daha gosterilmez.
   Kaybedersen scripti tekrar calistirip yeni anahtar uretebilirsin.
5. Script ayrica **sunucu IP'sini** ve **kullanici adini** (`deploy`) yazar. Onlari da not al.

---

## ADIM 4 - GitHub repo'sunu ac (github.com)

1. github.com'da sag ustte **+ > New repository**.
2. Isim: `indirimbot`. **Private** sec. "Add README" vb. kutulari isaretleme. **Create repository**.
3. Acilan sayfada **uploading an existing file** baglantisina tikla.
4. Bu paketteki dosyalarin hepsini surukle-birak yap. Onemli: `.github` klasoru da gitmeli.
   (Gizli klasor oldugu icin bazi bilgisayarlarda gorunmeyebilir; zip'i acinca
   "gizli dosyalari goster" ac.) Surukle-birak `.github` klasorunu almazsa
   **Add file > Create new file** ile `.github/workflows/ci.yml` ve
   `.github/workflows/deploy.yml` dosyalarini elle olustur, icerigi yapistir.
5. **Commit changes** de.

> Not: Bu ilk push'ta Deploy henuz calismaz cunku Secrets yok. Sorun degil.

---

## ADIM 5 - GitHub Secrets'i gir (github.com)

Repo sayfasinda: **Settings > Secrets and variables > Actions > New repository secret**.
Uc tane ekle:

| Name | Value |
|---|---|
| `SSH_HOST` | Adim 3'te script'in yazdigi sunucu IP'si |
| `SSH_USER` | `deploy` |
| `SSH_KEY` | Adim 3'te kopyaladigin tum ozel anahtar blogu |

---

## ADIM 6 - Google Cloud firewall (genelde gerekmez)

SSH (port 22) zaten acik, cunku konsoldan baglanabiliyorsun. GitHub Actions'in
baglanabilmesi icin 22 portunun internete acik olmasi gerekir. Konsoldaki SSH
dugmesi calisiyorsa buna dokunma. Baglanti hatasi alirsan: **VPC network > Firewall**
altinda `default-allow-ssh` kuraliniza bak.

---

## ADIM 7 - Ilk deploy (github.com)

1. Repo'da **Actions** sekmesi > soldan **Deploy** > **Run workflow** > **Run workflow**.
2. Yesil tik gelince bot calisiyor demektir. Kirmizi olursa isleme tiklayip hata satirini
   bana yapistir.
3. Dogrulama (sunucu SSH terminalinde):

   ```
   sudo docker ps
   sudo docker logs -f indirimbot
   ```

   `Bot basladi` satirini gormelisin.

---

## ADIM 8 - Test (Telegram)

1. Botuna gir (@indirimtakipmrtbot), `/start` yaz. Butonlu menu gelmeli.
2. **Hepsiburada kampanyalari** dugmesine bas. Kampanya listesi, tiklanabilir
   basliklarla gelir; Onceki/Sonraki ile sayfalar arasi gez, Yenile ile guncelle.
3. Trendyol ve Amazon dugmeleri su an "yakinda" der, normal.
4. Liste yerine hata mesaji gelirse (siteyi okuyamadim) sunucuda log'a bak:
   `sudo docker logs --tail 50 indirimbot` ve bana yapistir.
5. Bot cevap vermiyorsa en sik neden yanlis chat ID'dir (bot yabanci chat'leri
   sessizce yok sayar). `.env` icindeki `ALLOWED_CHAT_ID` degerini @userinfobot'taki
   Id ile karsilastir. Gecici test icin satiri silip botu yeniden baslatabilirsin.

---

## Gundelik kullanim

- Kod degistirip GitHub'a yukledigin an otomatik deploy olur.
- Log: `sudo docker logs --tail 100 indirimbot`
- Yeniden baslat: `cd /opt/indirimbot && sudo docker compose restart`
- Ayar degistir: `sudo nano /opt/indirimbot/.env` sonra yeniden baslat.

## Notlar

- Bot 150 MB RAM ve yarim CPU ile sinirli, BorsaTakip'i etkilemez.
- v0.1 sadece Hepsiburada'nin resmi kampanya sayfasini okur (15 dk onbellek).
  Urun fiyat takibi bilincli olarak sonraya birakildi (kodu `ileri/` klasorunde duruyor).
- Siteler bot engeli koyabilir. Okunamazsa bot bunu mesajla soyler, cokmez.
- 14-18 Aralik dogrulama haftasinda BorsaTakip'in kendisine dokunma; bu bot ayri bir
  konteynerde calisir.
