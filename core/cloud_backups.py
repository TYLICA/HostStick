"""One-way optional rclone uploads of completed HostStick ZIP backups."""
import json, os, re, shutil, subprocess, threading, time, zipfile
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
REMOTE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,62}\Z")
DEFAULT = {"enabled": False, "remote": "", "folder": "HostStick", "compression": "compact"}
ARCHIVE = re.compile(r"[A-Za-z0-9_.-]+\.zip\Z")

def _atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)

class CloudBackupManager:
    def __init__(self, root=ROOT, executable=None):
        self.root = Path(root)
        self.settings_path = self.root / "config" / "cloud_backups.json"
        self.state_path = self.root / "runtime" / "cloud_backups.json"
        self.executable = executable
        self.lock = threading.RLock()
        self.transfer_lock = threading.Lock()
        self.active = None

    def _executable(self):
        if self.executable: return str(self.executable)
        path=self.root/"bin"/("rclone.exe" if os.name=="nt" else "rclone")
        if path.is_file() and not path.is_symlink(): return str(path)
        return shutil.which("rclone")

    def _call(self, args, timeout):
        executable = self._executable()
        if not executable: raise RuntimeError("Install rclone or put the official rclone binary in HostStick/bin.")
        # No shell, no user-supplied flags, no credential output or provider
        # error text in the panel. Rclone exit codes are safe to report.
        try:
            result = subprocess.run([executable,*args],stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace", timeout=timeout)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("rclone did not finish in time.") from error
        except OSError as error:
            raise RuntimeError("Could not start rclone.") from error
        if result.returncode:
            raise RuntimeError(f"rclone failed (exit {result.returncode}); check account authentication, permissions, quota and connection.")
        return result.stdout

    def remotes(self):
        return sorted({line[:-1] for line in self._call(["listremotes"],20).splitlines()
                       if line.endswith(":") and REMOTE.fullmatch(line[:-1])})

    def settings(self):
        with self.lock:
            try: return self._clean(json.loads(self.settings_path.read_text(encoding="utf-8")))
            except (OSError,ValueError,TypeError): return dict(DEFAULT)

    @staticmethod
    def _clean(data):
        if not isinstance(data,dict): raise ValueError("Expected cloud settings object.")
        result={**DEFAULT,**{k:data[k] for k in DEFAULT if k in data}}
        if not isinstance(result["enabled"],bool): raise ValueError("Enabled must be true or false.")
        remote=result["remote"]
        if not isinstance(remote,str) or (remote and not REMOTE.fullmatch(remote)) or (result["enabled"] and not remote):
            raise ValueError("Choose a configured rclone remote name.")
        folder=result["folder"]
        if not isinstance(folder,str) or len(folder)>160 or not folder:
            raise ValueError("Enter a cloud folder name (up to 160 characters).")
        if any(part in {"",".",".."} or not re.fullmatch(r"[\w. -]+",part) or part!=part.strip() for part in folder.split("/")):
            raise ValueError("Use a relative folder, for example HostStick/Backups.")
        if result["compression"] not in ("compact","maximum"): raise ValueError("Select Compact ZIP or Maximum ZIP/LZMA.")
        return result

    def configure(self, changes):
        if not isinstance(changes,dict) or set(changes)-set(DEFAULT): raise ValueError("Unknown cloud backup setting.")
        with self.lock:
            result=self._clean({**self.settings(),**changes})
            if result["enabled"] and result["remote"] not in self.remotes():
                raise ValueError("That rclone remote is not configured on this computer.")
            _atomic(self.settings_path,result)
        return self.snapshot()

    def zip_options(self):
        if self.settings()["compression"]=="maximum":
            return {"compression":zipfile.ZIP_LZMA,"allowZip64":True}
        return {"compression":zipfile.ZIP_DEFLATED,"compresslevel":9,"allowZip64":True}

    def _history(self):
        try:
            value=json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(value,list): return value
        except (OSError,ValueError): pass
        return []

    def snapshot(self):
        error=""
        try: remotes=self.remotes()
        except RuntimeError as exc: remotes,error=[],str(exc)
        with self.lock:
            return {"settings":self.settings(),"installed":bool(self._executable()),"remotes":remotes,
                    "error":error,"active":self.active,"history":list(reversed(self._history()[-20:]))}

    def test_connection(self):
        cfg=self.settings()
        if cfg["remote"] not in self.remotes(): raise ValueError("Choose and save a configured remote first.")
        self._call(["lsd",cfg["remote"]+":","--max-depth","1","--contimeout","20s","--timeout","30s","--retries","1"],50)
        return {"success":True,"message":"Connected to remote. Upload permission is checked on the first backup."}

    def upload(self,kind,server,archive,manual=False):
        cfg=self.settings()
        if not cfg["enabled"] and not manual: return {"status":"disabled"}
        if not cfg["enabled"]: raise ValueError("Enable cloud backups before uploading a backup.")
        if kind not in {"servers","bedrock"} or not isinstance(server,str) or not server or server in (".",".."):
            raise ValueError("Invalid backup instance.")
        archive=Path(archive)
        if archive.is_symlink() or not archive.is_file() or not ARCHIVE.fullmatch(archive.name):
            raise ValueError("The completed ZIP archive could not be found.")
        archive=archive.resolve()
        dest=f'{cfg["remote"]}:{cfg["folder"]}/{kind}/{quote(server,safe="")}/{archive.name}'
        job={"kind":kind,"server":server,"file":archive.name,"size_bytes":archive.stat().st_size,"time":time.time()}
        with self.transfer_lock:
            with self.lock: self.active=dict(job)
            try:
                if cfg["remote"] not in self.remotes(): raise RuntimeError("Configured rclone remote unavailable on this computer.")
                # copyto is one-way, immutable refuses changing a different
                # existing object. Never use sync, move or delete.
                # Older rclone copyto implementations may not honour immutable
                # by themselves; ignore-existing refuses replacing any object.
                self._call(["copyto",str(archive),dest,"--ignore-existing","--immutable","--retries","3","--low-level-retries","10","--contimeout","30s","--timeout","5m"],24*3600)
                metadata=json.loads(self._call(["lsjson",dest,"--stat","--hash","--contimeout","30s","--timeout","1m"],120))
                if not isinstance(metadata,dict) or metadata.get("IsDir") or metadata.get("Size")!=job["size_bytes"]:
                    raise RuntimeError("Cloud archive size does not match local ZIP; existing remote file was not overwritten.")
                hashes=metadata.get("Hashes") or {}
                verified="size"
                for alg in ("sha256","md5","sha1","quickxor","dropbox"):
                    if hashes.get(alg):
                        text=self._call(["hashsum",alg,str(archive)],24*3600).strip()
                        if not text or text.split()[0].lower()!=hashes[alg].lower():
                            raise RuntimeError("Cloud archive checksum does not match local ZIP; existing remote file was not overwritten.")
                        verified=alg
                        break
                job.update(status="uploaded",verification=verified,message="Cloud upload complete.")
            except (RuntimeError,ValueError) as error:
                job.update(status="failed",message=str(error)+" The local backup was kept.")
            finally:
                with self.lock:
                    self.active=None; job["finished_at"]=time.time()
                    _atomic(self.state_path,(self._history()+[job])[-120:])
        return job

    def record_deferred(self, kind, server, archive):
        archive=Path(archive)
        job={"kind":kind,"server":server,"file":archive.name,"size_bytes":archive.stat().st_size,
             "time":time.time(),"finished_at":time.time(),"status":"deferred",
             "message":"Cloud skipped: server not confirmed stopped. Local backup kept; create a fresh backup while stopped."}
        with self.lock:
            _atomic(self.state_path,(self._history()+[job])[-120:])
        return job

    def last_result(self,kind,server,archive_name):
        with self.lock:
            for job in reversed(self._history()):
                if (job.get("kind"),job.get("server"),job.get("file"))==(kind,server,archive_name): return dict(job)
        return {"status":"not_uploaded"}
