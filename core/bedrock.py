"""Portable Minecraft Bedrock Dedicated Server manager. Runtime is supplied by operator."""
from pathlib import Path
import json
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
import time
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent.parent
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}\Z")
DEFAULT = {"server-name":"HostStick Bedrock", "level-name":"BedrockWorld", "level-seed":"",
           "gamemode":"survival", "difficulty":"normal", "max-players":10,
           "server-port":19132, "server-portv6":19133, "view-distance":12,
           "tick-distance":4, "allow-cheats":False, "online-mode":True,
           "allow-list":True, "enable-lan-visibility":False}
BOOLS = {k for k,v in DEFAULT.items() if isinstance(v,bool)}
RANGES = {"max-players":(1,100), "server-port":(1024,65535),
          "server-portv6":(1024,65535), "view-distance":(5,32), "tick-distance":(4,12)}

def identifier(name):
    if not isinstance(name,str) or not ID.fullmatch(name):
        raise ValueError("Invalid instance or world ID (letters, digits, hyphens, underscores only).")
    return name

def atomic(path,text):
    if path.is_symlink():raise ValueError("Refusing to edit a symbolic link")
    fd,filename=tempfile.mkstemp(prefix=".hoststick-",dir=path.parent)
    tmp=Path(filename)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as file:file.write(text)
        os.replace(tmp,path)
    finally:
        tmp.unlink(missing_ok=True)

def valid_config(config):
    if not isinstance(config,dict) or set(config)-set(DEFAULT):
        raise ValueError("Unknown Bedrock setting")
    c={**DEFAULT,**config}
    for k in BOOLS:
        if not isinstance(c[k],bool): raise ValueError(k+" must be true or false")
    if not c["online-mode"]: raise ValueError("Online authentication must remain enabled")
    for k,(lo,hi) in RANGES.items():
        if isinstance(c[k],bool) or not isinstance(c[k],int) or not lo<=c[k]<=hi:
            raise ValueError(f"{k} must be {lo}–{hi}")
    if c["server-port"]==c["server-portv6"]: raise ValueError("IPv4 and IPv6 ports must be different")
    if c["enable-lan-visibility"] and (c["server-port"]!=19132 or c["server-portv6"]!=19133):
        raise ValueError("LAN discovery can also bind default ports. Disable discovery when using custom ports.")
    for k in ("server-name","level-seed"):
        if not isinstance(c[k],str) or len(c[k])>100 or any(ord(x)<32 for x in c[k]):
            raise ValueError("Invalid "+k)
    identifier(c["level-name"])
    if c["gamemode"] not in ("survival","creative","adventure") or c["difficulty"] not in ("peaceful","easy","normal","hard"):
        raise ValueError("Invalid game mode or difficulty")
    return c

class BedrockManager:
    def __init__(self,root=ROOT,cloud=None):
        self.root=Path(root)
        self.cloud=cloud
        self.instances=self.root/"data"/"bedrock"/"instances"
        self.instances.mkdir(parents=True,exist_ok=True)
        self.system={"Linux":"linux","Windows":"windows"}.get(platform.system())
        self.supported=self.system is not None and platform.machine().lower() in ("amd64","x86_64")
        self.platform=self.system or "unsupported"
        self.exe="bedrock_server.exe" if self.system=="windows" else "bedrock_server"
        self.template=self.root/"runtime"/"bedrock"/self.platform
        self.jobs={}
        self.lock=threading.RLock()

    def directory(self,name):
        name=identifier(name)
        p=self.instances/name
        if p.is_symlink() or not p.is_dir() or not (p/"hoststick-bedrock.json").is_file():
            raise ValueError("Unknown Bedrock instance")
        return p

    def runtime_ready(self):
        return self.supported and not self.template.is_symlink() and (self.template/self.exe).is_file() and (self.template/"server.properties").is_file()
    def running(self,name):
        job=self.jobs.get(name)
        return bool(job and job["process"].poll() is None)

    def overview(self):
        with self.lock:
            return {"runtime_ready":self.runtime_ready(),"platform":self.platform,"supported":self.supported,
                    "template":"runtime/bedrock/"+self.platform,
                    "defaults":DEFAULT,
                    "servers":[self.get(p.name) for p in sorted(self.instances.iterdir())
                               if p.is_dir() and not p.is_symlink() and ID.fullmatch(p.name)
                               and (p/"hoststick-bedrock.json").is_file()]}

    def get(self,name):
        with self.lock:
            d=self.directory(name)
            c=json.loads((d/"hoststick-bedrock.json").read_text(encoding="utf-8"))
            j=self.jobs.get(name,{})
            p=j.get("process")
            return {"name":name,"config":c,"running":self.running(name),"ready":self.running(name) and j.get("ready",False),
                    "version":j.get("version",""),"exit_code":p.poll() if p else None,
                    "players":sorted(j.get("players",set())),
                    "installed":(d/self.exe).is_file(),
                    "backups":[x.name for x in sorted((d/"backups").glob("*.zip"),reverse=True)]}

    def _properties(self,d,c):
        prop=d/"server.properties"
        lines=prop.read_text(encoding="utf-8-sig",errors="replace").splitlines() if prop.exists() else []
        towrite=dict(c)
        output=[]
        for line in lines:
            k=line.partition("=")[0].strip()
            if k in c and "=" in line:
                if k not in towrite: continue
                v=towrite.pop(k); line=k+"="+(str(v).lower() if isinstance(v,bool) else str(v))
            output.append(line)
        for k,v in towrite.items(): output.append(k+"="+(str(v).lower() if isinstance(v,bool) else str(v)))
        atomic(prop,"\n".join(output)+"\n")

    def save(self,name,config,create=False):
        with self.lock:
            name=identifier(name)
            if create:
                d=self.instances/name
                if d.exists() or d.is_symlink(): raise ValueError("Instance exists")
                c=valid_config(config)
                d.mkdir()
            else:
                d=self.directory(name)
                if self.running(name): raise ValueError("Stop the server before editing settings")
                old=json.loads((d/"hoststick-bedrock.json").read_text(encoding="utf-8"))
                c=valid_config({**old,**config})
            for other in self.instances.iterdir():
                if other.name==name or other.is_symlink() or not (other/"hoststick-bedrock.json").is_file(): continue
                o=json.loads((other/"hoststick-bedrock.json").read_text(encoding="utf-8"))
                if {o["server-port"],o["server-portv6"]}&{c["server-port"],c["server-portv6"]}:
                    if create: d.rmdir()
                    raise ValueError("Port already configured for another Bedrock instance")
            atomic(d/"hoststick-bedrock.json",json.dumps(c,indent=2))
            if (d/"server.properties").exists(): self._properties(d,c)
            return self.get(name)

    def _install(self,d):
        if not self.runtime_ready(): raise ValueError("Copy the extracted official Bedrock Dedicated Server to "+str(self.template))
        # Never copy worlds, allowlists, permissions or server logs from a template.
        deny={"worlds","allowlist.json","whitelist.json","permissions.json","logs","backups","hoststick-bedrock.json"}
        for p in self.template.rglob("*"):
            if p.is_symlink(): raise ValueError("Symbolic links unsupported in runtime template")
        for p in self.template.iterdir():
            if p.name in deny: continue
            dst=d/p.name
            if p.is_dir(): shutil.copytree(p,dst,dirs_exist_ok=True)
            elif p.is_file(): shutil.copy2(p,dst)
        for f in ("allowlist.json","permissions.json"):
            if not (d/f).exists(): atomic(d/f,"[]\n")
        if self.platform=="linux": (d/self.exe).chmod((d/self.exe).stat().st_mode|0o100)

    def start(self,name):
        with self.lock:
            d=self.directory(name)
            if self.running(name): return self.get(name)
            if not self.supported: raise ValueError("Official BDS requires x64 Windows or Linux")
            c=valid_config(self.get(name)["config"])
            if not (d/self.exe).exists(): self._install(d)
            self._properties(d,c)
            # Modern NetherNet BDS needs TCP signaling and UDP gameplay.
            # Detect conflicts (including a colocated Geyser instance) on both.
            sockets=[]
            try:
                for family,addr in [(socket.AF_INET,("0.0.0.0",c["server-port"])),(socket.AF_INET6,("::",c["server-portv6"]))]:
                    for kind in (socket.SOCK_DGRAM,socket.SOCK_STREAM):
                        sock=socket.socket(family,kind); sockets.append(sock)
                        if family==socket.AF_INET6: sock.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,1)
                        if os.name=="nt": sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                        sock.bind(addr)
            except OSError as exc: raise ValueError("A Bedrock TCP/UDP port is unavailable: "+str(exc))
            finally:
                for sock in sockets: sock.close()
            env=os.environ.copy()
            if self.platform=="linux": env["LD_LIBRARY_PATH"]=str(d)+(":"+env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
            p=subprocess.Popen([str((d/self.exe).resolve())],cwd=d,env=env,stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding="utf-8",errors="replace",bufsize=1)
            job={"process":p,"ready":False,"players":set(),"version":""}
            self.jobs[name]=job
            threading.Thread(target=self._reader,args=(d,job),daemon=True).start()
            return self.get(name)

    def _reader(self,d,j):
        p=j["process"]
        with (d/"hoststick.log").open("a",encoding="utf-8") as log:
            log.write("\n--- BDS launch ---\n"); log.flush()
            try:
                for line in p.stdout:
                    log.write(line); log.flush()
                    with self.lock:
                        if "Server started." in line: j["ready"]=True
                        v=re.search(r"Version:\s*([0-9.]+)",line)
                        if v: j["version"]=v.group(1)
                        for key,add in (("Player connected: ",True),("Player disconnected: ",False)):
                            if key in line:
                                user=line.split(key,1)[1].split(", xuid",1)[0].strip()
                                if add: j["players"].add(user)
                                else: j["players"].discard(user)
            finally: p.stdout.close()

    def console(self,name,command):
        with self.lock:
            self.directory(name)
            if not self.running(name): raise ValueError("Server is stopped")
            if not isinstance(command,str) or not command.strip() or len(command)>512 or any(ord(x)<32 for x in command):
                raise ValueError("Enter one Bedrock console command")
            p=self.jobs[name]["process"]
            p.stdin.write(command.strip()+"\n");p.stdin.flush()
            return {"success":True}

    def stop(self,name):
        with self.lock:
            self.directory(name)
            if not self.running(name): return self.get(name)
            job=self.jobs[name]
            p=job["process"]
        # The native server may ignore stdin while it is still initializing.
        deadline=time.monotonic()+30
        while p.poll() is None and not job["ready"] and time.monotonic()<deadline:
            time.sleep(.2)
        with self.lock:
            if p.poll() is None:
                self.console(name,"stop")
        try: p.wait(timeout=30)
        except subprocess.TimeoutExpired:
            raise ValueError("Graceful stop did not finish. Do not unplug the stick; retry stop or use the process manager.")
        finally:
            if p.poll() is not None and p.stdin: p.stdin.close()
        return self.get(name)

    def shutdown(self,strict=False):
        errors=[]
        for name in list(self.jobs):
            try:self.stop(name)
            except (OSError,ValueError) as error:errors.append(f"{name}: {error}")
        if errors and strict:raise ValueError("Bedrock shutdown not confirmed; do not unplug. "+"; ".join(errors))
        return errors

    def log(self,name):
        p=self.directory(name)/"hoststick.log"
        if not p.exists(): return ""
        with p.open("rb") as f:
            f.seek(max(0,p.stat().st_size-65536)); return f.read().decode("utf-8",errors="replace")

    def backup(self,name):
        with self.lock:
            d=self.directory(name)
            if self.running(name): raise ValueError("Stop the server to make a consistent world backup")
            b=d/"backups";b.mkdir(exist_ok=True)
            target=b/(time.strftime("%Y%m%d-%H%M%S")+"-"+str(time.time_ns()%1000000)+".zip")
            files=[p for p in d.iterdir() if p.name in ("worlds","server.properties","hoststick-bedrock.json","allowlist.json","permissions.json","behavior_packs","resource_packs","world_templates")]
            for p in files:
                for q in ([p]+list(p.rglob("*")) if p.is_dir() else [p]):
                    if q.is_symlink(): raise ValueError("Cannot back up symbolic links")
            tmp=target.with_suffix(".tmp")
            try:
                with zipfile.ZipFile(tmp,"w",**(self.cloud.zip_options() if self.cloud else {"compression":zipfile.ZIP_DEFLATED,"compresslevel":9,"allowZip64":True})) as z:
                    for p in files:
                        for q in (p.rglob("*") if p.is_dir() else [p]):
                            if q.is_file(): z.write(q,q.relative_to(d))
                os.replace(tmp,target)
            finally:
                if tmp.exists(): tmp.unlink()
        result={"success":True,"backup":target.name}
        try:
            result["cloud"]=self.cloud.upload("bedrock",name,target) if self.cloud else {"status":"disabled"}
        except (RuntimeError,OSError,ValueError):
            result["cloud"]={"status":"failed","message":"Cloud upload was not confirmed. The local backup was kept."}
        return result

    def upload_backup(self,name,filename):
        if not self.cloud: raise ValueError("Cloud backups are unavailable")
        if not isinstance(filename,str) or not re.fullmatch(r"[A-Za-z0-9_.-]+\.zip",filename):
            raise ValueError("Invalid backup filename")
        directory=self.directory(name)/"backups"
        if directory.is_symlink(): raise ValueError("Invalid backup directory")
        return self.cloud.upload("bedrock",name,directory/filename,manual=True)
