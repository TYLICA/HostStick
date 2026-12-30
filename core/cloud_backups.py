"""One-way, optional independent ZIP and encrypted restic destinations.

Cloud jobs read the completed *offline* local ZIP only. Restic reads its
uncompressed files from isolated staging (not the ZIP bytes). There is no
forget, prune, sync, move or backup deletion operation.
"""
import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
REMOTE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,62}\Z")
TARGET_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,47}\Z")
SERVER = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")
ARCHIVE = re.compile(r"[A-Za-z0-9_.-]+\.zip\Z")
SNAPSHOT = re.compile(r"[0-9a-f]{64}\Z")
DEFAULT = {"enabled": False, "remote": "", "folder": "HostStick",
           "compression": "compact", "targets": []}
MAX_TARGETS = 8

def _atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)

def default_password_root():
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()/"AppData"/"Local")/"HostStick"/"restic"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home()/".config")/"HostStick"/"restic"

def password_path(target_id, root=ROOT, password_root=None):
    if not isinstance(target_id,str) or not TARGET_ID.fullmatch(target_id):
        raise ValueError("Invalid destination ID.")
    directory=Path(password_root or default_password_root())
    path=directory/(target_id+".password")
    if directory.is_symlink() or path.is_symlink():
        raise ValueError("Refusing symbolic links for the repository password file.")
    directory=directory.resolve()
    # Do not place an encryption key in the portable distribution or backup tree.
    if directory.is_relative_to(Path(root).resolve()):
        raise ValueError("Repository password storage must be outside HostStick.")
    return directory/path.name

def _valid_folder(folder):
    if not isinstance(folder,str) or len(folder)>160 or not folder:
        raise ValueError("Enter a cloud folder name (up to 160 characters).")
    if any(part in {"",".",".."} or not re.fullmatch(r"[\w. -]+",part) or part!=part.strip()
           for part in folder.split("/")):
        raise ValueError("Use a relative folder, for example HostStick/Backups.")
    return folder

def _valid_remote(remote, allow_empty=False):
    if not isinstance(remote,str) or (not remote and not allow_empty) or (remote and not REMOTE.fullmatch(remote)):
        raise ValueError("Choose a configured rclone remote name.")
    return remote

def _sha256(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda:stream.read(8*1024*1024),b""): digest.update(chunk)
    return digest.hexdigest()

def _extract_zip(archive, directory):
    """Extract only regular relative paths; fail instead of following links."""
    directory=Path(directory).resolve()
    seen=set()
    with zipfile.ZipFile(archive) as source:
        entries=source.infolist()
        if sum(m.file_size for m in entries)>shutil.disk_usage(directory).free:
            raise RuntimeError("Not enough temporary disk space to stage the uncompressed ZIP for deduplication.")
        for member in entries:
            raw=member.filename
            p=PurePosixPath(raw)
            if (not raw or raw.startswith("/") or "\\" in raw or ":" in raw or
                any(x in (".","..") for x in raw.rstrip("/").split("/")) or
                any(ord(x)<32 for x in raw) or p.is_absolute() or not p.parts):
                raise ValueError("Unsafe path in local ZIP.")
            mode=(member.external_attr>>16)&0xFFFF
            if stat.S_IFMT(mode) not in (0,stat.S_IFREG,stat.S_IFDIR):
                raise ValueError("Special files or symlinks are not supported in staged backups.")
            if os.name=="nt" and any(
                part.endswith((" ", ".")) or re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?",part)
                for part in p.parts):
                raise ValueError("Unsafe Windows filename in local ZIP.")
            name=p.as_posix().casefold() if os.name=="nt" else p.as_posix()
            if name in seen: raise ValueError("Duplicate path in local ZIP.")
            seen.add(name)
            destination=directory.joinpath(*p.parts)
            if member.is_dir(): destination.mkdir(parents=True,exist_ok=True)
            else:
                destination.parent.mkdir(parents=True,exist_ok=True)
                with source.open(member) as src, destination.open("xb") as dst:
                    shutil.copyfileobj(src,dst,1024*1024)
    return directory

class CloudBackupManager:
    def __init__(self, root=ROOT, executable=None, restic_executable=None, password_root=None):
        self.root=Path(root)
        self.settings_path=self.root/"config"/"cloud_backups.json"
        self.state_path=self.root/"runtime"/"cloud_backups.json"
        self.executable=executable
        self.restic_executable=restic_executable
        self.password_root=password_root
        self.lock=threading.RLock()
        self.transfer_lock=threading.Lock()
        self.active=None

    def _binary(self,name,override=None):
        if override: return str(override)
        path=self.root/"bin"/(name+".exe" if os.name=="nt" else name)
        if path.is_file() and not path.is_symlink(): return str(path.resolve())
        return shutil.which(name)

    def _executable(self): return self._binary("rclone",self.executable)
    def _restic_executable(self): return self._binary("restic",self.restic_executable)

    def _call(self,args,timeout):
        executable=self._executable()
        if not executable: raise RuntimeError("Install rclone or put the official rclone binary in HostStick/bin.")
        try:
            result=subprocess.run([executable,*args],stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf-8",errors="replace",timeout=timeout)
        except subprocess.TimeoutExpired as e: raise RuntimeError("rclone did not finish in time.") from e
        except OSError as e: raise RuntimeError("Could not start rclone.") from e
        if result.returncode:
            raise RuntimeError(f"rclone failed (exit {result.returncode}); check account authentication, permissions, quota and connection.")
        return result.stdout

    def _password(self,target_id):
        path=password_path(target_id,self.root,self.password_root)
        if not path.is_file() or path.stat().st_size==0:
            raise RuntimeError("Set the repository password locally using restic-password.py "+target_id+".")
        if os.name!="nt" and path.stat().st_mode & 0o077:
            raise RuntimeError("Restrict the repository password file permissions to owner-only (chmod 600).")
        return path

    def _password_ready(self,target_id):
        try: self._password(target_id); return True
        except (RuntimeError,ValueError,OSError): return False

    def _restic_call(self,target,args,timeout=24*3600,cwd=None):
        restic=self._restic_executable()
        rclone=self._executable()
        if not restic: raise RuntimeError("Install restic 0.20 or newer or put its official binary in HostStick/bin.")
        if not rclone: raise RuntimeError("Install rclone to access the configured remote.")
        secret=self._password(target["id"])
        # Explicit trusted local password-file; never pass or log the password itself.
        # Ignore inherited RESTIC_* flags/commands. Rclone uses the OS user configuration.
        env={k:v for k,v in os.environ.items() if not k.startswith("RESTIC_")}
        repo=f'rclone:{target["remote"]}:{target["folder"]}/restic-v2'
        cmd=[restic,"--repo",repo,"--password-file",str(secret),"--option","rclone.program="+rclone,*args]
        try:
            result=subprocess.run(cmd,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                                  encoding="utf-8",errors="replace",timeout=timeout)
        except subprocess.TimeoutExpired as e: raise RuntimeError("restic did not finish in time.") from e
        except OSError as e: raise RuntimeError("Could not start restic.") from e
        if result.returncode:
            raise RuntimeError(f"restic failed (exit {result.returncode}); check initialized repository, local password, account, quota and connection.")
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
        if result["compression"] not in ("compact","maximum"): raise ValueError("Select Compact ZIP or Maximum ZIP/LZMA.")
        _valid_remote(result["remote"],True);_valid_folder(result["folder"])
        raw=result["targets"]
        if not isinstance(raw,list) or len(raw)>MAX_TARGETS: raise ValueError("Choose up to eight independent destinations.")
        # Alpha 3 settings migrate to a ZIP destination, unchanged remote path.
        if not raw and result["remote"] and "targets" not in data:
            raw=[{"id":"legacy","label":"Original cloud backup","remote":result["remote"],"folder":result["folder"],"mode":"zip","enabled":True}]
        targets=[];ids=set();locations=set()
        for item in raw:
            if not isinstance(item,dict) or set(item)-{"id","label","remote","folder","mode","enabled"}:
                raise ValueError("Unknown destination setting.")
            target={"id":item.get("id"),"label":item.get("label",""),"remote":item.get("remote",""),
                    "folder":item.get("folder","HostStick"),"mode":item.get("mode","zip"),"enabled":item.get("enabled",True)}
            tid=target["id"]
            if not isinstance(tid,str) or not TARGET_ID.fullmatch(tid) or tid in ids:
                raise ValueError("Each backup destination needs a unique valid ID.")
            if not isinstance(target["label"],str) or len(target["label"])>60 or any(ord(x)<32 for x in target["label"]):
                raise ValueError("Destination label must be up to 60 characters.")
            if not isinstance(target["enabled"],bool): raise ValueError("Destination enabled must be true or false.")
            if target["mode"] not in ("zip","restic"): raise ValueError("Choose ZIP or Deduplicated repository.")
            _valid_remote(target["remote"],not target["enabled"]);_valid_folder(target["folder"])
            key=(target["remote"].casefold(),target["folder"].casefold(),target["mode"])
            if target["remote"] and key in locations: raise ValueError("Duplicate destination location and mode.")
            ids.add(tid);locations.add(key);targets.append(target)
        if result["enabled"] and not any(t["enabled"] for t in targets):
            raise ValueError("Enable at least one configured backup destination.")
        result["targets"]=targets
        # Keep legacy fields as read-only-compatible aliases for the old API.
        if targets:
            result["remote"]=targets[0]["remote"];result["folder"]=targets[0]["folder"]
        else: result["remote"]=""
        return result

    def configure(self,changes):
        if not isinstance(changes,dict) or set(changes)-set(DEFAULT): raise ValueError("Unknown cloud backup setting.")
        with self.lock:
            old=self.settings()
            merged={**old,**changes}
            # Backward-compatible legacy API writes; don't destroy modern targets.
            if "targets" not in changes and any(k in changes for k in ("remote","folder")):
                targets=list(old["targets"])
                if targets:
                    targets[0]={**targets[0],**{k:changes[k] for k in ("remote","folder") if k in changes}}
                elif merged.get("remote"):
                    targets=[{"id":"legacy","label":"Original cloud backup","remote":merged["remote"],"folder":merged["folder"],"mode":"zip","enabled":True}]
                merged["targets"]=targets
            result=self._clean(merged)
            # Validate on enabling a changed target; permit saving established
            # settings even if another provider temporarily disappears.
            old_targets={x["id"]:x for x in old["targets"]}
            new_rems=[t for t in result["targets"] if t["enabled"] and (
                result["enabled"] and not old["enabled"] or old_targets.get(t["id"],{}).get("remote")!=t["remote"])]
            if new_rems:
                remotes=self.remotes()
                if any(t["remote"] not in remotes for t in new_rems):
                    raise ValueError("A selected rclone remote is not configured on this computer.")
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
            cfg=self.settings()
            return {"settings":cfg,"installed":bool(self._executable()),"restic_installed":bool(self._restic_executable()),
                    "password_ready":{t["id"]:self._password_ready(t["id"]) for t in cfg["targets"] if t["mode"]=="restic"},
                    "remotes":remotes,"error":error,"active":self.active,
                    "history":list(reversed(self._history()[-20:]))}

    def _target(self,target_id,mode=None):
        targets=self.settings()["targets"]
        for target in targets:
            if target["id"]==target_id and (mode is None or target["mode"]==mode):
                return target
        raise ValueError("Destination not found; save its settings first.")

    def _check_remote(self,target):
        if target["remote"] not in self.remotes(): raise RuntimeError("Configured rclone remote unavailable on this computer.")

    def test_connection(self,target_id=None):
        if target_id is None:
            targets=self.settings()["targets"]
            if not targets: raise ValueError("Choose and save a configured remote first.")
            target=targets[0]
        else: target=self._target(target_id)
        self._check_remote(target)
        if target["mode"]=="restic":
            self._restic_call(target,["snapshots","--json"],120)
            return {"success":True,"message":"Encrypted restic repository can be opened."}
        self._call(["lsd",target["remote"]+":","--max-depth","1","--contimeout","20s","--timeout","30s","--retries","1"],50)
        return {"success":True,"message":"Connected to remote. Upload permission is checked on the first backup."}

    def initialize(self,target_id):
        target=self._target(target_id,"restic")
        self._check_remote(target)
        # Explicit operator action only; restic refuses creating over an
        # existing repository. Never attempt init automatically after errors.
        with self.transfer_lock:
            self._restic_call(target,["init","--repository-version","2"],300)
        return {"success":True,"message":"Encrypted repository initialized. Keep its local password safe separately."}

    def _zip_upload(self,target,kind,server,archive,size):
        dest=f'{target["remote"]}:{target["folder"]}/{kind}/{quote(server,safe="")}/{archive.name}'
        self._call(["copyto",str(archive),dest,"--ignore-existing","--immutable","--retries","3","--low-level-retries","10","--contimeout","30s","--timeout","5m"],24*3600)
        metadata=json.loads(self._call(["lsjson",dest,"--stat","--hash","--contimeout","30s","--timeout","1m"],120))
        if not isinstance(metadata,dict) or metadata.get("IsDir") or metadata.get("Size")!=size:
            raise RuntimeError("Cloud archive size does not match local ZIP; existing remote file was not overwritten.")
        hashes=metadata.get("Hashes") or {}; verified="size"
        for alg in ("sha256","md5","sha1","quickxor","dropbox"):
            if hashes.get(alg):
                text=self._call(["hashsum",alg,str(archive)],24*3600).strip()
                if not text or text.split()[0].lower()!=hashes[alg].lower():
                    raise RuntimeError("Cloud archive checksum does not match local ZIP; existing remote file was not overwritten.")
                verified=alg;break
        return {"status":"uploaded","verification":verified,"message":"ZIP upload complete."}

    @staticmethod
    def _snapshot_info(item):
        if not isinstance(item,dict) or not SNAPSHOT.fullmatch(str(item.get("id",""))): return None
        tags=item.get("tags",[])
        if not isinstance(tags,list) or "hoststick-offline-v1" not in tags: return None
        values={}
        for tag in tags:
            if isinstance(tag,str) and tag.startswith("hs-") and ":" in tag:
                key,value=tag[3:].split(":",1);values[key]=value
        if (values.get("kind") not in {"servers","bedrock"} or
            not SERVER.fullmatch(values.get("server","")) or
            not ARCHIVE.fullmatch(values.get("archive","")) or
            not SNAPSHOT.fullmatch(values.get("sha",""))): return None
        data={"id":item["id"],"time":item.get("time",""),"kind":values["kind"],
              "server":values["server"],"archive":values["archive"],"sha":values["sha"]}
        summary=item.get("summary") or {}
        for key in ("data_added_packed","total_bytes_processed"):
            v=summary.get(key)
            if isinstance(v,int) and v>=0:data[key]=v
        return data

    def _snapshots(self,target):
        result=json.loads(self._restic_call(target,["snapshots","--json","--tag","hoststick-offline-v1"],300))
        if not isinstance(result,list): raise RuntimeError("Invalid repository snapshot response.")
        return [info for item in result if (info:=self._snapshot_info(item)) is not None]

    def list_snapshots(self,target_id):
        target=self._target(target_id,"restic")
        self._check_remote(target)
        with self.transfer_lock:
            items=self._snapshots(target)
        return {"snapshots":list(reversed(sorted(items,key=lambda x:x["time"])))[:200]}

    def _restic_upload(self,target,kind,server,archive,stage,digest):
        for item in self._snapshots(target):
            if (item["kind"],item["server"],item["archive"],item["sha"])==(kind,server,archive.name,digest):
                return {"status":"uploaded","snapshot_id":item["id"],"verification":"restic","data_added_packed":0,
                        "total_bytes_processed":item.get("total_bytes_processed",0),"message":"Snapshot already exists; no duplicate data uploaded."}
        # Force scanning file contents each time. ZIP mtime granularity and a
        # new staging folder must not hide a changed file of the same size.
        args=["backup",".","--json","--compression","max","--force","--host","HostStick",
              "--tag","hoststick-offline-v1","--tag","hs-kind:"+kind,"--tag","hs-server:"+server,
              "--tag","hs-archive:"+archive.name,"--tag","hs-sha:"+digest]
        output=self._restic_call(target,args,cwd=stage)
        summary=None
        for line in output.splitlines():
            try: row=json.loads(line)
            except ValueError: continue
            if isinstance(row,dict) and row.get("message_type")=="summary": summary=row
        if not summary or not SNAPSHOT.fullmatch(str(summary.get("snapshot_id",""))):
            raise RuntimeError("restic did not confirm a complete snapshot.")
        # Query the repository after completion; never count a partial backup as success.
        sid=summary["snapshot_id"]
        matched=next((x for x in self._snapshots(target) if x["id"]==sid and x["sha"]==digest),None)
        if matched is None: raise RuntimeError("Saved snapshot could not be verified in the encrypted repository.")
        return {"status":"uploaded","snapshot_id":sid,"verification":"restic","data_added_packed":summary.get("data_added_packed"),
                "total_bytes_processed":summary.get("total_bytes_processed"),"message":"Deduplicated encrypted snapshot saved."}

    def upload(self,kind,server,archive,manual=False):
        cfg=self.settings()
        if not cfg["enabled"] and not manual:return {"status":"disabled"}
        if not cfg["enabled"]:raise ValueError("Enable cloud backups before uploading a backup.")
        if kind not in {"servers","bedrock"} or not isinstance(server,str) or not SERVER.fullmatch(server):
            raise ValueError("Invalid backup instance.")
        archive=Path(archive)
        if archive.is_symlink() or not archive.is_file() or not ARCHIVE.fullmatch(archive.name):
            raise ValueError("The completed ZIP archive could not be found.")
        archive=archive.resolve()
        targets=[t for t in cfg["targets"] if t["enabled"]]
        job={"kind":kind,"server":server,"file":archive.name,"size_bytes":archive.stat().st_size,"time":time.time(),"targets":[]}
        with self.transfer_lock, contextlib.ExitStack() as stack:
            stage=None;digest=None;stage_failure=None
            try:
                for target in targets:
                    entry={"id":target["id"],"label":target["label"] or target["remote"],"mode":target["mode"],"remote":target["remote"]}
                    with self.lock:self.active={**job,"target":dict(entry),"targets":list(job["targets"])}
                    try:
                        self._check_remote(target)
                        if target["mode"]=="zip":entry.update(self._zip_upload(target,kind,server,archive,job["size_bytes"]))
                        else:
                            # Shared staging is retained until all targets complete.
                            if stage is None and stage_failure is None:
                                try:
                                    tmp=stack.enter_context(tempfile.TemporaryDirectory(prefix=".hoststick-restic-stage-",dir=archive.parent))
                                    digest=_sha256(archive);stage=_extract_zip(archive,tmp)
                                except (RuntimeError,ValueError,OSError,zipfile.BadZipFile):
                                    stage_failure="Could not stage local ZIP for deduplication (check free disk space or archive integrity)."
                            if stage_failure:raise RuntimeError(stage_failure)
                            entry.update(self._restic_upload(target,kind,server,archive,stage,digest))
                    except (RuntimeError,ValueError,OSError) as exc:
                        # Preserve the local ZIP; one target failure never suppresses the rest.
                        entry.update(status="failed",message=(str(exc) if isinstance(exc,(RuntimeError,ValueError)) else "Local or provider I/O error."))
                    job["targets"].append(entry)
                ok=sum(t["status"]=="uploaded" for t in job["targets"])
                if ok==len(targets) and ok:job.update(status="uploaded",message=f"{ok}/{len(targets)} destinations uploaded successfully.")
                elif ok:job.update(status="partial",message=f"{ok}/{len(targets)} destinations uploaded; another failed. The local backup was kept.")
                else:job.update(status="failed",message="Cloud destinations failed. The local backup was kept.")
                if len(job["targets"])==1:
                    # Compatibility for Alpha3 callers and tests.
                    single=job["targets"][0]
                    if single.get("verification"):job["verification"]=single["verification"]
                    if single["status"]=="uploaded":job["message"]="Cloud upload complete. "+single["message"]
            finally:
                with self.lock:
                    self.active=None;job["finished_at"]=time.time()
                    _atomic(self.state_path,(self._history()+[job])[-120:])
        return job

    def recover(self,target_id,snapshot_id,destination_resolver):
        """Recover a fresh local ZIP, with no modification of a live instance."""
        if not isinstance(snapshot_id,str) or not SNAPSHOT.fullmatch(snapshot_id):
            raise ValueError("Invalid full restic snapshot ID.")
        target=self._target(target_id,"restic")
        self._check_remote(target)
        with self.transfer_lock:
            info=next((x for x in self._snapshots(target) if x["id"]==snapshot_id),None)
            if info is None:raise ValueError("HostStick snapshot not found in this repository.")
            folder=Path(destination_resolver(info["kind"],info["server"])).resolve()
            folder.mkdir(parents=True,exist_ok=True)
            final=folder/f"recovered-{snapshot_id[:12]}-{uuid.uuid4().hex[:8]}.zip"
            temp_zip=final.with_suffix(".tmp")
            try:
                with tempfile.TemporaryDirectory(prefix=".hoststick-restic-restore-",dir=folder) as temp:
                    stage=Path(temp)
                    # Source was backed up using relative "."; snapshot tree
                    # starts at its files, not at the absolute staging path.
                    self._restic_call(target,["restore",snapshot_id,"--target",str(stage),"--verify"],24*3600)
                    members=[]
                    for path in stage.rglob("*"):
                        if path.is_symlink() or (not path.is_file() and not path.is_dir()):
                            raise ValueError("Unexpected symbolic link or special file in recovered snapshot.")
                        if path.is_file():members.append(path)
                    # Only publish the ZIP once verified restore and complete archive succeed.
                    manifest=None
                    if info["kind"]=="servers":
                        try:manifest=json.loads((stage/"hoststick-backup.json").read_text(encoding="utf-8"))
                        except (OSError,ValueError):raise ValueError("Recovered Java snapshot is missing its HostStick manifest.")
                        if not isinstance(manifest,dict) or manifest.get("server")!=info["server"]:
                            raise ValueError("Recovered Java snapshot manifest does not match the selected server.")
                    with zipfile.ZipFile(temp_zip,"w",**self.zip_options()) as z:
                        for path in members:z.write(path,path.relative_to(stage).as_posix())
                    with zipfile.ZipFile(temp_zip) as z:
                        if z.testzip() is not None:raise RuntimeError("Recovered ZIP failed validation.")
                    temp_zip.replace(final)
                    if manifest:
                        _atomic(final.with_suffix(".json"),{**manifest,"id":final.stem,"name":final.stem,
                            "archive":final.name,"confirmed_stopped":True,"description":"Recovered from restic "+snapshot_id[:12]})
            finally:temp_zip.unlink(missing_ok=True)
        return {"success":True,"kind":info["kind"],"server":info["server"],"file":final.name,
                "size_bytes":final.stat().st_size,"snapshot_id":snapshot_id,"message":"Recovered ZIP saved locally. No live server was modified."}

    def record_deferred(self,kind,server,archive):
        archive=Path(archive)
        job={"kind":kind,"server":server,"file":archive.name,"size_bytes":archive.stat().st_size,
             "time":time.time(),"finished_at":time.time(),"status":"deferred","targets":[],
             "message":"Cloud skipped: server not confirmed stopped. Local backup kept; create a fresh backup while stopped."}
        with self.lock:_atomic(self.state_path,(self._history()+[job])[-120:])
        return job

    def last_result(self,kind,server,archive_name):
        with self.lock:
            for job in reversed(self._history()):
                if (job.get("kind"),job.get("server"),job.get("file"))==(kind,server,archive_name):return dict(job)
        return {"status":"not_uploaded"}
