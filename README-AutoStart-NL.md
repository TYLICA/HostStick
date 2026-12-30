# HostStick automatisch opstarten op Windows

Optioneel, vanaf de USB-stick of een externe SSD. HostStick zelf blijft draagbaar: alleen de opstarttaak blijft op de Windows-pc achter. Bij een reboot start de taak het bestaande HostStick-portaal, waarna de ingeschakelde gameservers automatisch starten. Een in HostStick geconfigureerde draagbare Playit-agent volgt het normale gedrag van HostStick.

## Inschakelen

1. Sluit de stick aan en geef hem bij voorkeur een vaste, vrije stationsletter via **Schijfbeheer**. Laat hem aangesloten bij de reboot.
2. Start HostStick een keer normaal. Controleer of de gewenste Minecraft- of andere server start. Installeer bij ontbreken van de lokale Python-runtime eerst **tools/Setup Python (Windows).bat**. Nieuwe HostStick-servers zijn standaard ingeschakeld. Auto-start start deze allemaal. Wil je een specifieke server uitsluiten, zet dan na het stoppen van HostStick in `servers/<servernaam>/server.json` uitsluitend `"enabled": false`; laat bij gewenste servers `"enabled": true` staan.
3. Stop HostStick op de normale manier, zodat alle werelden zijn opgeslagen.
4. Rechtsklik op **tools/AutoStart HostStick (Windows).bat** en kies **Als administrator uitvoeren**, onder je eigen Windows-account.
5. Kies optie **1**, opstarten bij het starten van de pc. Geef in de lokale Windows-credentialdialoog het echte wachtwoord van je Windows-account op, niet je Windows Hello-pincode of Playit-wachtwoord. Windows Taakplanner bewaart het benodigde accountgegeven zelf; HostStick schrijft het niet naar de stick of naar logs. De taak draait met normale gebruikersrechten (niet als Administrator/SYSTEM). Als je geen Windows-wachtwoord hebt of geen beheerdersrechten kunt gebruiken, kies optie **2**, opstarten zodra je inlogt; dat vereist geen opgeslagen wachtwoord.
6. Start dezelfde tool opnieuw en kies optie **4** om de taak eenmalig te testen. Het kan een paar minuten duren voordat de server klaar is. Open http://127.0.0.1:64001 en controleer zowel het portaal als de serverstatus. Test een geconfigureerde Playit-tunnel daarna ook vanaf een andere internetverbinding.
7. Bij de volgende reboot gebeurt dit vanzelf. Optie **3** toont de taakstatus. De Windows-log op de stick staat in **logs/windows-autostart.log**; Taakplanner geeft ook het resultaat van de laatste uitvoering.

Gebruik vanuit PowerShell desgewenst direct de parameters:
    
    & ".\tools\windows-autostart.ps1" -Mode Install
    & ".\tools\windows-autostart.ps1" -Mode InstallAtLogon
    & ".\tools\windows-autostart.ps1" -Mode Status
    & ".\tools\windows-autostart.ps1" -Mode Start
    & ".\tools\windows-autostart.ps1" -Mode Remove

Deze tool gebruikt de normale PowerShell-uitvoeringsregels. Als Windows de gedownloade scriptfile blokkeert, vertrouw en deblokkeer uitsluitend het gecontroleerde bestand (rechtermuisknop, Eigenschappen, **Blokkering opheffen**) en probeer opnieuw. Geen globale wijziging naar Unrestricted nodig.

## Uitschakelen / verplaatsen

Stop HostStick altijd eerst via het normale portaal of de normale Start-Stop-launcher. Wacht tot de gameservers zijn afgesloten. Start daarna **AutoStart HostStick (Windows).bat**, kies optie **5** en verwijder de taak. Er worden geen gameserverbestanden, werelden of back-ups verwijderd. Bij verandering van stationsletter, mapnaam, Windows-account of Windows-wachtwoord: verwijder de oude taak en maak hem opnieuw aan. Als de stick verdwenen is, verwijder dan uitsluitend de bijbehorende taak **HostStick-Autostart-...** via Taakplanner.

## Wat deze functie wel en niet doet

- Start via de ingebouwde HostStick-opdracht **start --with-servers --foreground --host 127.0.0.1**, nooit via het wisselen tussen start/stop.
- Wacht maximaal drie minuten op de geregistreerde stationsletter, volumeserienummer en een willekeurig identificatiebestand op de stick. Vindt hij een andere stick op dezelfde letter, dan start hij niets. Windows probeert na een niet-succesvolle start nog maximaal twee keer. Een vergrendelde BitLocker-stick moet eerst beschikbaar zijn.
- Alleen servers met `"enabled": true` in `server.json` (standaard) worden automatisch gestart. Zorg dat EULA, Java, overige runtimes en eventuele cloud- of Playit-instellingen vooraf werken.
- Het onbeveiligde beheerportaal bindt alleen aan localhost. De spelverbinding en eventuele Playit-agent blijven los daarvan functioneren. Publiceer nooit de beheerpoort via een open tunnel.
- Slaapstand en een uitgeschakelde pc blijven een beperking: HostStick kan de pc niet inschakelen. Voor stroomuitval kan de firmware van sommige computers automatisch opstarten na herstel van stroom; stel dit zelf in de BIOS/UEFI in als je hardware dat ondersteunt.
- Automatisch starten garandeert geen nette afsluiting bij stroomuitval/een geforceerde Windows reboot. Stop HostStick waar mogelijk eerst; maak back-ups. Trek nooit een schrijvende stick uit de pc.
- De optie voor opstarten zonder Windows-login heeft een echte accountwachtwoord-authenticatie en Windows Taakplanner nodig. Een PIN is niet hetzelfde. Als lokaal beleid de taak verhindert, gebruik de login-optie.
- Windows Taakplanner-registratie en een echte fysieke reboot moeten nog op een Windows-pc worden gecontroleerd. De gegenereerde opstartopdracht wordt apart getest zonder een echte Windows-taak aan te maken.

Microsoft-documentatie: [Register-ScheduledTask](https://learn.microsoft.com/powershell/module/scheduledtasks/register-scheduledtask), [New-ScheduledTaskTrigger](https://learn.microsoft.com/powershell/module/scheduledtasks/new-scheduledtasktrigger).
