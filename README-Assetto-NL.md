# HostStick 1.1.2 – Assetto Corsa Alpha 2
Gebaseerd op de MIT-licentie en bronversie van HostStick (commit 59290d2f0cf01f66c10b7290524285c8a79a1cec). Minecraft blijft beschikbaar. Dit is een afzonderlijke testbuild, niet Competizione of EVO.

## Windows starten (Assetto Corsa uit 2014)
1. Pak de ZIP uit naar een nieuwe map. Gebruik **niet** je bestaande HostStick-map als eerste test. Python 3.9+ is nodig; de gewone HostStick Setup Python launcher blijft aanwezig.
2. Installeer via je eigen Steam-account het officiële Assetto Corsa Dedicated Server-programma. Of gebruik de complete bijbehorende dedicated-servermap uit je legale installatie (de map met `acServer.exe`, `cfg/server_cfg.ini`, `cfg/entry_list.ini`, en de server-side `content`-map).
3. Kopieer **de inhoud** van die map naar `runtime/assetto/` in de nieuwe HostStick-map. De executable, cfg en content moeten direct onder die map staan. Voor Linux is een daadwerkelijk werkende native `acServer` executable vereist; deze alpha start Wine niet automatisch.
4. Voor de **echte circuitkaart**: kopieer `map.png` en `data/map.ini` uit je eigen AC game-installatie, voor het gekozen circuit en layout, naar dezelfde relatieve map in `runtime/assetto/content/tracks/<track>/<layout>/` (laat layout weg voor een circuit zonder sublayout). Geen baan- of autopakketten worden meegeleverd. Zonder kaartbestanden werkt de gemeten GPS-trace ook, maar dat is geen volledige baanplattegrond.
5. Start via `LAUNCHERS/Start-Stop HostStick (Windows).bat`. Open http://127.0.0.1:64001 en kies Assetto Corsa links.
6. Maak een race-server, kies beschikbare circuit- en auto-ID's, gridgrootte, poorten, training/kwalificatie/racelengte, wachtwoorden en druk op Save configuration. Start server.
7. Verbind Assetto Corsa met je server-IP en gamepoort. Gebruik **LAN** voor de eerste test (standaard TCP/UDP 9600, HTTP 8081). Plugin/Timing UDP-poorten zijn uitsluitend voor lokale server-telemetrie. Het paneel toont alle deelnemers zodra er UDP-pakketten binnenkomen. De auto-indicatoren gebruiken wereldcoördinaten x/z en de schaal en offsets van de echte kaart.

## Wat deze alpha doet
- Afzonderlijke serverconfiguraties; bij eerste start kopieert HostStick de lokale server-template naar `data/assetto/instances/<id>/server/`, zodat instanties niet elkaars configuraties wijzigen.
- Server starten/stoppen en logs bekijken. Poorten per instance, LAN-config, practice, kwalificatie en race; publieke entry slots.
- Server-UDP v4: sessie, namen, auto's, snelheid, versnelling, RPM, echte positie, laptijd, cut count en klassement bij lap-completed. Live racevolgorde is een **voorlopige** schatting uit ronden en splinepositie; laatste officiële rang staat apart. Kwalificatieverschillen zijn gebaseerd op beste geldige ronde. Geen intervallen in race of sectoren zolang brondata niet is gevalideerd.
- Pace per sessie: gemiddelde geldige rondetijd, snelste, gemiddelde minus beste, sample-standaardafwijking, beste–slechtste, geldige en ongeldige rondes. Historische sessies gebruiken de volledige opgeslagen lapgeschiedenis. Alleen voltooid zonder gemelde track cuts telt mee. Eén ronde geeft geen betrouwbaar consistentiecijfer.
- Circuitkaart met meebewegende, genummerde auto's; selectie van bestuurder; historie van maximaal de laatste 200 ronden in de interface (JSONL blijft lokaal bewaard).
- Minecraft-code is behouden; racepanelen gebruiken een separate API.

## Hotlapchallenge of raceweekend
Kies in Server setup de modus **Hotlap challenge** (standaard) of **Complete race weekend**. Raceweekend laat training, kwalificatie en race doorlopen in de Kunos-server, met instellingen voor de duur en het aantal ronden. Hotlap gebruikt uitsluitend een practice-sessie, met LOOP_MODE=1. De standaard native practiceperiode is 1440 minuten (24 uur) en is instelbaar, met maximaal 30240 minuten (21 dagen). De native limieten zijn nog niet op de echte Kunos-binary getest. De challenge zelf loopt standaard 21 kalenderdagen (instelbaar 1–90), onafhankelijk van afzonderlijke practice-sessies, of de pc tijdelijk uit staat, en herstarts. Hij begint bij de eerste serverstart of via New challenge. Bij de deadline tellen nieuwe ronden niet meer mee; de server blijft zo nodig practice draaien. De oude ranglijst blijft beschikbaar via de archive selector. Sluit een lopende challenge handmatig af als je de regels wilt wijzigen.

Het Hotlap-klassement telt alleen voltooide practice-ronden op de ingestelde baan/layout, met een geïdentificeerde bestuurder en toegestane auto, binnen de challengeperiode. Ronden met gemelde track cuts zijn niet geldig. Rangschikking op beste ronde; pace-positie op gemiddelde van minstens drie geldige ronden, beste drie gemiddelde, aantal pogingen en spreiding. Alle deelnemers blijven zichtbaar, ook offline. Vergelijk dezelfde auto met het auto-filter. De sessiestatistieken blijven apart, zodat je na een practice-reset een nieuwe pace-meting kunt doen naast het 3-weekse totaal. De server bewaart alleen gehashte bestuurderidentificatie (voor hereniging na opnieuw verbinden) en scores, geen ruwe Steam GUID in de rondetijdhistorie.

## Belangrijke grenzen
De echte AC-binary en het echte spel zijn niet beschikbaar in de testomgeving. De volledige HTTP/UDP-keten is getest met een synthetische UDP-protocol-v4 fixture en een fictieve circuitkaart; dit is geen ingame test. Steam-binaries en beschermde game-assets worden niet meegeleverd. Geen automatische downloads via Steam, geen AC relay/internet-forwarding, geen kampioenschapssysteem, geen exacte sectoren of live race-gaps in deze eerste alpha. De ingebouwde upstream-only updater is voor deze testbuild uitgeschakeld, zodat die de aangepaste bestanden niet overschrijft. De openbare fork main blijft upstream volgen.

Gebruik het HostStick-adminpaneel alleen op een vertrouwd lokaal netwerk of loopback. De oorspronkelijke lokale HostStick-panel API heeft geen LAN-authenticatie. Open het adminpaneel nooit rechtstreeks op internet. Zoals gebruikelijk moet je hostcomputer aanblijven. Test eerst in een aparte map, voordat je echte racebestanden of Minecraft-servers migreren.

## Protocolreferenties
- [Kunos UDP protocol example](https://github.com/minolin/acplugins/tree/master/acplugins4net/acRemoteServerUDP_Example)
- [Protocol v4 lap message structure](https://github.com/minolin/acplugins/tree/master/acplugins4net/acPlugins4net/messages)
- [Circuit map parameters](https://github.com/JustaPenguin/assetto-server-manager/blob/master/content_tracks.go)
