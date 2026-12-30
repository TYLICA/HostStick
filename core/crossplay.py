"""Opt-in managed Minecraft Geyser and Java-protocol compatibility."""
import hashlib
import io
import json
import re
import socket
import threading
import urllib.parse
import zipfile
from pathlib import Path

PROJECTS = {"geyser": "wKkoqHrH", "viafabric": "YlKdE5VK",
            "viaversion": "P1OZGk5p", "viabackwards": "NpvuJQoq",
            "fabric-api": "P7dR8mSH"}
SOFTWARE = {"fabric": ("fabric", "mods"), "paper": ("paper", "plugins"),
            "purpur": ("paper", "plugins"), "spigot": ("spigot", "plugins")}
DEFAULTS = {"geyser": False, "via": False, "auto_update": True, "port": 19132,
            "managed": {}, "last_error": "", "allow_prerelease": False}
IDENTITIES = {"geyser": ("geyser",), "viaversion": ("viaversion", "viafabric"),
              "viabackwards": ("viabackwards",), "fabric-api": ("fabric-api", "fabric")}
def digest(data):
    return hashlib.sha512(data).hexdigest()


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".hoststick.tmp")
    if path.is_symlink() or tmp.is_symlink():
        raise ValueError("Refusing to edit a symbolic link.")
    try:
        tmp.write_bytes(data)
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()


class CrossplayManager:
    def __init__(self, servers, controller, modrinth):
        self.servers = servers
        self.controller = controller
        self.modrinth = modrinth
        self.lock = threading.RLock()

    def _load(self, server):
        root = Path(server.directory)
        path = root / ".hoststick-crossplay.json"
        if path.is_symlink():
            raise ValueError("Crossplay state is a symbolic link.")
        state = dict(DEFAULTS, managed={})
        if path.exists():
            state.update(json.loads(path.read_text(encoding="utf-8")))
        if not isinstance(state.get("managed"), dict):
            raise ValueError("Invalid crossplay manifest.")
        for kind, entry in state["managed"].items():
            if kind not in IDENTITIES or not isinstance(entry, dict) or entry.get("filename") != f"HostStick-{kind}.jar" or entry.get("folder") not in {"mods", "plugins"} or not re.fullmatch(r"[a-f0-9]{128}", str(entry.get("sha512", ""))):
                raise ValueError("Invalid managed JAR entry in crossplay manifest.")
            if (root / entry["folder"]).is_symlink():
                raise ValueError("Refusing symbolic-link managed JAR directory.")
        return root, path, state

    def _save(self, path, state):
        write_atomic(path, json.dumps(state, indent=2).encode())

    def status(self, name):
        server = self.servers.load_server(name)
        if server.server_type != "minecraft":
            raise ValueError("Minecraft only.")
        with self.lock:
            root, _, state = self._load(server)
            unmanaged = {}
            if server.software in SOFTWARE:
                folder = root / SOFTWARE[server.software][1]
                owned = {e["filename"] for e in state["managed"].values()}
                unmanaged = {kind: self._unmanaged(folder, kind, owned)
                             for kind in ("geyser", "viaversion")}
            return dict(state, unmanaged=unmanaged, software=server.software, version=server.version,
                        supported=server.software in SOFTWARE,
                        secure_access=bool(getattr(server, "secure_access", False)),
                        running=self.controller.status(name)["state"] in {"RUNNING", "STARTING", "STOPPING"})

    def _version(self, project, version, loader):
        # Prefer an exact stable release, falling back only when there is
        # no stable compatible artifact. Expose fallback maturity in UI.
        if hasattr(self.modrinth, "_json"):
            query = urllib.parse.urlencode({"loaders": json.dumps([loader]),
                                            "game_versions": json.dumps([version])})
            releases = self.modrinth._json(f"https://api.modrinth.com/v2/project/{project}/version?{query}")
            compatible = [r for r in releases if version in r.get("game_versions", [])
                          and loader in r.get("loaders", []) and r.get("project_id") == project
                          and any(f.get("filename", "").lower().endswith(".jar") for f in r.get("files", []))]
            if not compatible:
                raise ValueError(f"No compatible {project} release for {loader} Minecraft {version}.")
            stable = [r for r in compatible if r.get("version_type") == "release"]
            entry = max(stable or compatible, key=lambda r: r.get("date_published", ""))
        else:  # injected release provider for deterministic tests
            entry = self.modrinth._compatible_version(project, version, loader)
        if entry.get("project_id") != project:
            raise ValueError("Unexpected project ID from Modrinth.")
        return entry

    def _file(self, entry):
        files = [f for f in entry.get("files", []) if f.get("filename", "").lower().endswith(".jar")]
        if not files:
            raise ValueError("No compatible JAR.")
        file = next((f for f in files if f.get("primary")), files[0])
        sha = file.get("hashes", {}).get("sha512", "")
        if not re.fullmatch(r"[a-fA-F0-9]{128}", sha):
            raise ValueError("Official release has no SHA-512 hash.")
        return file, sha.lower()

    def _download(self, file, sha):
        _, data = self.modrinth._download(file)
        if digest(data) != sha or len(data) != file.get("size"):
            raise ValueError("Download failed SHA-512 or size verification.")
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            if archive.testzip() is not None:
                raise ValueError("Corrupt JAR.")
        return data

    def _identities(self, path):
        # Detect manually installed competitors without examining world data.
        result = {path.stem.lower()}
        try:
            with zipfile.ZipFile(path) as archive:
                if "fabric.mod.json" in archive.namelist():
                    result.add(str(json.loads(archive.read("fabric.mod.json")).get("id", "")).lower())
                for manifest in ("plugin.yml", "paper-plugin.yml"):
                    if manifest in archive.namelist():
                        match = re.search(r"(?m)^name:\s*['\"]?([^\r\n'\"#]+)", archive.read(manifest).decode())
                        if match:
                            result.add(match.group(1).strip().lower())
        except (OSError, ValueError, UnicodeError, zipfile.BadZipFile):
            pass
        return result

    def _unmanaged(self, folder, kind, owned):
        return [p.name for p in folder.glob("*.jar")
                if p.name not in owned and any(id.startswith(prefix) for id in self._identities(p)
                                               for prefix in IDENTITIES[kind])]

    def _change_port(self, config, port, secure=False, nethernet=False):
        lines = config.decode("utf-8").splitlines(keepends=True)
        in_bedrock = False
        found = False
        address_index = None
        transport_index = None
        section_index = None
        for i, line in enumerate(lines):
            if re.match(r"^bedrock:\s*(?:#.*)?$", line.strip("\r\n")):
                in_bedrock = True
                section_index = i
                continue
            if re.match(r"^[A-Za-z0-9_-]+:", line):
                in_bedrock = False
            if in_bedrock:
                if re.match(r"^\s+transport:", line):
                    transport_index = i
                if re.match(r"^\s+address:", line):
                    address_index = i
                m = re.match(r"^(\s+)port:\s*\d+(.*)$", line.rstrip("\r\n"))
                if m:
                    lines[i] = f"{m[1]}port: {port}{m[2]}\n"
                    found = True
                if re.match(r"^\s+clone-remote-port:", line):
                    lines[i] = re.match(r"^\s+", line)[0] + "clone-remote-port: false\n"
        if not found:
            raise ValueError("Cannot safely locate bedrock.port in Geyser config.")
        if nethernet:
            # Geyser builds >=1237 support NetherNet. Modern Bedrock clients
            # require it; prevent UDP-only RakNet configuration.
            if transport_index is None:
                lines.insert(section_index + 1, "  transport: nethernet\n")
                if address_index is not None and address_index > section_index:address_index += 1
            else:
                indent = re.match(r"^\s+", lines[transport_index])[0]
                lines[transport_index] = f"{indent}transport: nethernet\n"
        if secure:
            if address_index is None:
                lines.insert(section_index + 1, "  address: 127.0.0.1\n")
            else:
                indent = re.match(r"^\s+", lines[address_index])[0]
                lines[address_index] = f"{indent}address: 127.0.0.1\n"
        elif address_index is not None and re.match(r"^\s+address:\s*127\.0\.0\.1\s*$", lines[address_index]):
            # Only replace loopback when HostStick explicitly changes to LAN mode.
            # Existing custom interface addresses otherwise remain intact.
            pass
        return "".join(lines).encode()

    def _apply(self, server, path, previous, desired):
        root = Path(server.directory)
        if server.software not in SOFTWARE:
            raise ValueError("Select Fabric, Paper, Purpur or Spigot; Vanilla cannot load these extensions.")
        loader, location = SOFTWARE[server.software]
        folder = root / location
        if folder.is_symlink():
            raise ValueError("Refusing to edit a symbolic-link plugin directory.")
        managed = dict(previous["managed"])
        owned = {entry["filename"] for entry in managed.values()}
        # An external edit must not be overwritten, removed, or joined by a duplicate.
        for entry in managed.values():
            old = root / entry["folder"] / entry["filename"]
            if old.is_symlink() or not old.exists() or digest(old.read_bytes()) != entry["sha512"]:
                raise ValueError(f"Managed JAR {old.name} was altered or removed externally. Restore it first.")
        requested = {}
        if desired["geyser"]:
            requested["geyser"] = PROJECTS["geyser"]
        if desired["via"]:
            requested["viaversion"] = PROJECTS["viafabric"] if loader == "fabric" else PROJECTS["viaversion"]
        plan = {}
        changes = {}
        only_disable = ((previous["geyser"] and not desired["geyser"]) or
                        (previous["via"] and not desired["via"])) and not (
                        (desired["geyser"] and not previous["geyser"]) or
                        (desired["via"] and not previous["via"]))
        pinned = {}
        for kind, project in list(requested.items()):
            duplicate = self._unmanaged(folder, kind, owned)
            if duplicate:
                raise ValueError(f"Existing unmanaged {kind} installation: {', '.join(duplicate)}. HostStick will not replace it.")
            old = managed.get(kind)
            if only_disable and old and old["game"] == server.version and old["folder"] == location:
                pinned[kind] = old
                continue
            try:
                entry = self._version(project, server.version, loader)
            except ValueError:
                if kind != "viaversion" or loader != "fabric":
                    raise
                # ViaVersion's official Fabric distribution, if available for this exact version.
                project = PROJECTS["viaversion"]
                entry = self._version(project, server.version, loader)
            if kind == "viaversion" and loader == "fabric" and project == PROJECTS["viafabric"] and entry.get("version_type") in {"alpha", "beta"}:
                try:
                    alternative = self._version(PROJECTS["viaversion"], server.version, loader)
                    if alternative.get("version_type") == "release":
                        entry = alternative
                except (ValueError, RuntimeError, OSError):
                    pass
            if entry.get("version_type") in {"alpha", "beta"} and not desired["allow_prerelease"]:
                raise ValueError(f"{kind}: only a {entry['version_type']} build is available for {server.version}. Enable prerelease downloads explicitly if you want to test it.")
            plan[kind] = entry
        # Resolve the explicitly supported official dependency; reject unknown dependencies.
        for entry in list(plan.values()):
            for dep in entry.get("dependencies", []):
                if dep.get("dependency_type") != "required":
                    continue
                project = dep.get("project_id")
                if project == PROJECTS["fabric-api"] and loader == "fabric":
                    if not self._unmanaged(folder, "fabric-api", owned):
                        plan["fabric-api"] = self._version(project, server.version, loader)
                        if dep.get("version_id") and plan["fabric-api"].get("id") != dep["version_id"]:
                            raise ValueError("Required Fabric API version does not match latest compatible build.")
                elif project in (v.get("project_id") for v in plan.values()):
                    continue
                else:
                    raise ValueError("This release has an additional required dependency. Install a supported release manually.")
        installed = dict(pinned)
        for kind, entry in plan.items():
            if entry.get("version_type") in {"alpha", "beta"} and not desired["allow_prerelease"]:
                raise ValueError(f"{kind}: {entry['version_type']} build requires prerelease opt-in.")
            old = managed.get(kind)
            if (old and old.get("game") == server.version and old["folder"] == location
                and old.get("project") == entry.get("project_id") and old.get("date_published")
                and entry.get("date_published") and old["date_published"] > entry["date_published"]):
                installed[kind] = old  # never silently downgrade an installed newer build
                continue
            file, sha = self._file(entry)
            filename = f"HostStick-{kind}.jar"
            target = folder / filename
            old = managed.get(kind)
            if target.is_symlink() or (target.exists() and filename not in owned):
                raise ValueError(f"Will not overwrite unmanaged {filename}.")
            if not old or old["sha512"] != sha or old["folder"] != location:
                changes[target] = self._download(file, sha)
            installed[kind] = {"filename": filename, "folder": location, "sha512": sha,
                               "version": entry["version_number"], "project": entry["project_id"],
                               "game": server.version, "version_type": entry.get("version_type", "unknown"),
                               "date_published": entry.get("date_published", "")}
        for kind, old in managed.items():
            if kind == "fabric-api" and kind not in installed:
                installed[kind] = old  # other mods may rely on it
            elif kind not in installed or old["folder"] != installed[kind]["folder"]:
                changes[root / old["folder"] / old["filename"]] = None
        if desired["geyser"]:
            conf = root / ("config/Geyser-Fabric/config.yml" if loader == "fabric" else "plugins/Geyser-Spigot/config.yml")
            if conf.parent.is_symlink() or conf.is_symlink():
                raise ValueError("Refusing symbolic-link Geyser configuration.")
            if conf.exists():
                raw = conf.read_bytes()
            else:
                jar = folder / installed["geyser"]["filename"]
                data = changes.get(jar) or jar.read_bytes()
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    names = [n for n in archive.namelist() if n == "config.yml" or n.endswith("/config.yml")]
                    raw = next((archive.read(n) for n in names if b"bedrock:" in archive.read(n)), None)
                    if raw is None:
                        # Current Geyser uses Configurate with generated defaults.
                        # Start from its documented v4 schema; modern Geyser
                        # migrates remote -> java and populates missing defaults.
                        # https://github.com/GeyserMC/Geyser/blob/master/core/src/main/java/org/geysermc/geyser/configuration/ConfigMigrations.java
                        raw = b"bedrock:\n  port: 19132\n  clone-remote-port: false\nremote:\n  auth-type: online\nconfig-version: 4\n"
            if getattr(server, "secure_access", False):
                desired["bound_loopback"] = True
            elif previous.get("bound_loopback"):
                raw = re.sub(rb"(?m)^(  address: )127\.0\.0\.1[ \t]*$", rb"\g<1>0.0.0.0", raw)
                desired["bound_loopback"] = False
            b = re.search(r"-b(\d+)", str(installed["geyser"].get("version","")))
            nethernet = bool(b and int(b.group(1))>=1237)
            changes[conf] = self._change_port(raw, desired["port"], bool(getattr(server, "secure_access", False)), nethernet)

        # All release resolution, downloads and config checks occur before touching live files.
        old_files = {p: p.read_bytes() if p.exists() else None for p in changes}
        desired = dict(desired, managed=installed, last_error="")
        try:
            for p, data in changes.items():
                if data is None:
                    p.unlink()
                else:
                    write_atomic(p, data)
            self._save(path, desired)
        except Exception:
            for p, data in old_files.items():
                if data is None:
                    if p.exists():
                        p.unlink()
                else:
                    write_atomic(p, data)
            raise
        return desired

    def configure(self, name, data):
        with self.lock:
            server = self.servers.load_server(name)
            if server.server_type != "minecraft":
                raise ValueError("Minecraft only.")
            if self.controller.status(name)["state"] in {"RUNNING", "STARTING", "STOPPING"}:
                raise ValueError("Stop the server before changing crossplay. HostStick will not restart it automatically.")
            _, path, old = self._load(server)
            desired = dict(old)
            for key in ("geyser", "via", "auto_update", "allow_prerelease"):
                if key in data:
                    if not isinstance(data[key], bool):
                        raise ValueError("Toggle must be a boolean.")
                    desired[key] = data[key]
            if "port" in data:
                port = data["port"]
                if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
                    raise ValueError("Bedrock port must be 1–65535.")
                if port == int(server.port):
                    raise ValueError("Use a different port from the Java server.")
                desired["port"] = port
            self._apply(server, path, old, desired)
            return self.status(name)

    def before_start(self, server):
        if server.server_type != "minecraft":
            return
        with self.lock:
            _, path, old = self._load(server)
            if not (old["geyser"] or old["via"]):
                return
            if old["geyser"]:
                port=int(old["port"])
                if port==int(server.port) or port==int(getattr(server,"management_port",0) or 0):
                    raise ValueError("Geyser requires its own free TCP and UDP port.")
                probes=[]
                try:
                    for kind in (socket.SOCK_STREAM,socket.SOCK_DGRAM):
                        probe=socket.socket(socket.AF_INET,kind);probes.append(probe)
                        probe.bind(("127.0.0.1" if getattr(server,"secure_access",False) else "0.0.0.0",port))
                except OSError as e:
                    raise ValueError(f"Geyser TCP/UDP port {port} is already in use. Choose a different Bedrock port.") from e
                finally:
                    for probe in probes:probe.close()
            if old["geyser"] and getattr(server, "secure_access", False):
                # Never allow release lookup failure or disabled auto-update
                # to bypass HostStick's LAN-off setting.
                root = Path(server.directory)
                conf = root / ("config/Geyser-Fabric/config.yml" if server.software == "fabric" else "plugins/Geyser-Spigot/config.yml")
                if not conf.is_file() or conf.parent.is_symlink() or conf.is_symlink():
                    raise ValueError("Cannot safely restrict Geyser to localhost.")
                write_atomic(conf, self._change_port(conf.read_bytes(), old["port"], True))
                old["bound_loopback"] = True
                self._save(path, old)
            elif old["geyser"] and old.get("bound_loopback"):
                root = Path(server.directory)
                conf = root / ("config/Geyser-Fabric/config.yml" if server.software == "fabric" else "plugins/Geyser-Spigot/config.yml")
                if not conf.is_file() or conf.parent.is_symlink() or conf.is_symlink():
                    raise ValueError("Cannot safely restore LAN access.")
                raw = re.sub(rb"(?m)^(  address: )127\.0\.0\.1[ \t]*$", rb"\g<1>0.0.0.0", conf.read_bytes())
                write_atomic(conf, raw)
                old["bound_loopback"] = False
                self._save(path, old)
            if not old["auto_update"]:
                return
            try:
                self._apply(server, path, old, old)
            except Exception as error:
                # A failed update must not prevent use of an already valid existing setup.
                root = Path(server.directory)
                valid = bool(old["managed"]) and all(
                    (root / e["folder"] / e["filename"]).is_file()
                    and digest((root / e["folder"] / e["filename"]).read_bytes()) == e["sha512"]
                    and e["game"] == server.version
                    for e in old["managed"].values())
                self._save(path, dict(old, last_error=str(error)))
                if not valid:
                    raise RuntimeError(f"Crossplay update refused: {error}") from error
