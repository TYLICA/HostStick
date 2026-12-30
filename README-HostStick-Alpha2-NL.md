# HostStick Multi-server – Alpha 2

Dit is de draagbare testversie van HostStick 1.1.2 met drie aparte servermodi. De bronbasis is dancrafthero/HostStick / TYLICA/HostStick. De upstream main blijft ongewijzigd.

## Begin
1. Pak de hele ZIP uit naar een nieuwe map op een SSD/stick; gebruik bij voorkeur een externe SSD. Test eerst naast je bestaande server.
2. Gebruik de originele HostStick-launcher in LAUNCHERS en open http://127.0.0.1:64001. Python 3.9+ is nodig; er zijn setup-launchers. Java-serverversies gebruiken de door HostStick ondersteunde Java-runtime.
3. Links kies je Minecraft Java, Minecraft Bedrock of Assetto Corsa. De nieuwe modi bewaren hun eigen serverbestanden en werelden lokaal op de drive. Houd de hostcomputer aan en stop alle servers voor het verwijderen van de drive.

## Minecraft Java + crossplay
Maak je Java-server zoals gebruikelijk aan. Bij **Overview → Crossplay & Java version compatibility** kun je Geyser en ViaVersion/ViaFabric onafhankelijk aanvinken. Stop eerst de server, klik Save / check now en start hem opnieuw. Automatische updates checken vóór volgende normale start; er is geen geforceerde restart. Voor eigen Fabric-mods kies Fabric. Paper is mijn aanbevolen plugin-server, Purpur ondersteunt de Paper-pluginbestanden en Spigot alleen waar officiële versiemetadata dat aangeeft. Vanilla kan geen van beide rechtstreeks laden.

De manager zoekt bij Modrinth officiële bestanden met expliciete gameversie/loader-tags, verifieert SHA-512 en bewaart de vorige goede bestanden bij gestopte updatefouten. Bestaande handmatig geïnstalleerde Geyser/Via-bestanden worden niet overschreven: het paneel meldt deze als extern beheerd. ViaVersion geeft ondersteuning voor **nieuwere** Java-clients op oudere servers, niet automatisch oudere op nieuwere (ViaBackwards is hiervoor nodig). Java-authenticatie blijft aan. Floodgate is nog niet automatisch ingebouwd; Bedrock-spelers hebben dus een Java-account nodig zolang Floodgate niet apart correct geïnstalleerd en geconfigureerd is. Geyser kan geen client-verplichte Fabric-mods zoals Lunar Frontier 1-op-1 porten. 

Actuele metadata gecontroleerd op 30 december 2026: Geyser Fabric ondersteunt 26.4.1, niet 26.4 volgens officiële metadata en setupdocumentatie. Voor 26.4.1 staan er op Modrinth voorlopig Geyser-beta's en ViaVersion/ViaFabric-prereleases; de **Allow beta/alpha releases**-optie staat daarom standaard uit en vereist een bewuste keuze. HostStick weigert ongedocumenteerde versiecombinaties. Recente Geyser gebruikt NetherNet; TCP én UDP op de toegewezen poort zijn nodig. Kies bijvoorbeeld Java crossplay 19134 en BDS 19132/19133 als je ze tegelijk wilt draaien. LAN uit wordt gerespecteerd; wijzig de netwerktoegang alleen bewust en herstart. Open het adminpaneel nooit rechtstreeks op internet.

Meer: README-Crossplay.md, https://geysermc.org/wiki/geyser/setup/.

## Minecraft Bedrock
Aparte officiële BDS, geen Java of Geyser. [Download de echte Minecraft Bedrock Dedicated Server](https://www.minecraft.net/nl-nl/download/server/bedrock) voor Windows x64 of Ubuntu Linux x64; accepteer bij de download zelf de voorwaarden. Pak de volledige ZIP uit in runtime/bedrock/windows of runtime/bedrock/linux. Maak de instance in het Bedrock-paneel. Je kunt starten/stoppen, consolecommando's sturen, spelers en logs bekijken, serverinstellingen wijzigen en gestopte werelden back-uppen. Default online-mode/allow-list aan. Voeg genodigden met allowlist add toe. Officiële serverversie 1.26.71.1 echt getest op Linux; geen clientverbinding of Windows-run getest. Runtime-download/update is handmatig en gamebestanden worden niet meegeleverd. Zie README-Bedrock-NL.md.

## Assetto Corsa
Volledige training→kwalificatie→race of langdurige hotlapchallenge (standaard 21 dagen met 24 uur practice-loop). Bestlap, gemiddelde pace, beste 3 gemiddelde, spreiding, geldige en ongeldige ronden en archief. De live map gebruikt echte serverposities; kopieer bijbehorende map.png/data/map.ini uit je eigen AC-installatie. Originele AC uit 2014, niet ACC/EVO. Plaats eigen officiële dedicated server in runtime/assetto. Sessie- en challengeberekeningen, native protocolvorm, proces lifecycle en browser zijn getest met een synthetische AC-server; geen echte game-run. Zie README-Assetto-NL.md.

De app-updater voor upstream-only releases is expres uitgeschakeld in deze custom alpha om uitbreidingen niet te overschrijven. Bewaar runtime, servers, data, config en backups apart wanneer je een testupdate overzet. De originele HostStick-licentie en credits blijven behouden.
