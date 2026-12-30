"""Reviewed optional MRPack imports and revocable player downloads; never installed on server."""
import contextlib
import hashlib
import html
import json
import os
import re
import secrets
import stat
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from urllib.parse import quote, urlsplit

MAX_PACK_BYTES = 512 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024
MAX_CONFIG_BYTES = 4 * 1024 * 1024
MAX_ENTRIES = 4000
HOSTS = {"cdn.modrinth.com", "github.com", "raw.githubusercontent.com", "gitlab.com"}
LOADERS = {"fabric-loader", "quilt-loader", "forge", "neoforge"}
CONFIG_SUFFIXES = {".json", ".json5", ".toml", ".cfg", ".properties", ".txt",
                   ".conf", ".ini", ".yaml", ".yml", ".xml", ".snbt"}
BUNDLE_SUFFIXES = {"mods": {".jar"}, "resourcepacks": {".zip"}, "shaderpacks": {".zip"}}
NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
TOKEN_RE = re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST_RE = re.compile(r"[0-9a-f]{64}")
VERSION_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,127}")
SECRET_NAME = re.compile(r"(?:account|credential|password|token|secret|session|auth|private.?key)", re.I)
SECRET_VALUE = re.compile(
    r'''(?im)(?:["']?(?:access[_-]?token|refresh[_-]?token|api[_-]?key|client[_-]?secret|password|passwd|authorization|private[_-]?key|session[_-]?id)["']?\s*[:=]\s*["']?(?!["'\s,}\]]|null\b|false\b|none\b)[^\s"',}\]]+)'''
)
WINDOWS_RESERVED = re.compile(r"^(?:con|nul|prn|aux|com[1-9]|lpt[1-9])(?:\.|$)", re.I)


def short_text(value, field, limit):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"Invalid pack {field}.")
    return value


def safe_parts(value):
    if not isinstance(value, str) or not value or len(value) > 400 or "\\" in value:
        raise ValueError("Unsafe pack path.")
    parts = value.rstrip("/").split("/")
    if any(not p or p in {".", ".."} or p.endswith((".", " "))
           or any(ord(c) < 32 or ord(c) == 127 or c in ':<>|?*"' for c in p)
           or WINDOWS_RESERVED.match(p) for p in parts):
        raise ValueError("Unsafe pack path.")
    return parts


def file_kind(parts):
    if parts == ["options.txt"]:
        return "settings"
    if len(parts) >= 2 and parts[0] == "config":
        if any(SECRET_NAME.search(p) for p in parts[1:]):
            raise ValueError("Potentially private config path: " + "/".join(parts))
        if Path(parts[-1]).suffix.lower() in CONFIG_SUFFIXES:
            return "settings"
    if parts[0] in BUNDLE_SUFFIXES and len(parts) == 2:
        if Path(parts[-1]).suffix.lower() in BUNDLE_SUFFIXES[parts[0]]:
            return "bundle"
    raise ValueError("Only client settings, mods, resourcepacks and shaderpacks are supported: " + "/".join(parts))


def _validate_url(url):
    if not isinstance(url, str) or not url or len(url) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ValueError("Invalid mod download address.")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.hostname not in HOSTS or parsed.username or parsed.password
            or parsed.port not in (None, 443) or parsed.fragment or parsed.query or not parsed.path):
        raise ValueError("Use direct public HTTPS artifact URLs from Modrinth/GitHub/GitLab, without query strings or credentials.")
    return parsed.hostname


def _check_settings(data, display):
    if len(data) > MAX_CONFIG_BYTES:
        raise ValueError("Config is too large: " + display)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeError as error:
        raise ValueError("Only UTF-8 text configuration can be shared: " + display) from error
    if "\x00" in text or "-----BEGIN PRIVATE KEY-----" in text or SECRET_VALUE.search(text):
        raise ValueError("Potential credential in configuration: " + display)


def inspect_pack(path, server_version, allow_bundles=False):
    """Validate metadata, content types, paths and sizes; never download/execute mods."""
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXPANDED:
                raise ValueError("Too many files or excessive unpacked pack size.")
            names, override_paths, settings, bundles = set(), set(), [], []
            for entry in entries:
                parts = safe_parts(entry.filename)
                key = "/".join(parts).casefold()
                if key in names:
                    raise ValueError("Duplicate or case-conflicting pack path.")
                names.add(key)
                if stat.S_ISLNK(entry.external_attr >> 16) or (entry.flag_bits & 1):
                    raise ValueError("Symbolic links and encrypted archive members are not allowed.")
                if parts == ["modrinth.index.json"] and not entry.is_dir():
                    if entry.file_size > MAX_CONFIG_BYTES:
                        raise ValueError("Pack index is too large.")
                    continue
                if parts[0] not in {"overrides", "client-overrides"}:
                    raise ValueError("Only the mod index and client overrides are supported. Remove extra files or server overrides.")
                if entry.is_dir():
                    if len(parts) > 1 and (parts[1] not in {"config", *BUNDLE_SUFFIXES}):
                        raise ValueError("Unexpected override directory.")
                    continue
                rel = parts[1:]
                if not rel:
                    raise ValueError("Invalid override path.")
                kind = file_kind(rel)
                dest = "/".join(rel)
                if dest.casefold() in override_paths:
                    raise ValueError("Conflicting override destinations: " + dest)
                override_paths.add(dest.casefold())
                if kind == "settings":
                    if entry.file_size > MAX_CONFIG_BYTES:
                        raise ValueError("Config is too large: " + dest)
                    _check_settings(archive.read(entry), dest)
                    settings.append(dest)
                else:
                    if not allow_bundles:
                        raise ValueError("Bundled mod/resource/shader file detected. Only enable bundled files if you have permission to redistribute every one.")
                    bundles.append(dest)
            try:
                raw_index = archive.read("modrinth.index.json")
                _check_settings(raw_index, "modrinth.index.json")
                index = json.loads(raw_index.decode("utf-8"))
            except KeyError as error:
                raise ValueError("Missing modrinth.index.json. Export a .mrpack from your launcher.") from error
            if (not isinstance(index, dict) or type(index.get("formatVersion")) is not int
                    or index.get("formatVersion") != 1 or index.get("game") != "minecraft"
                    or not set(index).issubset({"formatVersion", "game", "name", "summary", "versionId", "files", "dependencies"})):
                raise ValueError("Unsupported Modrinth pack format.")
            name = short_text(index.get("name"), "name", 160)
            version = short_text(index.get("versionId"), "version", 128)
            if not VERSION_RE.fullmatch(version):
                raise ValueError("Pack version must contain letters, numbers, '.', '_', '+' or '-'.")
            deps = index.get("dependencies")
            if not isinstance(deps, dict) or not set(deps).issubset({"minecraft", *LOADERS}):
                raise ValueError("Unsupported pack dependencies.")
            game_version = deps.get("minecraft")
            if not isinstance(game_version, str) or not VERSION_RE.fullmatch(game_version):
                raise ValueError("Pack Minecraft version missing or invalid.")
            if server_version and game_version != server_version:
                raise ValueError(f"Pack Minecraft {game_version} does not match server {server_version}.")
            loaders = {k: v for k, v in deps.items() if k != "minecraft"}
            if len(loaders) > 1 or any(not isinstance(v, str) or not VERSION_RE.fullmatch(v) for v in loaders.values()):
                raise ValueError("Invalid loader dependencies.")
            files = index.get("files")
            if not isinstance(files, list) or len(files) > MAX_ENTRIES:
                raise ValueError("Invalid mod download list.")
            targets, hosts, download_bytes, seen = [], set(), 0, set(override_paths)
            for item in files:
                if not isinstance(item, dict) or not set(item).issubset({"path","hashes","env","downloads","fileSize"}):
                    raise ValueError("Invalid mod file metadata.")
                target = item.get("path")
                if not isinstance(target, str) or target.endswith("/"):
                    raise ValueError("Invalid mod file path.")
                parts = safe_parts(target)
                if file_kind(parts) != "bundle":
                    raise ValueError("External downloads must be mods, resourcepacks or shaderpacks.")
                if target.casefold() in seen:
                    raise ValueError("Duplicate mod file destination.")
                seen.add(target.casefold())
                env = item.get("env")
                if env is not None:
                    if (not isinstance(env, dict) or set(env) != {"client", "server"}
                            or any(not isinstance(x,str) or x not in {"required", "optional", "unsupported"} for x in env.values())):
                        raise ValueError("Invalid environment metadata.")
                    if env["client"] == "unsupported":
                        raise ValueError("Server-only file in client pack: " + target)
                hashes = item.get("hashes")
                if (not isinstance(hashes, dict) or any(
                        not isinstance(hashes.get(k), str) or not re.fullmatch(r"[a-fA-F0-9]{%d}" % n, hashes[k])
                        for k, n in (("sha1", 40), ("sha512", 128)))):
                    raise ValueError("Missing or invalid Modrinth file hashes.")
                downloads = item.get("downloads")
                if not isinstance(downloads, list) or not downloads or len(downloads) > 8:
                    raise ValueError("Invalid mod download list.")
                hosts.update(_validate_url(url) for url in downloads)
                size = item.get("fileSize")
                if type(size) is not int or size < 0:
                    raise ValueError("Invalid mod file size.")
                download_bytes += size
                targets.append(target)
            if archive.testzip() is not None:
                raise ValueError("The archive failed its ZIP integrity check.")
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, UnicodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid or corrupt .mrpack archive.") from error
    return {"name": name, "version": version, "minecraft": game_version, "loader": loaders,
            "download_files": sorted(targets), "download_bytes": download_bytes,
            "download_hosts": sorted(hosts), "settings": sorted(settings), "bundled": sorted(bundles)}


class ClientPackManager:
    def __init__(self, servers):
        self.servers = servers
        self.lock = threading.RLock()

    def _root(self, name):
        if not isinstance(name, str) or not NAME_RE.fullmatch(name):
            raise FileNotFoundError("Pack unavailable.")
        server = self.servers.load_server(name)
        if server.server_type != "minecraft":
            raise ValueError("Java Minecraft only.")
        root = Path(server.directory) / ".hoststick-client-pack"
        if root.is_symlink() or Path(server.directory).is_symlink():
            raise ValueError("Refusing symbolic-link pack directory.")
        return server, root

    def _load(self, root):
        path = root / "release.json"
        if path.is_symlink():
            raise ValueError("Refusing symbolic-link pack metadata.")
        if not path.exists():
            return {}
        state = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or not DIGEST_RE.fullmatch(str(state.get("sha256", ""))):
            raise ValueError("Invalid pack metadata.")
        return state

    def _save(self, root, state):
        fd, tmp = tempfile.mkstemp(prefix=".state-", dir=root)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                json.dump(state, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp, root / "release.json")
        finally:
            Path(tmp).unlink(missing_ok=True)

    def _pack(self, root, state):
        path = root / (state["sha256"] + ".mrpack")
        if path.is_symlink() or not path.is_file() or path.stat().st_size != state.get("size"):
            raise FileNotFoundError("Pack unavailable.")
        return path

    def _compatible(self, server, state):
        return bool(state and (not server.version or state.get("minecraft") == server.version))

    def status(self, name):
        with self.lock:
            server, root = self._root(name)
            state = self._load(root)
            if not state:
                return {"present": False, "published": False}
            self._pack(root, state)
            valid_token = isinstance(state.get("token"), str) and TOKEN_RE.fullmatch(state["token"])
            published = bool(valid_token and self._compatible(server, state))
            public = {k: v for k, v in state.items() if k != "token"}
            prefix = "/client-pack/" + quote(name, safe="") + "/"
            return dict(public, present=True, published=published,
                        compatible=self._compatible(server, state),
                        share_path=(prefix + state["token"] + "/") if published else "",
                        download_path="/api/servers/" + quote(name, safe="") + "/client-pack/download")

    def upload(self, name, stream, length, allow_bundles=False):
        if type(length) is not int or not (0 < length <= MAX_PACK_BYTES):
            raise ValueError("Upload a .mrpack between 1 byte and 512 MiB.")
        with self.lock:
            server, root = self._root(name)
            root.mkdir(exist_ok=True)
            previous = self._load(root)
            fd, tmp = tempfile.mkstemp(prefix=".upload-", dir=root)
            digest = hashlib.sha256()
            try:
                with os.fdopen(fd, "wb") as file:
                    left = length
                    while left:
                        chunk = stream.read(min(left, 1024 * 1024))
                        if not chunk:
                            raise ValueError("Upload was incomplete.")
                        digest.update(chunk)
                        file.write(chunk)
                        left -= len(chunk)
                summary = inspect_pack(tmp, server.version, allow_bundles=allow_bundles)
                sha256 = digest.hexdigest()
                path = root / (sha256 + ".mrpack")
                if path.is_symlink():
                    raise ValueError("Refusing symbolic-link pack file.")
                os.replace(tmp, path)
                state = dict(summary, size=length, sha256=sha256, uploaded_at=int(time.time()), token="")
                self._save(root, state)
                if previous.get("sha256") and previous["sha256"] != sha256:
                    with contextlib.suppress(OSError):
                        (root / (previous["sha256"] + ".mrpack")).unlink()
                return self.status(name)
            finally:
                Path(tmp).unlink(missing_ok=True)

    def publish(self, name, reviewed, expected_sha256):
        if reviewed is not True:
            raise ValueError("Review private settings, client-only compatibility and redistribution rights before publishing.")
        with self.lock:
            server, root = self._root(name)
            state = self._load(root)
            if not self._compatible(server, state):
                raise ValueError("Upload a pack matching the current server version.")
            if expected_sha256 != state.get("sha256"):
                raise ValueError("Pack changed; review its current contents first.")
            path = self._pack(root, state)
            actual = hashlib.sha256()
            with path.open("rb") as file:
                for chunk in iter(lambda: file.read(1024 * 1024), b""):
                    actual.update(chunk)
            if actual.hexdigest() != expected_sha256:
                raise ValueError("Pack changed on disk. Re-import it for review.")
            state["token"] = secrets.token_urlsafe(32)
            self._save(root, state)
            return self.status(name)

    def unpublish(self, name):
        with self.lock:
            _, root = self._root(name)
            state = self._load(root)
            if state:
                state["token"] = ""
                self._save(root, state)
            return self.status(name)

    def open_admin(self, name):
        with self.lock:
            _, root = self._root(name)
            state = self._load(root)
            if not state:
                raise FileNotFoundError("Pack unavailable.")
            return self._pack(root, state).open("rb"), self._filename(name, state)

    def open_public(self, name, token):
        if not isinstance(token, str) or not TOKEN_RE.fullmatch(token):
            raise FileNotFoundError("Pack unavailable.")
        with self.lock:
            server, root = self._root(name)
            state = self._load(root)
            expected = state.get("token", "")
            if not expected or not isinstance(expected,str) or not secrets.compare_digest(expected, token) or not self._compatible(server, state):
                raise FileNotFoundError("Pack unavailable.")
            filename = self._filename(name, state)
            handle = self._pack(root, state).open("rb")
            # Refuse to serve bytes changed on disk after the administrator
            # approved this exact release; use the verified open descriptor.
            try:
                actual = hashlib.sha256()
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    actual.update(chunk)
                if actual.hexdigest() != state["sha256"]:
                    raise FileNotFoundError("Pack unavailable.")
                handle.seek(0)
                return handle, filename, state
            except Exception:
                handle.close()
                raise

    @staticmethod
    def _filename(name, state):
        if not VERSION_RE.fullmatch(str(state.get("version",""))):
            raise ValueError("Invalid pack version.")
        return name + "-" + state["version"] + ".mrpack"

    @staticmethod
    def player_page(state):
        title = html.escape(state["name"])
        version = html.escape(state["version"])
        mc = html.escape(state["minecraft"])
        return f"""<!doctype html><html lang="nl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} - Optioneel modpack</title><style>
body{{max-width:680px;margin:9vh auto;padding:24px;color:#e5eee7;background:#111713;font:16px/1.6 system-ui}} a{{color:#80ef9d}} .download{{display:inline-block;background:#80ef9d;color:#102617;padding:12px 20px;border-radius:8px;font-weight:bold}}</style>
<h1>{title}</h1><p>Versie {version} · Minecraft Java {mc}</p>
<p>Dit is het aanbevolen, optionele clientmodpack. Je mag ook met een gewone vanilla Minecraft-client verbinden.</p>
<p><a class="download" href="download" download>Download .mrpack</a></p>
<h2>Installeren</h2><ol><li>Importeer het .mrpack-bestand als een nieuw profiel in Modrinth App of Prism Launcher.</li>
<li>Andere launchers die het .mrpack-formaat ondersteunen kunnen het ook importeren.</li>
<li>Start het nieuwe profiel en voeg de gebruikelijke server toe. Keybinds en instellingen worden uit het pack overgenomen voor zover daarin meegeleverd.</li></ol>
<p>Heb je alleen de standaard Minecraft Launcher? Open de .mrpack als ZIP. Installeer de modloader uit dependencies in modrinth.index.json, download de bestanden uit de manifestlijst via hun originele downloadlinks en plaats de inhoud van overrides en client-overrides in je nieuwe profiel. Het standaardprogramma importeert .mrpack niet rechtstreeks.</p>
<p>Installeer mods alleen wanneer je de uitgever en bestanden vertrouwt.</p></html>""".encode("utf-8")
