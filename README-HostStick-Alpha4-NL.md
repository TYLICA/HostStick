# HostStick MultiServer 1.1.2 – Alpha 4

Alpha 4 behoudt alle Alpha 3-functies: Minecraft Java/Geyser/Via, native Bedrock,
optionele client-MRPack, Assetto Corsa met raceweekend/hotlap en custom content.
Zie README-HostStick-Alpha3-NL.md en de afzonderlijke handleidingen voor die functies.

**Nieuw:** meerdere onafhankelijke cloud/back-upbestemmingen, per bestemming
een volledige ZIP of een versleutelde, gecomprimeerde en deduplicerende restic-repository.
De bestaande lokale ZIP blijft staan. Herstel een restic-snapshot naar een nieuwe lokale ZIP
zonder een live wereld te wijzigen. Beide nieuwe functies zijn optioneel en staan standaard uit.

1. Pak de hele ZIP uit naar een nieuwe map op je externe SSD/stick en houd
   de vorige installatie/back-ups intact. Stop servers voordat je migreert.
2. Start via LAUNCHERS of python api.py. Open het paneel op http://127.0.0.1:64001.
3. Backups > Cloud & duplicate backups. Volg README-Cloud-Backups-NL.md voor de
   optionele lokale installatie van gratis rclone en restic, koppeling, wachtwoord
   buiten de stick, planning en herstel. Rclone/restic worden niet meegebundeld.
4. Test eerst met een kleine, gestopte Java- of Bedrock-server. Upload geen
   servergegevens naar een openbare folder.

De oude Alpha 3 single-remote instelling migreert automatisch naar één ZIP-bestemming.
De repositorywachtwoorden en rclone-credentials horen bij de hostcomputer/OS-gebruiker.
Bewaar het exacte repo-wachtwoord los van de stick om herstel op een andere host mogelijk te maken.

Testresultaten: zie tests/alpha4-backup-results.txt. Geen echte Google Drive/OneDrive/
Dropbox-account gekoppeld en geen werkelijke Windows-host of live gameverbinding getest.
