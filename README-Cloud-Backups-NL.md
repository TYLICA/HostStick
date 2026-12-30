# HostStick MultiServer Alpha 4 – cloudback-ups

Je kunt **dubbele opslag** (meerdere onafhankelijke locaties) én **deduplicatie**
(minder opslag per volgende snapshot) combineren. Beide zijn optioneel; de
hoofdschakelaar staat standaard uit. Je gewone lokale ZIP-back-up blijft bestaan.

## 1. Koppel je opslag
Download de gratis tools voor de computer waarop HostStick draait:
- rclone: https://rclone.org/downloads/
- restic 0.20 of nieuwer, als je deduplicatie wilt: https://github.com/restic/restic/releases

Installeer op PATH, of plaats de executable in HostStick/bin als rclone.exe en
restic.exe op Windows, respectievelijk rclone en restic op Linux/macOS (uitvoerbaar).
Koppel daarna elke opslaglocatie met het officiële lokale rclone-configuratiemenu:

```
rclone config
```

Op Windows als rclone in de stickmap staat: `.\bin\rclone.exe config`.
Op Linux/macOS: `./bin/rclone config`. Maak bijvoorbeeld een remote `gdrive` voor
Google Drive en `onedrive` voor OneDrive en rond de eigen providerlogin af.
Voor een tweede lokale SSD: kies in rclone config het type **alias** en geef
bijvoorbeeld de al bestaande map D:/HostStick-offsite op. Noem die remote `disk2`.
Zorg dat deze schijf altijd gekoppeld is op de geplande back-uptijd.

Handleidingen: https://rclone.org/docs/ • https://rclone.org/drive/ •
https://rclone.org/alias/

Rclone bewaart OAuth-tokens normaal in de lokale profielconfiguratie. Plaats
die configuratie niet op de stick of in de back-ups. Kies private opslag,
geen openbare gedeelde links.

## 2. Kies je onafhankelijke bestemmingen
Open Backups > Cloud & duplicate backups op de HostStick-computer of via
het met wachtwoord beveiligde remote-paneel. Voeg tot acht bestemmingen toe:

- Vink de bestemming aan en kies de opgeslagen rclone-remote.
- Kies een map, bijvoorbeeld HostStick/MijnServer.
- Kies per bestemming **Full ZIP copy** of **Deduplicated encrypted repository**.
- Zet de hoofdschakelaar aan als je automatische uploads wilt; sla de instellingen op.

Twee verschillende folders op hetzelfde account zijn geen onafhankelijke fysieke
kopieën. Gebruik voor duplicatie liefst verschillende providers of een tweede SSD.
ZIP en restic mogen door elkaar worden gebruikt. Bij een upgrade van Alpha 3
wordt je bestaande single-remote ZIP-instelling automatisch bewaard als
`Original cloud backup`, met dezelfde remote/map.

### Full ZIP copy
Gebruik Test connection. De gewone lokale ZIP wordt als afzonderlijk bestand
naar die bestemming gekopieerd. Compact ZIP gebruikt DEFLATE-9;
Maximum ZIP gebruikt ZIP-LZMA (meer CPU/tijd; kan kleiner zijn maar geen
garantie). HostStick en 7-Zip kunnen LZMA-ZIP openen; Windows Verkenner
ondersteunt dit mogelijk niet. Rclone vergelijkt grootte en de providerhash
indien beschikbaar. HostStick gebruikt alleen one-way `rclone copyto --ignore-existing --immutable`.

### Deduplicated encrypted repository (restic)
Dit is een andere opslagvorm dan een ZIP. Restic versleutelt en comprimeert de
gegevens en slaat reeds aanwezige inhoudsblokken niet opnieuw op binnen dezelfde
repository. Iedere bestemming heeft zijn eigen onafhankelijke repository onder
`<remote>:<map>/restic-v2`.

1. Sla de nieuwe bestemming op. Kopieer de getoonde ID, bijvoorbeeld
   `dest-xyz-abc`.
2. Voer op **de hostcomputer, vanuit de HostStick-map** het onderstaande uit:

```
python restic-password.py dest-xyz-abc
```

Kies een sterk **eigen** wachtwoord (minimaal 12 tekens). Het wordt niet op
het paneel ingevoerd, niet in de stickconfig gezet en niet als commandoregel-
argument gebruikt. Het script bewaart het uitsluitend als privébestand voor
de huidige OS-gebruiker, buiten de HostStick-map:
Linux/macOS: ~/.config/HostStick/restic (of XDG_CONFIG_HOME);
Windows: %LOCALAPPDATA%/HostStick/restic. Op Unix is het bestand mode 0600.
Bewaar het exacte wachtwoord daarnaast veilig in je wachtwoordmanager;
verlies je het, dan kan niemand de versleutelde back-up terughalen.
3. Klik Refresh. Kies **Initialize new repository** alleen als het een
   nieuwe repo is. Restic weigert opnieuw te initialiseren als de repo al
   bestaat. Klik **Test connection**. Bij een bestaande repo op een nieuwe
   computer voer je in stap 2 het oorspronkelijke wachtwoord in en kies je
   alleen Test connection, dus niet Initialize.
4. Maak een kleine gestopte testserverback-up en controleer per bestemming
   de status; gebruik Browse snapshots om te controleren of de snapshot
   aanwezig is.

Een reeds opgeslagen lokaal wachtwoord wordt niet stilletjes overschreven.
`python restic-password.py <id> --replace` vervangt alleen het lokale
credentialbestand, niet het wachtwoord van de externe repository.

Officiële restic-documentatie:
https://restic.readthedocs.io/en/stable/030_preparing_a_new_repo.html
https://restic.readthedocs.io/en/stable/040_backup.html

## 3. Automatisch en veilig
Via Schedule > New task kun je een terugkerend Back up (Java) of
Back up stopped Bedrock aanmaken. Kies de server(s) en een tijd waarop ze
uitstaan. HostStick moet aanstaan; gemiste tijden worden niet achteraf ingehaald.
- Java: een draaiende server kan een lokale live-back-up krijgen, maar
  cloud wordt overgeslagen. HostStick deelt een lokale operationele lock
  met starten/stoppen en maakt pas een cloudkopie van een gestopte snapshot.
- Bedrock: actieve server wordt overgeslagen, om LevelDB niet half te kopiëren.
- De lokale ZIP is afgerond vóór de cloudtransfer. Voor restic wordt de ZIP
  één keer uitgepakt in een tijdelijke lokale map; restic scant echte bestanden,
  **niet** de gecomprimeerde ZIP. Er is tijdelijk extra ruimte nodig voor de
  ongecomprimeerde wereld. De tijdelijke map wordt na voltooiing opgeruimd.
- Na het sluiten van de lokale ZIP mag je de server weer starten. Cloudtraffic
  houdt de lokale server-lock niet vast. De back-uptaak zelf wacht wel op de
  uploads; meerdere uploads worden geserialiseerd.
- Iedere bestemming krijgt een eigen uitslag. Een fout bij OneDrive blokkeert
  Google Drive niet; de lokale ZIP blijft altijd bestaan. **Retry destinations**
  gebruikt dezelfde back-up. Een al aanwezige ZIP blijft ongewijzigd; een
  reeds bevestigde restic-snapshot wordt niet opnieuw aangemaakt.
- Geen automatische verwijdering, synchronisatie, forget of prune van je
  cloudback-ups of gewone lokale ZIP's. Verwijderen van een bestemming uit het
  paneel verandert alleen de instellingen; bestaande remote bestanden blijven.
  Houd vrije opslag zelf in de gaten.

## 4. Herstel zonder iets te overschrijven
### Restic
Klik **Browse snapshots** bij de juiste bestemming en kies **Recover local ZIP**.
De versleutelde snapshot wordt met restic in een tijdelijke map hersteld en
geverifieerd. HostStick maakt vervolgens een NIEUWE lokale ZIP in de normale
back-upmap. Er wordt nooit direct naar een live server geschreven.
Maak de oorspronkelijke serverinstance (dezelfde naam) eerst aan op de nieuwe
stick als deze niet bestaat.

Voor Java staat de herstelde ZIP hierna in de Backups-tab. Stop de server,
bewaar de huidige wereld indien nodig en kies Restore. Voor Bedrock staat de
herstelde ZIP in data/bedrock/instances/NAAM/backups; de daadwerkelijke
wereldimport is in deze alpha handmatig: stop de Bedrock-server, bewaar de
huidige wereldmap apart, pak de ZIP uit in data/bedrock/instances/NAAM en zorg
dat de juiste officiële BDS-runtime beschikbaar is.

Onafhankelijk van HostStick kun je bij verlies van de stick de repo met de
oorspronkelijke sleutel openen via:
```
restic -r rclone:gdrive:HostStick/MijnServer/restic-v2 snapshots
restic -r rclone:gdrive:HostStick/MijnServer/restic-v2 restore SNAPSHOTID --target NIEUWE_LEGE_MAP --verify
```
Restic vraagt interactief om het wachtwoord. Voor HostStick-snapshots bevat
de doelmap de oorspronkelijke bestanden van de back-up. Zie:
https://restic.readthedocs.io/en/stable/050_restore.html

### Full ZIP
Download de ZIP uit de remote map HostStick/MijnServer/servers/NAAM of
HostStick/MijnServer/bedrock/NAAM en plaats hem in de lokale back-upopslag.
Als ZIP via een rclone crypt-remote is versleuteld, download via diezelfde
crypt-remote met rclone copyto. Zelfde Java/Bedrock-herstelroute als boven.

## 5. Wat bespaart dit?
Gratis quota (30-12-2026): Google Account 15 GB gedeeld met Gmail/Photos
(https://support.google.com/accounts/answer/9312312), OneDrive 5 GB
(https://www.microsoft.com/en-us/microsoft-365/onedrive/free-online-cloud-storage/),
Dropbox Basic 2 GB (https://www.dropbox.com/basic). Rclone en restic zijn gratis,
de cloudopslag blijft begrensd. Een reeds gecomprimeerde Minecraft-wereld
krijgt niet gegarandeerd nog veel compressie; deduplicatie bespaart vooral
op onveranderde chunks in vervolgback-ups. Bij twee onafhankelijke repositories
wordt elk nieuw blok eenmaal per bestemming bewaard; duplicatie kost dus
ruimte per bestemming, maar beschermt tegen verlies van één account/schijf.

Praktijktest met echte rclone en restic 0.20.0, twee onafhankelijke lokale
rclone-aliassen: een wereldfixture van 6 MiB met ongewijzigde region.mca en een
kleine wijziging in level.dat. De eerste snapshot vergrootte de repositories
met 6.294.488 en 6.293.798 bytes; de tweede slechts 1.952 en 1.806 bytes
(circa 99,97% minder groei in dit testvoorbeeld). Dit is geen garantie voor
een echte Minecraft-wereld. Beide repo's herstelden de eerdere data byte voor
byte; bij één verkeerd wachtwoord slaagde de andere bestemming en bleef de
lokale ZIP bewaard. Retry maakte geen dubbele snapshots. Java- en Bedrock-back-upmanagers met testbestanden
en ZIP/restic-combinaties zijn gecontroleerd. De echte externe provideraccounts,
Windows-uitvoering en live gameverbinding zijn niet getest.
