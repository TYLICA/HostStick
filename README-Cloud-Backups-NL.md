# HostStick: automatische cloudback-ups (Alpha 3)

## Gratis koppeling instellen
1. Download rclone voor je hostcomputer van https://rclone.org/downloads/ (gratis/open source). Installeer op PATH, of plaats de juiste executable als HostStick/bin/rclone.exe (Windows) / HostStick/bin/rclone (Linux/macOS).
2. Open een terminal **op de computer waarop HostStick draait**. Voer `rclone config` uit (als de executable in bin staat: Windows `.\bin\rclone.exe config`, Linux/macOS `./bin/rclone config`). Maak een remote met een herkenbare naam zoals `gdrive`, kies Google Drive, OneDrive, Dropbox of een andere aanbieder en rond de officiële inlogprocedure af. Zie https://rclone.org/docs/ en https://rclone.org/drive/.
3. Open Backups > Cloud backups in het HostStick-paneel op die computer, of via het met wachtwoord beveiligde remote-paneel. Selecteer de remote, map (bijv. HostStick/ServerStick1), compressie en vink automatisch uploaden aan. Sla op en gebruik Test saved connection. Start een echte eerste back-up met de server gestopt om ook schrijfrechten te testen.
4. Via Schedule > New task kun je een terugkerend Back up (Java) of Back up stopped Bedrock aanmaken. Kies specifieke server(s) of alles en een tijd waarop de server uitstaat. De panel-scheduler werkt zolang de HostStick aanstaat. Een gemiste tijd wordt niet achteraf ingehaald.
   - Java: bij een draaiende server kan een lokale live-back-up ontstaan, maar cloud-upload wordt overgeslagen en als zodanig gemeld. Voor een consistente cloudback-up stop je de server eerst (handmatig of via een apart expliciet geplande Stop-taak). Pas weer starten nadat de lokale ZIP klaar is.
   - Bedrock: een draaiende server wordt geheel overgeslagen, om LevelDB/worldbestanden niet half te kopiëren. Een gestopte Bedrock-server wordt wel automatisch geback-upt en geüpload. HostStick stopt geen actieve server onverwacht.
5. Cloud upload is een tweede kopie, niet een vervanging van lokale back-ups. Bij een netwerk-, quota- of accountfout blijft de lokale ZIP staan. Open Backups voor de status en Retry upload.

rclone bewaart OAuth-tokens in zijn eigen configuratie (normaal op je computer, niet in de HostStick-config). HostStick bewaart alleen remotenaam, map, schakelaar en compressie. Gebruik nooit een openbare gedeelde drive-map. Worldbestanden en serverconfiguraties kunnen wachtwoorden of privé-spelersgegevens bevatten. Voor client-side versleuteling kun je eerst een rclone crypt-remote instellen (https://rclone.org/crypt/). Bewaar de encryptiesleutels en rclone-config veilig, apart van de stick; zonder deze gegevens kan een crypt-back-up onleesbaar worden.

## Hoe klein?
- Compact ZIP: DEFLATE-compressieniveau 9 (standaard, brede compatibiliteit).
- Maximum ZIP: ZIP-LZMA (meer CPU/tijd; kan kleiner zijn, geen vaste winst). HostStick en 7-Zip kunnen deze openen. Windows Verkenner ondersteunt dit ZIP-compressietype mogelijk niet.
- Het zijn volledige snapshots, geen incrementele/deduplicerende back-ups. Minecraft regionbestanden, mods en resourcepacks zijn vaak zelf al gecomprimeerd. Er is geen garantie dat een wereld van 30 GB onder een gratis accountquotum past.
- Gratis opslag (30-12-2026): Google Account 15 GB gedeeld met Gmail/Photos (https://support.google.com/accounts/answer/9312312), OneDrive 5 GB (https://www.microsoft.com/en-us/microsoft-365/onedrive/free-online-cloud-storage/), Dropbox Basic 2 GB (https://www.dropbox.com/basic). Rclone zelf kost niets, maar provider-opslag kan betaald moeten zijn.
- HostStick gebruikt alleen one-way `rclone copyto --ignore-existing --immutable` (https://rclone.org/commands/rclone_copyto/). Geen automatische verwijdering van lokale of cloudkopieën; mislukt uploaden verwijdert nooit een lokaal bestand. Houd zelf beschikbare ruimte in de gaten.

## Herstel bij verlies stick
- Google Drive/andere webinterface: download een gekozen ZIP uit HostStick/servers/NAAM/ of HostStick/bedrock/NAAM/. Voor een crypt-remote moet je met rclone zelf downloaden en ontsleutelen: `rclone copyto gcrypt:HostStick/servers/NAAM/BESTAND.zip ./BESTAND.zip`.
- Java: maak/importeer eerst de juiste servernaam op een nieuwe HostStick, stop de server, plaats de ZIP uit de cloud in de gekozen lokale back-upopslag onder NAAM/ en ververs Backups. Selecteer Restore. De ZIP bevat een HostStick-backupmanifest. De oorspronkelijke servermap wordt vervangen.
- Bedrock: maak de juiste instance aan, stop deze, bewaar de huidige worldmap apart en pak de gekozen ZIP met 7-Zip uit in de instance-map (data/bedrock/instances/NAAM). De ZIP bevat world, settings en aanwezige packs. De juiste officiële BDS-runtime moet beschikbaar zijn. Bedrock restore is nog niet via een panelknop geïmplementeerd.
- Cloud is getest met rclone op een lokale alias; een echte Google Drive/OneDrive/Dropbox-account is niet gekoppeld of getest.

## Grote werelden
Rclone-upload gebeurt na het sluiten van de lokale ZIP. Een upload houdt alleen
die back-uptaak bezig; overige geplande taken lopen in eigen threads. Gelijktijdige
cloud-uploads worden één voor één uitgevoerd. De back-upstatus blijft daardoor
langer op actief staan bij zeer grote werelden; er is nog geen duurzame achtergrondwachtrij.
Cloud-back-up laat een gestopte server niet zelf aan- of uitgaan. Je mag hem weer
starten zodra lokaal archiveren klaar is; de cloudkopie gebruikt daarna alleen de ZIP.
Rclone vergelijkt remote-bestandsgrootte en, als de provider dit ondersteunt,
een checksum met de lokale ZIP. Externe providers zonder hash ondersteunen alleen
groottecontrole. Bij een bestaand afwijkend cloudbestand wordt dit nooit overschreven.
