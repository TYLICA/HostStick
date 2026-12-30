# HostStick MultiServer 1.1.2 – Alpha 3

> In Alpha 4 zijn de back-upfuncties uitgebreid: zie README-HostStick-Alpha4-NL.md en de bijgewerkte README-Cloud-Backups-NL.md.

Dit is een zelfstandige testversie. Alpha 2 (Minecraft Java/Geyser/Via, native Bedrock en Assetto Corsa met raceweekend/hotlap) blijft aanwezig. De main-branch van de upstream-fork is ongewijzigd.

## Starten en upgraden
1. Pak de hele ZIP uit naar een **nieuwe map** op de externe SSD of stick. Houd je originele installatie en back-ups intact. Stop servers voordat je gegevens migreert. De basisinstallatie en afzonderlijke gamediensten staan in `README-HostStick-Alpha2-NL.md`.
2. Gebruik de launcher onder `LAUNCHERS/`, of `python api.py` op de host. Open `http://127.0.0.1:64001`. Python 3.9+ en de eigen officiële game-runtime(s) zijn nodig. Er worden geen commerciële gamebestanden of modauto's meegeleverd.
3. Test alle drie nieuwe functies eerst met een aparte kleine instance. Het adminpaneel is niet bedoeld om rechtstreeks naar internet te forwarden.

## Nieuw in Alpha 3
- **Assetto Corsa:** kies meerdere beschikbare auto's met checkboxes, selecteer een circuit en zet bij elke geselecteerde mod een door de maker toegestane downloadlink. Een aparte read-only spelerspagina kan de geselecteerde downloads en Content Manager-metadata tonen. Aanvinken is opt-in. Spelers met de gewone launcher installeren de content handmatig. Zie `README-Assetto-Content-NL.md`.
- **Minecraft Java:** importeer je eigen geëxporteerde `.mrpack` met clientmods, `config/` en `options.txt`. Review en publiceer een intrekbare spelerslink. De server zelf wordt niet aangepast, dus een bestaande vanilla-compatibele server blijft vanilla-compatibel. Modrinth en Prism kunnen MRPack importeren; de standaard Minecraft Launcher kan dat niet rechtstreeks. Zie `README-ClientPack-NL.md`.
- **Cloudback-ups:** gratis rclone-koppeling met onder andere Google Drive, OneDrive, Dropbox. Selecteer Compact ZIP (DEFLATE-9) of Maximum ZIP (LZMA). Uploads gebruiken afgeronde ZIP's; cloudfouten laten de lokale ZIP intact. Automatische planning kan back-ups van gestopte Java/Bedrock servers uploaden. Een draaiende server wordt nóóit onverwacht gestopt; voor consistente snapshots plan je een expliciet stopmoment. Cloudcapaciteit is afhankelijk van je aanbieder. Zie `README-Cloud-Backups-NL.md`.

## Teststatus
De geïntegreerde Alpha 3 is gecontroleerd met Python- en JavaScript-syntax, HTTP-integratie en synthetische Assetto Corsa-serverdata. Rclone is gecontroleerd met een lokale remote-alias en terugdownload/herstel. De echte Windows-gameclient, Minecraft-launchers, internetrelay en een echte Google Drive/OneDrive/Dropbox-account zijn nog niet getest. De oudere Alpha 2 native Bedrock-test staat in de oorspronkelijke testresultaten; de native server-runtime is niet meegeleverd.
