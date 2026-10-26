# Echipa Receptio pe Slack

Podul dintre workspace-ul Slack „Receptio” (receptio-workspace.slack.com) și biroul din Obsidian
(`~/Documents/Obsidian Vault/Receptio/Echipa`). Fiecare angajat e un app de Slack; ce îi scrie Alexandru ajunge la
`claude -p --agent <fișa lui>` pe Mac, pe abonamentul lui Claude, iar răspunsul apare sub numele angajatului.

## Ce e unde pe Slack

- **Chatul fiecăruia** (secțiunea Apps): Radu, Ilinca, Irina, Victor, Elena, Paul, Bianca și Cabinet (șeful de cabinet).
  Fiecare chat ține minte conversația; „nou” pornește una nouă.
- **#echipa**: `@Radu …` îl cheamă pe Radu (răspunde în fir); fără @ răspunde șeful de cabinet, care împarte treaba.
  Un răspuns în firul cuiva merge tot la el.
- **#aprobari**: tot ce apare în `De aprobat.md` vine singur aici, cu butoanele **Aprob** și **Respinge** (cu motiv).
  Aprob = șeful de cabinet execută (și respectă condițiile din intrare). Doar Alexandru poate apăsa.
- **Comenzi**: `/sedinta` (fiecare raportează în fir, apoi deciziile), `/aprobari` (le pune din nou), `/demo cu cine, când`.
- **Cât consumă:** implicit fiecare angajat merge pe Sonnet, cu gândire puțină și doar cu uneltele de care are nevoie
  (măsurat 26 oct: un mesaj simplu 0,057 $ față de 0,20 $ înainte, pe Opus cu tot încărcat). Scrie `!greu` la
  începutul mesajului pentru o sarcină grea (Opus, gândire multă) și `!rapid` pentru o întrebare simplă (Haiku, de
  zeci de ori mai ieftin). O conversație se continuă doar dacă ultimul mesaj e din ultima jumătate de oră și are
  sub 8 mesaje; altfel angajatul pornește proaspăt, cu ultimele mesaje din Slack ca text. Costul fiecărui mesaj
  apare în `logs/birou.log`.
- ⏳ pe mesajul tău = lucrează; ✅ = gata. După 2 minute spune „Încă lucrez”. Cel mult două sarcini deodată.

## Ce pot face angajații singuri (din 26 oct)

- **Email de pe contact@receptio.ro**: angajatul rulează `unelte/actiune email …`; cardul apare în conversația lui,
  „Trimite” îl trimite direct prin SMTP Gmail (`actiuni.py`), fără să pornească vreun agent. Cere în `.env`
  `EMAIL_UTILIZATOR` (Gmail-ul lui), `EMAIL_PAROLA` (parolă de aplicație Google) și adresa adăugată în Gmail la
  „Send mail as”. SPF-ul receptio.ro include `_spf.google.com`. Cel mult 40 pe zi.
- **Pași în browser** (formulare, LinkedIn): `unelte/actiune pas …`; „Fă-o” îl trezește pe angajat în aceeași
  conversație. Browserul biroului e serviciul `ro.receptio.browser` (Playwright MCP pe localhost:8931, profil în
  `~/.receptio-birou/browser`), folosit de cei din `CU_BROWSER`.
- **Fișiere pe Slack**: rândul `FIȘIER: <cale>` din răspuns se încarcă în conversație (scope `files:write`).
- **Clipuri**: Ilinca randează cu `unelte/randeaza` din `~/recepta/web-video`.

## Cum rulează

- Serviciu macOS `ro.receptio.birou` (`~/Library/LaunchAgents/ro.receptio.birou.plist`): pornește la deschiderea
  Mac-ului, repornește singur, ține Mac-ul treaz cât rulează (`caffeinate -i`). Cu capacul închis, Mac-ul doarme și
  echipa nu răspunde.
- Repornire: `launchctl kickstart -k gui/$(id -u)/ro.receptio.birou`
- Oprire: `launchctl bootout gui/$(id -u)/ro.receptio.birou`; pornire: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/ro.receptio.birou.plist`
- Jurnal: `logs/birou.log` (și `logs/launchd.out`).

## Fișiere

- `birou.py`: podul (Socket Mode, fără adresă publică). `echipa.py`: cine e cine și saluturile.
- `manifeste.py` + `creeaza_aplicatii.py`: cele opt app-uri (a doua rulare actualizează manifestele; cere o cheie de
  configurare nouă de pe api.slack.com/apps, valabilă 12 ore).
- `.env` (600, nu e în git): cheile de bot (`xoxb-`) și de Socket Mode (`xapp-`) ale fiecărui app, plus
  `SLACK_OWNER_ID`. Au fost mutate din browser direct în fișier, fără să treacă prin chat.
- `state.json`: conversațiile (id-ul sesiunii Claude pe fiecare chat sau fir), canalele, aprobările postate.
- `avatare/`: pozele de profil (`deseneaza.py`), în culorile Receptio.

## Un angajat nou

După ce Bianca face fișa de post: adaugă-l în `echipa.py`, rulează `creeaza_aplicatii.py`, instalează app-ul și ia cele
două chei (ca la ceilalți), apoi repornește serviciul. Planul gratuit Slack permite cel mult 10 app-uri (acum sunt 8).
