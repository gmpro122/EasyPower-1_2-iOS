# Easy Power

Zet je pc **aan en uit vanaf je telefoon**, via je eigen wifi/LAN.

```
Telefoon --wekpakket (Wake-on-LAN)--> pc staat AAN
Telefoon --beveiligd commando-------> Easy Power (pc) --> afsluiten / herstarten / slaapstand / vergrendelen
```

- **Aanzetten** gebeurt met een *Wake-on-LAN magic packet*. De pc-app hoeft dan niet te draaien (de pc is uit).
- **Uitzetten** (en herstarten, slaapstand, vergrendelen) gaat naar de Easy Power pc-app, die op de pc moet draaien.
- Alles blijft in je eigen netwerk. Er is geen account en geen internetverbinding nodig.

## Wat kan het (versie 1.1)
- **Aan / uit / herstarten / slaapstand / vergrendelen** vanaf je telefoon.
- **Slaaptimer:** "over 45 minuten afsluiten" (of slaapstand). Kies 15, 30, 45 of 60 minuten of typ zelf een tijd
  (1 tot 1440 minuten). Annuleren kan op de telefoon, in de pc-app en via het systeemvak-icoon. Een minuut van tevoren
  geeft de pc een melding. Pauzeren in de pc-app annuleert de timer ook.
- **Mediabediening:** vorige / afspelen-pauze / volgende en zachter / geluid uit / harder. Werkt met elke speler die
  op de mediatoetsen van je toetsenbord reageert (Spotify, YouTube in de browser, VLC, ...).
- **Starten vóór inloggen:** zie hieronder.
- **Tegel in het meldingenpaneel:** veeg het paneel omlaag → potloodje/bewerken → sleep **Pc aan/uit** erbij.
  De tegel licht op als de pc aan staat. Tik = aanzetten, of (als hij aan staat) afsluiten na een bevestiging.
  Afsluiten vraagt eerst om je telefoon te ontgrendelen.
- **Widget op het startscherm:** houd je startscherm ingedrukt → Widgets → Easy Power. Toont de pc-naam en of hij aan staat;
  één tik doet hetzelfde als de tegel. De status ververst bij elke tik, als je de app of de tegel opent, en verder elk half uur
  (vaker mag Android een widget niet laten verversen).
- Op de telefoon staat het instellen (koppelen, thema, taal) op een apart scherm (⚙ rechtsboven). Op de pc zijn er twee tabbladen,
  *Start* en *Instellingen*.

## De .exe en de .apk krijgen (makkelijkst: GitHub bouwt ze voor je)
1. Maak een gratis GitHub-repository en upload deze hele map (houd de `.github`-map erbij!).
2. Open het tabblad **Actions**. De build start vanzelf (of klik *Run workflow*).
3. Als hij groen is, open je de run en download je de artifacts:
   - `Easy-Power-exe` → `Easy Power.exe`
   - `Easy-Power-Setup` → `Easy-Power-Setup-1.1.0.exe` (installer met snelkoppeling, firewallregel en verwijderen via Instellingen)
   - `Easy-Power-apk` → `app-debug.apk`

### Of zelf bouwen
**Pc (.exe):** installeer Python 3.10+ van python.org en dubbelklik `pc/build_exe.bat` → `pc/dist/Easy Power.exe`.
Installer erbij? Installeer Inno Setup 6 en dubbelklik `installer/build_installer.bat`.

**Android (.apk):** installeer Android Studio → *Open* → map `android` → wacht op Gradle sync →
*Build → Build Bundle(s) / APK(s) → Build APK(s)*. Zet de APK op je telefoon (sta "onbekende apps installeren" toe).

## iPhone / iPad (iOS)
De iOS-app staat in `ios/` (SwiftUI, iOS 16+). Ze doet hetzelfde als de Android-app: aan (Wake-on-LAN), uit, herstarten,
slaapstand, vergrendelen, slaaptimer en mediabediening, en koppelen met de QR-code. Tegel en widget bestaan (nog) niet op iOS.

**Gratis installeren, zonder Mac:**
1. Zet de map in een **publieke** GitHub-repository (voor publieke repo's zijn de Mac-builders gratis). Actions → *Build Easy Power* → download artifact `Easy-Power-ipa` (zip met `EasyPower.ipa`).
2. Installeer de ongetekende IPA met je gratis Apple-ID via **AltStore** (altstore.io) of **SideStore** of **Sideloadly** (sideloadly.io).
   Een gratis Apple-ID geeft een app die **7 dagen** werkt; AltStore/SideStore vernieuwt hem automatisch zolang je computer/wifi bereikbaar is.
3. Open de app, sta **Lokaal netwerk** en **Camera** toe en scan de QR-code in de pc-app.

Zonder verlopende app: een betaald Apple Developer-account (99 euro per jaar) en TestFlight/App Store.

**Zelf bouwen (Mac):** `brew install xcodegen`, dan in `ios/`: `xcodegen generate` en open `EasyPower.xcodeproj` in Xcode.

## Eerste gebruik
1. Installeer en start **Easy Power** op de pc. Sta de Windows Firewall toe voor **privénetwerken**
   (de installer kan dit zelf regelen).
2. Open de app op je telefoon en tik op **QR-code scannen**. Scan de code in de pc-app. Klaar: adres, pincode en
   MAC-adres worden ingevuld. (Geen camera/Google Play-services? Typ pincode, adres en MAC-adres zelf in.)
3. De grote knop wordt **groen** als de pc aan staat. Tik erop om af te sluiten (met bevestiging).
   Staat de pc uit, dan is de knop grijs: tik om hem aan te zetten.

## Aanzetten werkt niet? Wake-on-LAN instellen (eenmalig, op de pc)
Dit is het deel dat bij elke pc anders is. De pc-app heeft dezelfde checklist en een knop **Controleer**.
1. **BIOS/UEFI:** zet *Wake on LAN* (of *Power on by PCI-E*) aan. Zet "ErP / EuP" uit als die optie er is.
2. **Apparaatbeheer → netwerkkaart → Energiebeheer:** vink *Dit apparaat mag de computer uit de slaapstand halen*
   en *Alleen een magic packet* aan. Bij *Geavanceerd* moet *Wake on Magic Packet* aan staan.
3. **Energiebeheer → Kies wat de aan/uit-knoppen doen:** zet **Snel opstarten** uit (blokkeert vaak Wake-on-LAN na afsluiten).
4. Gebruik een **netwerkkabel**. Via wifi werkt het bijna nooit.
5. Test los van de telefoon met `python tools/send_wol.py AA:BB:CC:DD:EE:FF` vanaf een andere computer.
   Gaat de pc dan niet aan, dan ligt het aan de pc-instellingen hierboven, niet aan de app.

## Starten vóór inloggen (achtergronddienst)
Zonder deze optie start Easy Power pas **nadat je bent ingelogd**. Zet je de pc met je telefoon aan, dan blijft hij op het
inlogscherm staan en ziet de telefoon hem als "uit of niet bereikbaar".

Zet daarom in de pc-app **Instellingen → Opstarten → Starten vóór inloggen** aan (Windows vraagt één keer om beheerdersrechten).
- Easy Power maakt dan een geplande taak **"EasyPower Service"** die bij het opstarten als SYSTEM draait, dus al op het inlogscherm.
  Die doet het netwerk, afsluiten, herstarten, slaapstand en de slaaptimer.
- **Vergrendelen en media** moeten in jouw Windows-sessie gebeuren. Dat doet de pc-app in het systeemvak (laat *Starten met Windows* aan).
  Is er niemand ingelogd, dan verbergt de telefoon die knoppen.
- De pc-app en de dienst praten met elkaar via `127.0.0.1:5051` (alleen deze pc), beveiligd met dezelfde pincode.
- Uitzetten: zet de schakelaar weer uit, of verwijder Easy Power (de installer ruimt de taak op). Handmatig kan ook:
  `schtasks /delete /tn "EasyPower Service" /f` als beheerder.
- Waarom een geplande taak en geen "echte" Windows-service? Hetzelfde resultaat (draait als SYSTEM vanaf het opstarten, start opnieuw
  na een crash, geen tijdslimiet), maar zonder extra onderdelen. Je ziet hem in *Taakplanner*.
- Problemen? Kijk in `%APPDATA%\EasyPower\service.log`.

## Belangrijk om te weten
- **De pc-app (of de achtergronddienst) moet draaien om af te sluiten.** Zie hierboven.
- **Zelfde netwerk.** Telefoon en pc moeten op hetzelfde netwerk zitten. Gastnetwerken en "client isolation" op je router blokkeren dit.
  Wake-on-LAN van buitenshuis (4G) werkt niet. Zet er geen port forwarding voor open.
- **Geforceerd afsluiten:** staat uit. Dan kan Windows wachten op open programma's met niet-opgeslagen werk.
  Zet je de optie *Programma's geforceerd sluiten* aan, dan lukt afsluiten altijd, maar kan niet-opgeslagen werk verloren gaan.

## Beveiliging (eerlijk uitgelegd)
- Elk commando is ondertekend met je pincode (HMAC-SHA256 over een eenmalige code van de pc). De pincode zelf gaat nooit over het netwerk
  en een afgeluisterd bericht werkt niet nog een keer.
- Na 5 foute pogingen binnen een minuut blokkeert de pc commando's een minuut. De pc-app toont een melding bij foute pogingen.
- De verbinding is **niet versleuteld**. Een 6-cijferige pincode beschermt tegen per ongeluk of nieuwsgierige huisgenoten,
  niet tegen iemand die jouw netwerk al in kan en gericht meeluistert. Gebruik de app daarom niet op een onbetrouwbaar (openbaar) netwerk.
- Je kunt per actie uitzetten wat de telefoon mag, en alles tijdelijk **pauzeren** (ook via het systeemvak-icoon).
- Wil je een nieuwe pincode: *Nieuwe pincode* in de pc-app (koppel de telefoon daarna opnieuw).

## Projectopbouw
```
pc/            Windows-app (Python, customtkinter): easy_power.py (scherm), core.py (server, beveiliging, acties, timer),
               service.py (achtergronddienst: geplande taak installeren/verwijderen en draaien)
ios/           iOS-app (SwiftUI): Net.swift (protocol + Wake-on-LAN), Model.swift, ContentView.swift, SettingsView.swift, QRScannerView.swift
android/       Android-app (Kotlin, geen extra bibliotheken behalve de QR-scanner): MainActivity.kt (startscherm),
               SettingsActivity.kt (instellingen), Ui.kt (gedeelde bouwstenen + QR), Views.kt, Net.kt,
               PowerTileService.kt (tegel), PowerWidget.kt (widget + tikscherm), Remote.kt (gedeeld door tegel en widget)
installer/     Inno Setup-installer (Nederlands/Engels)
tools/         make_icons.py (maakt alle iconen), send_wol.py (Wake-on-LAN testen)
tests/         python -m unittest discover -s tests -v
```
Protocol: zie de uitleg bovenaan `pc/core.py`.
Nieuwe versie? Pas het versienummer aan in `installer/EasyPower.iss`, `pc/version_info.txt`, `pc/core.py` en `android/app/build.gradle.kts`.

## Instellingen en opslag
Pc: `%APPDATA%\EasyPower\config.json` (bevat je pincode). Telefoon: alleen in de app zelf (verwijderen = alles weg).
Talen: Nederlands en Engels (pc: standaard de taal van Windows; telefoon: de taal van het toestel).
