"""Private, portable official Playit v2.1.1 daemon integration.

Uses the official release's stdio IPC, self-managed device claim and API schema.
No account/password input, no arbitrary host/port, no exposed IPC socket.
"""
import hashlib
import json
import os
import platform
import queue
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "2.1.1"
BASE = "https://api.playit.gg"
RELEASE = "https://github.com/playit-cloud/playit-agent/releases/download/v" + VERSION + "/"
ASSETS = {
    ("Windows", "amd64"): ("playitd-windows-x86_64-signed.exe", "7b39d362b045b929e93c52a389172bfc0f323c4e0578255854391a9478d0b636"),
    ("Windows", "x86"): ("playitd-windows-x86-signed.exe", "958bd822893f122de645c238a2e0fffa9917ab276f2df18e443b6ea4d28b206c"),
    ("Linux", "amd64"): ("playit-linux-amd64", "b7ec3d5894257881b47b0955f67c5e23961338c934e5fdbbabfe44ad9330eb09"),
    ("Linux", "aarch64"): ("playit-linux-aarch64", "99e3ad83e8c84976be530cd16f08edf952319cb4f3a3e84d2a2117e689c6373f"),
}
UUID = re.compile(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", re.I)

class PlayitError(ValueError):
    pass

class APIError(PlayitError):
    def __init__(self, value):
        # Never report provider response bodies, headers, secrets, or login links.
        self.code = value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value) else "RequestRejected"
        super().__init__("Playit: " + self.code + ". Check your account verification, free tunnel allowance or dashboard.")

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def api_call(path, data, key=None):
    if path not in {"/claim/setup", "/claim/exchange", "/v1/agents/rundata", "/v1/tunnels/create", "/v1/tunnels/config", "/tunnels/delete"}:
        raise PlayitError("Unsupported Playit operation.")
    headers = {"Content-Type":"application/json","Accept":"application/json"}
    if key:
        headers["Authorization"] = "Agent-Key " + key
    request = urllib.request.Request(BASE + path, json.dumps(data).encode(), headers, method="POST")
    try:
        # Never send the Agent-Key to a redirected destination.
        with urllib.request.build_opener(NoRedirect()).open(request, timeout=8) as response:
            result = json.loads(response.read(2_000_001))
    except urllib.error.HTTPError as error:
        try:
            result = json.loads(error.read(65536))
        except (ValueError, OSError):
            raise PlayitError("Playit API rejected the request. Check the Playit dashboard.") from None
    except (OSError, ValueError, UnicodeError):
        raise PlayitError("Playit API unavailable. Check your internet connection.") from None
    if not isinstance(result, dict):
        raise PlayitError("Unexpected Playit response.")
    if result.get("status") != "success":
        raise APIError(result.get("data"))
    return result.get("data")

class PortablePlayit:
    def __init__(self, root=None, api=api_call):
        self.root = Path(root) if root else Path(__file__).resolve().parent.parent / "runtime" / "playit"
        self.key_path = self.root / "agent.key"
        self.flag = self.root / "enabled"
        self.api = api
        self.lock = threading.RLock()
        self.process = None
        self.frames = None
        self.sequence = 0
        self.job = None
        self.cancel = threading.Event()
        self.claim_url = ""
        self.phase = "idle"
        self.error = ""

    @staticmethod
    def asset():
        arch = platform.machine().lower()
        arch = {"x86_64":"amd64", "amd64":"amd64", "i386":"x86","i686":"x86","x86":"x86","arm64":"aarch64","aarch64":"aarch64"}.get(arch, arch)
        return ASSETS.get((platform.system(), arch))

    def _binary(self):
        asset = self.asset()
        if not asset:
            raise PlayitError("Portable Playit currently supports Windows x64/x86 and Linux x64/arm64.")
        return self.root / asset[0], asset[1]

    @staticmethod
    def _digest(path):
        h = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()

    def install(self):
        path, digest = self._binary()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_file() and self._digest(path) == digest:
            return path
        tmp = path.with_suffix(path.suffix + ".tmp")
        try:
            with urllib.request.urlopen(RELEASE + path.name, timeout=30) as response, tmp.open("wb") as target:
                count = 0
                while True:
                    if self.cancel.is_set():
                        raise PlayitError("Setup cancelled.")
                    chunk = response.read(65536)
                    if not chunk: break
                    count += len(chunk)
                    if count > 40_000_000: raise PlayitError("Playit download too large.")
                    target.write(chunk)
            if self._digest(tmp) != digest:
                raise PlayitError("Official Playit download failed SHA-256 verification.")
            tmp.chmod(0o700)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        return path

    @staticmethod
    def _read(pipe, frames):
        try:
            for line in pipe:
                if len(line) > 2_000_000: break
                try: frames.put_nowait(json.loads(line))
                except (ValueError, queue.Full): break
        finally:
            try: frames.put_nowait(None)
            except queue.Full: pass

    def _receive(self):
        try: result = self.frames.get(timeout=8)
        except queue.Empty: raise PlayitError("Playit daemon did not respond.") from None
        if not isinstance(result, dict):
            raise PlayitError("Playit daemon stopped.")
        return result

    def _request(self, kind, **fields):
        self.sequence += 1
        rid = self.sequence
        request = {"ipc_version":3,"request_id":rid,"request":{"type":kind, **fields}}
        if not self.running():
            raise PlayitError("Playit daemon is not running.")
        try:
            self.process.stdin.write(json.dumps(request) + "\n")
            self.process.stdin.flush()
        except (OSError, ValueError):
            raise PlayitError("Playit daemon disconnected.") from None
        frame = self._receive()
        if frame.get("message_kind") != "response" or frame.get("data",{}).get("request_id") != rid:
            raise PlayitError("Unexpected Playit daemon response.")
        response = frame["data"]["response"]
        if response.get("type") == "error":
            raise PlayitError("Playit daemon refused the command.")
        return response.get("data")

    def running(self):
        return self.process is not None and self.process.poll() is None

    def _start(self, install=False):
        if self.running(): return
        path, digest = self._binary()
        if install:
            path = self.install()
        elif not path.is_file() or self._digest(path) != digest:
            raise PlayitError("Portable Playit component missing or invalid; use Connect to download it again.")
        self.frames = queue.Queue(maxsize=32)
        self.process = subprocess.Popen([str(path), "--ipc", "stdio", "--secret-path", str(self.key_path)],
            cwd=str(self.root), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0)
        threading.Thread(target=self._read,args=(self.process.stdout,self.frames),daemon=True).start()
        try:
            hello = self._receive()
            if hello.get("message_kind") != "hello" or hello.get("data",{}).get("protocol",{}).get("ipc_version") != 3:
                raise PlayitError("Incompatible Playit daemon protocol.")
        except Exception:
            self._stop()
            raise

    def _stop(self):
        process, self.process = self.process, None
        if process:
            try:
                if process.stdin: process.stdin.close() # official graceful stop
                process.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                try: process.terminate(); process.wait(timeout=3)
                except (OSError, subprocess.TimeoutExpired):
                    try: process.kill(); process.wait(timeout=3)
                    except (OSError, subprocess.TimeoutExpired): pass
            finally:
                if process.stdout: process.stdout.close()

    def _key(self):
        try: key = self.key_path.read_text(encoding="utf-8").strip()
        except OSError: raise PlayitError("Link Playit first.") from None
        if not re.fullmatch(r"[a-fA-F0-9]{32,512}", key) or len(key) % 2:
            raise PlayitError("Invalid agent key; revoke the agent in Playit before reconnecting.")
        return key

    def _claim(self):
        code = secrets.token_hex(5)
        try:
            with self.lock:
                self.phase = "installing"
                self._start(install=True)
                if self.key_path.is_file():
                    self._key()
                    self.flag.touch()
                    self.phase = "linked"
                    return
            # This is the official CLI self-managed browser claim, not account login scraping.
            deadline = time.monotonic() + 600
            while not self.cancel.is_set() and time.monotonic() < deadline:
                result = self.api("/claim/setup", {"code":code,"agent_type":"self-managed","version":"playit "+VERSION})
                if result == "UserRejected": raise PlayitError("Playit setup was declined.")
                with self.lock:
                    self.phase = "claim"
                    self.claim_url = "https://playit.gg/claim/" + code
                if result == "UserAccepted":
                    response = self.api("/claim/exchange", {"code":code})
                    key = response.get("secret_key") if isinstance(response,dict) else None
                    if not isinstance(key,str) or not re.fullmatch(r"[a-fA-F0-9]{32,512}",key) or len(key)%2:
                        raise PlayitError("Unexpected Playit agent key.")
                    with self.lock:
                        if self.cancel.is_set(): return
                        self._request("set_secret",secret=key)
                        self._key() # official daemon stored it in its private file
                        self.flag.touch()
                        self.phase = "linked"
                    return
                if result not in ("WaitingForUserVisit","WaitingForUser"):
                    raise PlayitError("Unexpected Playit claim response.")
                self.cancel.wait(2)
            if not self.cancel.is_set():
                raise PlayitError("Playit claim expired; use Connect again.")
        except (OSError, PlayitError) as error:
            with self.lock:
                self.phase = "error"
                self.error = str(error) if isinstance(error, PlayitError) else "Could not install or start portable Playit."
                self._stop()
        finally:
            with self.lock:
                self.claim_url = ""
                if self.cancel.is_set(): self._stop()

    def connect(self):
        with self.lock:
            if self.job and self.job.is_alive(): return self.status()
            self.cancel.clear()
            self.error = ""
            self.phase = "installing"
            self.job = threading.Thread(target=self._claim,daemon=True,name="playit-claim")
            self.job.start()
            return self.status()

    def disconnect(self):
        self.cancel.set()
        with self.lock:
            self.flag.unlink(missing_ok=True)
            self._stop()
            self.claim_url = ""
            self.phase = "idle"
            self.error = ""
        return self.status()

    def shutdown(self):
        self.cancel.set()
        with self.lock: self._stop() # preserve opt-in for next reboot

    def supervise(self):
        if not (self.flag.is_file() and self.key_path.is_file()) or self.cancel.is_set(): return
        with self.lock:
            if self.job and self.job.is_alive(): return
            if self.running(): return
            try:
                self._start()
                self.phase = "linked"
                self.error = ""
            except (OSError, PlayitError):
                self.phase = "error"
                self.error = "Portable agent could not start; reopen setup and Connect."

    def status(self):
        with self.lock:
            ready = False
            if self.running() and self.key_path.is_file() and self.phase == "linked":
                try:
                    lifecycle = self._request("get_state")
                    ready = isinstance(lifecycle,dict) and lifecycle.get("state") == "running"
                except PlayitError:
                    self._stop()
            return {"ready":ready,"supported":bool(self.asset()),"linked":self.key_path.is_file(),
                    "agent_running":self.running(),"phase":self.phase,"error":self.error,
                    "claim_url":self.claim_url,"version":VERSION,
                    "autostart":self.flag.is_file()}

    def _rundata(self):
        data = self.api("/v1/agents/rundata",{},self._key())
        if not isinstance(data,dict) or not UUID.fullmatch(str(data.get("agent_id",""))):
            raise PlayitError("Unexpected agent information.")
        if data.get("permissions",{}).get("is_self_managed") is not True:
            raise PlayitError("This agent is not self-managed. Use the dedicated HostStick claim.")
        return data

    @staticmethod
    def _match(data, marker):
        matches = [t for t in (data.get("tunnels",[]) + data.get("pending",[])) if t.get("name") == marker]
        if len(matches) > 1: raise PlayitError("Multiple matching tunnels; resolve them in Playit dashboard.")
        if matches and not UUID.fullmatch(str(matches[0].get("id",""))):
            raise PlayitError("Invalid tunnel information.")
        return matches[0] if matches else None

    @staticmethod
    def _config(port):
        return {"fields":[{"name":"local_ip","value":"127.0.0.1"},{"name":"local_port","value":str(port)}]}

    def publish(self, marker, port, create=True, existing_id=None):
        if not re.fullmatch(r"HostStick-[a-f0-9]{24}",marker) or type(port) is not int or not 64005 <= port <= 65535:
            raise PlayitError("Only a HostStick Minecraft game port can be published.")
        with self.lock:
            if not self.running() or not self.flag.is_file():
                raise PlayitError("Connect and start the portable Playit agent first.")
            data = self._rundata()
            item = self._match(data,marker)
            if item is None and existing_id:
                raise PlayitError("Saved tunnel is not visible yet. Refresh or remove the managed tunnel before creating another.")
            if item is None and create:
                response = self.api("/v1/tunnels/create",{
                    "ports":{"type":"tunnel-type","details":"minecraft-java"},
                    "origin":{"type":"agent","data":{"agent_id":data["agent_id"],"config":self._config(port)}},
                    "enabled":True,"alloc":None,"name":marker,"firewall_id":None
                },self._key())
                if not isinstance(response,dict) or not UUID.fullmatch(str(response.get("id",""))):
                    raise PlayitError("Tunnel request outcome uncertain; refresh in the dashboard before retrying.")
                return {"address":"","pending":True,"tunnel_id":response["id"],"disabled":False}
            if item is None:
                return {"address":"","pending":True,"disabled":False}
            if item.get("port_type") != "tcp" or item.get("port_count") != 1 or item.get("tunnel_type") != "minecraft-java":
                raise PlayitError("Matching tunnel is not a single Minecraft Java TCP tunnel.")
            if "agent_config" not in item:
                return {"address":"","pending":True,"tunnel_id":item["id"],"disabled":False}
            fields = {v["name"]:v["value"] for v in item["agent_config"].get("fields",[]) if isinstance(v,dict) and "name" in v and "value" in v}
            if fields.get("local_ip") != "127.0.0.1" or fields.get("local_port") != str(port) or fields.get("proxy_protocol"):
                if not create: return {"address":"","pending":True,"tunnel_id":item["id"],"disabled":True}
                self.api("/v1/tunnels/config",{"tunnel_id":item["id"],"new_agent_id":None,"new_config":self._config(port)},self._key())
                return {"address":"","pending":True,"tunnel_id":item["id"],"disabled":False}
            address = item.get("display_address","")
            return {"address":address if isinstance(address,str) else "", "pending":not bool(address),
                    "tunnel_id":item["id"],"disabled":bool(item.get("disabled_reason"))}

    def remove(self, marker):
        with self.lock:
            match = self._match(self._rundata(),marker)
            if match:
                self.api("/tunnels/delete",{"tunnel_id":match["id"]},self._key())
            return {"success":True}
