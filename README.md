# HostStick

**WARNING: This project was made using AI. Roughly 95% of the actual code is vibe-coded.**

**HostStick is a portable Minecraft server manager that runs from a USB stick
or a folder, with a clean web control panel in your browser.** Plug in a drive,
start HostStick, and manage Minecraft servers: create them, pick a version, edit
settings, manage players, install mods, all from one simple panel. Nothing gets
installed on the computer.

> HostStick is free and open source (MIT). There is no account and nothing to
> buy.

---

## What you get

- **Portable:** runs from a USB stick, external drive, or any folder, on
  Windows, Linux or macOS.
- **One web panel:** everything is managed on port 64001.
- **Server softwares:** Vanilla, Paper, Purpur, Fabric, Forge, NeoForge, Spigot,
  Bukkit and Sponge, each with its own version list.
- **Advanced configuration:** a broad set of settings and options, such as
  player databases, gamerules, memory configuration and more.
- **Mods & plugins:** search and install straight from Modrinth.
- **Backups & schedules:** automatic backups and scheduled restarts.
- **Play with friends:** local Wi-Fi players join directly; for friends outside
  your network HostStick uses a relay (set up separately, see below).

---

## Requirements

HostStick is a Python app that starts Minecraft servers, so it needs Python and
Java. You have two ways to provide them:

- **Python 3.9 or newer.** Use the Python already on your computer, or put one
  on the drive with the **Setup Python** launcher (needs internet once). Once a
  Python is on the drive, that stick works on any machine.
- **Java**, to actually run Minecraft servers. Which version a server needs
  depends on the Minecraft version (Java 8, 17, 21 or 25), and HostStick picks
  the right one for you. Use the Java on your computer, or fetch one onto the
  drive with the `tools/fetch-java` scripts (needs internet once).

Either way nothing is *installed* on the computer. Other things to know:

- **A USB stick, external drive, or plain folder** to hold everything.
- **Admin permissions** may be needed on some systems. On Windows, letting a
  server through the firewall triggers a permission prompt.

---

## Install (put it on a USB stick or drive)

There is nothing to install: HostStick is portable and runs from wherever it
lives. To "install" it, just copy the folder onto your drive.

1. Download this project: on GitHub click **Code**, then **Download ZIP**, and
   unzip it. (Or, with git:
   `git clone https://github.com/dancrafthero/HostStick.git`.)
2. Plug in your USB stick or external drive.
3. Copy the whole `HostStick` folder onto the drive.
   - **Windows:** open the drive in File Explorer and drag the folder in.
   - **macOS:** open the drive in Finder and drag the folder in.
   - **Linux:** copy it with your file manager, or
     `cp -r HostStick /media/<you>/<DRIVE>/`.
4. Done. You can now run HostStick from that drive on any computer.

Tips:
- Format the drive as **exFAT**, so it works on every OS out of the box.
- **Never** unplug the drive while HostStick is running; use the launcher to
  stop it first so your worlds are saved.

---

## Run it

Start HostStick, then open the panel in your browser at
**`http://127.0.0.1:64001`**. (You can also reach the panel from other devices
using a local (LAN) or relay address that starts with `http://`.)

Everything you double-click lives in one folder, **`LAUNCHERS/`**, one file per
system (full details: [`LAUNCHERS/README.md`](LAUNCHERS/README.md)):

| System        | Launcher                                |
|---------------|-----------------------------------------|
| Windows       | `Start-Stop HostStick (Windows).bat`    |
| Linux (x64)   | `Start-Stop HostStick (Linux x64)`      |
| Linux (arm64) | `Start-Stop HostStick (Linux arm64)`    |
| macOS         | `Start-Stop HostStick (macOS).command`  |

Double-click yours: it starts HostStick if it is stopped, or stops it (saving
your worlds first) if it is running. On Linux pick x64 for a normal PC or arm64
for ARM. It is a native program because Linux file managers only run an
executable on double-click (scripts and `.desktop` files just open in an
editor).

HostStick is a Python 3 app but needs no Python install: the launchers use the
Python on the drive (`runtime/python/`) if present, or a system Python 3
otherwise. If a computer has neither, run `tools/Setup Python ...` once (needs
internet). The launchers only open the panel; they do not open a browser for
you, and you can close their window (HostStick keeps running).

---

## Playing with friends

- **Same Wi-Fi:** friends join using your computer's address and the server's
  port. No setup needed.
- **Anywhere else:** HostStick uses a relay (similar to playit.gg). The relay
  server is open source, see the
  [HostStick-Relay](https://github.com/dancrafthero/HostStick-Relay) repo, and
  you run it yourself on an always-on machine (a home server, Raspberry Pi, or a
  cheap VPS). Once it is running, open **Relay** in the panel and connect.

---

## Project layout

| Path | What it is |
|------|------------|
| `api.py` | panel entry point |
| `hoststick.py` | command-line entry point |
| `LAUNCHERS/` | the double-click launchers, one per OS ([`LAUNCHERS/README.md`](LAUNCHERS/README.md)) |
| `tools/` | extra launchers (Setup Python, Tasks) and helper scripts |
| `panel/` | the web panel (HTML/CSS/JS) |
| `core/` | server management, panel API, relay client |
| `bin/` | the relay tunnel agent (client side) |
| `config/` | default configuration |
| `runtime/` | bundled Python, Java and the relay agent (not part of the code download) |
| `servers/`, `data/`, `logs/`, `backups/` | created automatically at runtime |

---

## License

MIT, see [LICENSE](LICENSE).
