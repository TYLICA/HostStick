# HostStick MultiServer | 1.1.2 Alpha 4

**WARNING: This project was made using AI. This MultiServer branch is experimental.**

HostStick is a free, open-source (MIT), portable server manager that runs from a USB stick, external SSD or folder. This fork extends the original [HostStick](https://github.com/dancrafthero/HostStick) with Minecraft Java, Minecraft Bedrock and Assetto Corsa server management in one browser panel.

> The multiserver-alpha branch contains these experimental additions. The main branch follows upstream and is kept separate.

## What's included

| Area | Features |
|---|---|
| Portable manager | Windows, Linux and macOS launchers, browser administration on port 64001, console, logs, player management, memory and game settings, scheduling and local backups. |
| Minecraft Java | Vanilla, Fabric, Paper, Purpur and the original HostStick-supported server software. Search and install compatible mods and plugins through Modrinth. |
| Geyser crossplay | Optional Bedrock-to-Java crossplay. HostStick selects Geyser-Fabric or Geyser-Spigot for the chosen server software and checks compatible updates before a normal start. |
| Java version compatibility | Independent ViaVersion/ViaFabric toggle; automatic version-specific update checks. |
| Native Minecraft Bedrock | Separate official Bedrock Dedicated Server instance, settings, console, player list and stopped-world backup scheduling. No Geyser required. |
| Recommended client modpack | Import an optional .mrpack with curated client-side mods, configurations and keybinds. Review and publish a revocable player link. No changes to the server's installed mods or vanilla compatibility. |
| Assetto Corsa (2014) | Manage dedicated races with practice, qualifying and race sessions; live circuit map, timing, position, valid laps, average pace, consistency and saved session history. |
| Hotlap challenges | Long-running challenges (21 days by default) using repeated practice sessions; persistent leaderboard, fastest lap, best three and average pace, even across server restarts. |
| Custom race content | Select installed cars and tracks; provide authorized download links for the selected content through a separate read-only player page and Content Manager integration. |
| Cloud and duplicate backups | Independent destinations via rclone, including Google Drive, OneDrive, Dropbox and a configured local disk alias. Choose full ZIP or encrypted, compressed, deduplicating Restic snapshots per destination. |
| Backup safety and recovery | ZIP DEFLATE-9 or optional LZMA; stopped-server snapshots for cloud consistency; independent upload status/retry; local ZIP remains after a failed transfer. Recover a Restic snapshot into a new local ZIP before restoring. No automatic remote pruning or deletion. |

### Compatibility notes

- Geyser and ViaVersion require compatible server versions and software. Unsupported combinations are rejected; pre-release builds require opting in. Java authentication remains enabled. Floodgate is not automatically installed. ViaVersion primarily lets newer clients join older supported versions, not the reverse.
- The recommended client pack is optional and intended for servers that already allow vanilla clients. Launchers supporting MRPack (e.g. Modrinth App and Prism Launcher) can import it; the standard Minecraft Launcher cannot import it directly.
- Bedrock Dedicated Server is a separate native runtime, documented for Windows x64 and Linux x64. Assetto Corsa means the original 2014 game, not ACC or EVO. Game runtimes, paid DLC and third-party mods are not bundled.
- Content Manager may offer supported custom content download links. Its real client integration still needs a practical test. Standard Assetto Corsa launcher users install custom content manually.

## Requirements

- Python 3.9 or later; the original **Setup Python** launcher can place Python on the drive.
- For Java servers: compatible Java (8, 17, 21 or 25), either system-installed or fetched using tools/fetch-java.
- For native Bedrock: download the [official Bedrock Dedicated Server](https://www.minecraft.net/download/server/bedrock) for your supported OS and place the full runtime in the appropriate directory. See the [Bedrock guide](README-Bedrock-NL.md).
- For Assetto Corsa: provide your own official dedicated-server files from the game installation. See the [Assetto Corsa guide](README-Assetto-NL.md).
- For optional cloud backups: [rclone](https://rclone.org/downloads/), and [Restic](https://restic.net/) 0.20+ for deduplication. Cloud storage quotas and credentials are yours to manage; neither tool nor a cloud account is bundled.
- Prefer an external SSD for large worlds and frequent backups.

## Install and run

1. Download this **[MultiServer Alpha branch ZIP](https://github.com/TYLICA/HostStick/archive/refs/heads/multiserver-alpha.zip)**, or clone with:

   git clone --branch multiserver-alpha https://github.com/TYLICA/HostStick.git

2. Extract into a new folder on your drive. Keep existing installations, worlds and backups intact; stop servers before migrating data.
3. Launch the appropriate file in LAUNCHERS/.
4. Open **http://127.0.0.1:64001**. Select the game server type in the panel.

| System | Launcher |
|---|---|
| Windows | Start-Stop HostStick (Windows).bat |
| Linux x64 | Start-Stop HostStick (Linux x64) |
| Linux ARM64 | Start-Stop HostStick (Linux arm64) |
| macOS | Start-Stop HostStick (macOS).command |

See [launcher documentation](LAUNCHERS/README.md). Never unplug the drive while HostStick or a server is running.

Local players can join on the LAN. For remote players, the original project supports [HostStick-Relay](https://github.com/dancrafthero/HostStick-Relay), which you set up separately. Do not expose the unprotected local administration port directly to the internet. Custom player download links are a separate sharing feature; only publish content you have permission to distribute.

## Playit.gg (Minecraft Java)

### Portable agent (experimental)

In the local HostStick panel, open a Java server, choose **PLAYIT.GG > Portable setup > Connect & publish this server**. HostStick downloads the official Playit v2.1.1 daemon for Windows x64/x86 or Linux x64/arm64 and verifies its pinned SHA-256. It runs from `runtime/playit/` using private stdin/stdout IPC, without a Windows service or an exposed management socket.

Open the displayed Playit claim link, sign in to your existing Playit account **on playit.gg**, and approve this dedicated self-managed agent. Keep the dialog open; when the daemon is ready, HostStick requests one Minecraft Java tunnel for this server's actual game port (64005+), with local IP 127.0.0.1. It retrieves and saves the assigned player address automatically; existing external Playit tunnels are not repurposed. Account verification, agent/tunnel limits and Playit availability still apply; HostStick does not purchase allocations or bypass provider limits. If automatic creation is rejected, use the manual external-tunnel option below.

HostStick stores **only the agent key**, not your Playit account password. The official daemon writes its key to `runtime/playit/agent.key`. This folder is private: never publish it, copy it into server backups, or share the USB with others while linked. It is ignored by Git. A lost stick should be treated as a lost agent credential: revoke the agent in your Playit account. On FAT/exFAT there is no filesystem ACL protection. Only the localhost panel may perform account/tunnel operations; the remote/LAN panel cannot access the claim link.

The agent starts automatically when HostStick starts after successful linking. **Stop agent** stops all this stick's Playit tunnels and disables its autostart, but retains the key; **Remove this tunnel** deletes only the selected dedicated tunnel and may release its address. If HostStick reassigns a game port, the agent is stopped to avoid forwarding the old destination; remove the stale managed tunnel and reconnect. Never expose the HostStick admin panel through Playit. A running agent and assigned address do not prove external reachability.

Validation: SHA-256 verified official Windows x64 and Linux x64 downloads; native Linux daemon private stdio handshake and shutdown with no account, HTTP/local-only access tests and mocked cloud provisioning. The live account-claim and actual remote Minecraft connection require a real Playit account and remain unverified.

### External agent (manual alternative)

For friends outside your network without port forwarding, install the official [Playit agent](https://playit.gg/) on the HostStick computer, link it to your Playit account, and create a Minecraft Java tunnel on the [tunnels dashboard](https://playit.gg/account/tunnels).

1. In the HostStick server overview, note the **LOCALHOST** game port (for example 64005).
2. In Playit, configure that tunnel's origin to **127.0.0.1** and this exact game port, not the default 25565 unless your server really uses that port.
3. In the HostStick overview, use **PLAYIT.GG > Set up**. Paste the Playit **Public Address** (hostname, hostname:port, or public IPv4:port), then Save. Copy it for friends. Each Java server has its own saved address.
4. Keep both the game server and Playit agent running. Test from another network.

The saved address is shown on the server card and detail page. It survives restarting HostStick and can be edited or cleared by the local host or authenticated remote admin. No Playit key or password is stored. HostStick does not provision/manage the external tunnel or claim it is online; verify the tunnel in Playit. The original HostStick Relay is independent and can stay off. Never tunnel the HostStick administration port. Enable the Minecraft whitelist and keep online authentication enabled.

## Windows automatic startup

Open **tools/AutoStart HostStick (Windows).bat** as your own user with administrator approval for Task Scheduler registration. Choose automatic startup at boot (the task runs under your Windows account, no interactive sign-in required) or the no-password login-trigger option. The stick must remain connected and its matching volume must be accessible. The boot task uses HostStick's existing start mode and starts enabled servers, with a localhost-only administration panel; the configured portable Playit agent starts with HostStick. See [Windows auto-start instructions (NL)](README-AutoStart-NL.md). This is optional and can be removed from the same tool.

## Backups

**Backups > Cloud & duplicate backups** lets you configure more than one independent destination. The free software does not provide unlimited free cloud storage. Use your own private remote and keep the Restic repository password independently of the USB drive.

- **Full ZIP:** DEFLATE level 9 for compatibility or LZMA for stronger compression.
- **Restic:** stores encrypted, compressed content chunks. Unchanged chunks are reused across snapshots, so repeated backups can use much less storage. A separate destination has its own recovery copy.
- **Automatic schedules:** choose a stopped-server backup schedule. HostStick does not unexpectedly stop a running game; cloud backups are created from confirmed stopped snapshots.
- **Recovery:** inspect snapshots, reconstruct a separate local ZIP, and then restore consciously. No automatic pruning or overwrite of a live world.

In a local test fixture, the initial Restic repository was approximately 6 MB at each of two destinations; a tiny change produced only about 2 KB of additional repository data per destination. Both repositories restored successfully. This is a test example, not a guarantee of savings on every Minecraft world.

## Guides and release history

| Release | Additions |
|---|---|
| Alpha 1 | Assetto Corsa race server integration, live map and timing, session pace and history. |
| Alpha 2 | 21-day hotlap challenges, Geyser/Via toggles with update checks, native Bedrock server. |
| Alpha 3 | Custom car/track selection and player downloads, optional Java client MRPack sharing, scheduled compressed rclone ZIP backups. |
| **Alpha 4** | Multiple independent backup destinations, Restic deduplication, per-destination status, safe snapshot-to-ZIP recovery, Windows runtime fixes, direct public IPv4 display, per-server Playit address display, experimental portable Playit account claim and tunnel provisioning, optional Windows boot/logon startup. |

- [Alpha 4 quick start (NL)](README-HostStick-Alpha4-NL.md)
- [Alpha 3 overview (NL)](README-HostStick-Alpha3-NL.md)
- [Geyser and Via](README-Crossplay.md)
- [Native Bedrock (NL)](README-Bedrock-NL.md)
- [Recommended client modpacks (NL)](README-ClientPack-NL.md)
- [Assetto Corsa and hotlaps (NL)](README-Assetto-NL.md)
- [Custom cars, tracks and downloads (NL)](README-Assetto-Content-NL.md)
- [Cloud, duplicate and deduplicated backups (NL)](README-Cloud-Backups-NL.md)

## Test status

The tests/ directory contains automated validation and results. The Alpha 3 combined build passed 90 automated checks (one native test skipped); Alpha 4 additionally passed ten backup tests, HTTP integration and a Chromium UI workflow, including actual Restic/rclone local-repository tests with successful recovery and failure isolation. Native Bedrock dedicated-server startup was tested on Linux in Alpha 2. Assetto Corsa data and protocol tests use fictional race fixtures.

A real Windows Assetto Corsa game session, Content Manager auto-download, live Geyser multiplayer, Minecraft launcher import and actual cloud provider accounts have not yet been verified. This is an alpha, not a production-ready release.

## Project layout

| Path | Purpose |
|---|---|
| api.py, hoststick.py | Panel and command-line entry points |
| LAUNCHERS/, tools/ | Launchers and utilities |
| core/, panel/ | Server managers, integration modules and web panel |
| bin/ | Original relay tunnel agents |
| restic-password.py | Local password helper for Restic repositories |
| config/, runtime/ | Configuration and locally provided runtimes |
| servers/, data/, logs/, backups/ | Runtime server files, data and backups |
| tests/ | Regression tests and test reports |

## Credits and license

Based on [dancrafthero/HostStick](https://github.com/dancrafthero/HostStick). The original upstream credits and MIT license are preserved. See [LICENSE](LICENSE).


## Windows runtime hotfix (30 December 2026)

- Fixed PowerShell variable interpolation in `tools/fetch-python.ps1` and `tools/fetch-java.ps1`.
- Python setup checks the official CPython archive SHA-256 and extraction exit code.
- Java setup uses ZIP extraction for Windows Temurin JREs 8, 17, 21 and 25, validates `java.exe`, and preserves incomplete existing runtime directories.
- Existing Alpha 4 users can stop HostStick and replace only those two scripts in `tools/`; keep worlds, config and backups unchanged. Run the existing Setup Python launcher again if needed. These fixes are included in new downloads of the `multiserver-alpha` branch.
- PowerShell syntax and Java ZIP installation/re-run with local fixtures passed; a real Windows-host install was not tested.


## Direct internet address in the server panel

When a Minecraft Java server page is opened on the HostStick computer (localhost), the address card shows a **PUBLIC IP** row with the host's detected public IPv4 and that game's own port. The lookup uses api.ipify.org over HTTPS, sends no account information, and is cached in memory for five minutes (failed checks retry after 30 seconds). It is not exposed on the unauthenticated LAN or remote relay panel.

This address is **not proof that the server is reachable**. Keep LAN access enabled, restart if changing access, forward only the game's TCP port to the HostStick computer in your router, and allow that port in the firewall. Friends use the displayed address. CGNAT, double NAT, VPN or proxy may prevent direct hosting. If direct access is not available, use an independently configured relay/tunnel instead. Never forward the admin panel port.
