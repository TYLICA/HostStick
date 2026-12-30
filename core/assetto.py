"""Assetto Corsa (2014) dedicated server adapter and UDP timing, no game files bundled."""
from __future__ import annotations
import configparser
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import secrets
import signal
import socket
import struct
import subprocess
import threading
import time
import uuid
from core.assetto_content import ContentShare, clean_links, host_name

ROOT = Path(__file__).resolve().parent.parent
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")

def token(value):
    s = str(value)
    if not TOKEN.fullmatch(s):
        raise ValueError("Use letters, numbers, underscores or hyphens.")
    return s

def integer(value, low, high):
    n = int(value)
    if not low <= n <= high:
        raise ValueError(f"Value must be between {low} and {high}.")
    return n

def config(path):
    p = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";", "#"))
    p.optionxform = str
    if path.is_file():
        p.read(path, encoding="utf-8-sig")
    return p

def atomic(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(value, encoding="utf-8")
    os.replace(tmp, path)

def save_ini(path, p):
    import io
    buf = io.StringIO()
    p.write(buf, space_around_delimiters=False)
    atomic(path, buf.getvalue())

class Reader:
    def __init__(self, data):
        self.data, self.i = data, 0
    def read(self, fmt):
        fmt = "<" + fmt
        n = struct.calcsize(fmt)
        if self.i + n > len(self.data):
            raise ValueError("Truncated packet")
        values = struct.unpack_from(fmt, self.data, self.i)
        self.i += n
        return values[0] if len(values) == 1 else values
    def string(self, wide=False):
        n = self.read("B") * (4 if wide else 1)
        if self.i + n > len(self.data):
            raise ValueError("Truncated string")
        value = self.data[self.i:self.i+n]
        self.i += n
        return value.decode("utf-32-le" if wide else "utf-8", errors="replace")

def decode(data):
    """Kunos UDP protocol v4. Reject malformed or non-finite messages."""
    r = Reader(data)
    kind = r.read("B")
    out = {"kind": kind}
    if kind in (50, 59):
        version, index, active, count = r.read("BBBB")
        out.update(version=version, index=index, active=active, count=count,
                   server=r.string(True), track=r.string(), layout=r.string(), name=r.string())
        typ, minutes, laps, wait, air, road = r.read("BHHHBB")
        out.update(type=typ, minutes=minutes, race_laps=laps, wait=wait, air=air, road=road,
                   weather=r.string(), elapsed_ms=r.read("i"))
        if version != 4:
            raise ValueError("Unsupported protocol")
    elif kind in (51, 52):
        name, guid, car = r.string(True), r.string(True), r.read("B")
        out.update(car=car, name=name, guid=guid, model=r.string(), skin=r.string())
    elif kind == 54:
        car, connected = r.read("BB")
        model, skin, name, team, _guid = (r.string(True) for _ in range(5))
        out.update(car=car, connected=bool(connected), model=model, skin=skin, name=name, team=team,guid=_guid)
    elif kind == 53:
        car = r.read("B")
        x,y,z,vx,vy,vz,gear,rpm,spline = r.read("ffffffBHf")
        if not all(math.isfinite(x) for x in (x,y,z,vx,vy,vz,spline)):
            raise ValueError("Non-finite telemetry")
        out.update(car=car, x=x, z=z, speed=3.6 * math.sqrt(vx*vx+vy*vy+vz*vz),
                   gear=gear,rpm=rpm,spline=spline % 1.0)
    elif kind == 73:
        car, milliseconds, cuts, count = r.read("BIBB")
        rows = [r.read("BIHB") for _ in range(count)]
        grip = r.read("f")
        if not math.isfinite(grip):
            raise ValueError("Non-finite grip")
        out.update(car=car, milliseconds=milliseconds, cuts=cuts, leaderboard=rows, grip=grip)
    elif kind == 56:
        out["version"] = r.read("B")
    elif kind == 55:
        out["result"] = r.string(True)
    else:
        return None
    if r.i != len(data):
        raise ValueError("Unexpected trailing bytes")
    return out

def new_pace():
    return {"count":0,"invalid":0,"mean":0.0,"m2":0.0,"best":None,"worst":None}

def add_pace(p, ms, cuts=0):
    if cuts or ms <= 0:
        p["invalid"] += 1
        return
    p["count"] += 1
    delta = ms-p["mean"]
    p["mean"] += delta/p["count"]
    p["m2"] += delta*(ms-p["mean"])
    p["best"] = min(p["best"] or ms,ms)
    p["worst"] = max(p["worst"] or ms,ms)

def public_pace(p):
    n=p["count"]
    return {"valid":n,"invalid":p["invalid"],"avg":round(p["mean"]) if n else None,
            "stddev":round(math.sqrt(max(0,p["m2"]/(n-1)))) if n>1 else None,
            "best":p["best"],"worst":p["worst"],
            "spread":p["worst"]-p["best"] if n>1 else None,
            "delta":round(p["mean"])-p["best"] if n else None}

class Timing:
    def __init__(self, directory, challenge=None):
        self.directory = Path(directory)
        self.challenge=challenge
        self.lock = threading.RLock()
        self.session = {}
        self.drivers = {}
        self.samples = {}
        self.paces = {}
        self.last_packet = 0
        self.session_id = uuid.uuid4().hex
        self.ended = False
        self.bad_packets = 0
        self.session_started = time.time()

    def driver(self, car):
        return self.drivers.setdefault(car, {"car":car,"name":f"Car {car}","model":"","connected":True,
                                           "laps":0,"last":None,"best":None,"rank":None})

    def key(self, d):
        identity=d.get("identity") or f"slot-{d['car']}-{d.get('connection_id',0)}"
        return hashlib.sha256((self.session_id+"|"+identity).encode()).hexdigest()[:20]

    def receive(self, data):
        try:
            event = decode(data)
        except (ValueError, struct.error, OverflowError):
            with self.lock:
                self.bad_packets += 1
            return None
        if not event:
            return None
        with self.lock:
            self.last_packet = time.time()
            k = event["kind"]
            if k in (50, 59):
                if event["index"] != event["active"]:
                    return event
                key = (event["track"],event["layout"])
                prev = (self.session.get("track"), self.session.get("layout"))
                if k == 50 or not self.session or self.session.get("index") != event["index"] or self.ended:
                    self.ended = False
                    self.session_id = uuid.uuid4().hex
                    self.session_started = time.time()
                    self.paces.clear()
                    for d in self.drivers.values():
                        d.update(laps=0,last=None,last_invalid=False,best=None,rank=None,finished=False)
                if key != prev:
                    self.samples.clear()
                    for d in self.drivers.values():
                        for a in ("x","z","spline","seen"):
                            d.pop(a,None)
                self.session = event.copy()
            elif k in (51, 54):
                car = event["car"]
                previous = self.drivers.get(car)
                if previous and (not previous["connected"] or (k == 51 and previous["name"] != event["name"])):
                    self.drivers.pop(car,None)
                d = self.driver(car)
                d.update(name=event["name"] or d["name"], model=event["model"],
                         connected=event.get("connected",True))
                if event.get("guid"):
                    d["identity"]=hashlib.sha256(event["guid"].encode()).hexdigest()
                else:d.setdefault("connection_id", uuid.uuid4().hex)
            elif k == 52:
                self.driver(event["car"])["connected"] = False
            elif k == 53:
                d = self.driver(event["car"])
                d.update(x=event["x"],z=event["z"],speed=event["speed"],spline=event["spline"],
                         gear=event["gear"],rpm=event["rpm"],seen=time.time(),connected=True)
                # Fallback trace: measured coordinates only, binned by track spline.
                bucket = min(719, int(event["spline"] * 720))
                if event["speed"] > 15 and not self.ended:
                    self.samples.setdefault(bucket,[event["x"],event["z"]])
            elif k == 73:
                d = self.driver(event["car"])
                old_laps=d["laps"]
                for rank,(car,standing_time,laps,finished) in enumerate(event["leaderboard"],1):
                    self.driver(car).update(rank=rank,laps=laps,finished=bool(finished),
                                            standing_time=standing_time)
                if not any(row[0]==event["car"] for row in event["leaderboard"]):
                    d["laps"] = old_laps + 1
                ms = event["milliseconds"]
                unique = (d["laps"],ms)
                if d.get("last_event") != (self.session_id,unique) and ms > 0:
                    d["last_event"] = (self.session_id,unique)
                    d["last"] = ms
                    d["last_invalid"] = bool(event["cuts"])
                    if event["cuts"] == 0:
                        d["best"] = min(d["best"] or ms,ms)
                    driver_key=self.key(d)
                    pace=self.paces.setdefault(driver_key,new_pace())
                    add_pace(pace,ms,event["cuts"])
                    d["best"]=pace["best"]
                    entry = dict(session=self.session_id,session_name=self.session.get("name",""),
                                 session_type=self.session.get("type"),session_started=self.session_started,
                                 driver_key=driver_key,track=self.session.get("track",""),
                                 layout=self.session.get("layout",""), name=d["name"],model=d["model"],
                                 lap=d["laps"], milliseconds=ms,cuts=event["cuts"],timestamp=time.time())
                    ch=self.challenge
                    if (ch and ch["start"] <= entry["timestamp"] < ch["end"] and not ch.get("closed")
                            and self.session.get("type")==1 and self.session.get("track")==ch["track"]
                            and self.session.get("layout","")==ch["layout"]
                            and d.get("identity") and d.get("model") in ch["cars"].split(";")):
                        entry["challenge"]=ch["id"]
                        entry["challenge_driver"]=hashlib.sha256(
                            (ch["id"]+"|"+d["identity"]+"|"+d["model"]).encode()).hexdigest()[:24]
                    self.directory.mkdir(parents=True,exist_ok=True)
                    with (self.directory/"laps.jsonl").open("a",encoding="utf-8") as f:
                        f.write(json.dumps(entry,ensure_ascii=False)+"\n")
            elif k == 55:
                self.ended=True
            return event

    def snapshot(self):
        with self.lock:
            now=time.time()
            rows=[]
            for d in self.drivers.values():
                if not d["connected"]:continue
                row={k:v for k,v in d.items() if k not in ("last_event","identity","connection_id","info_request")}
                row["pace"]=public_pace(self.paces.get(self.key(d),new_pace()))
                if row["pace"]["best"] is not None:row["best"]=row["pace"]["best"]
                rows.append(row)
            race = self.session.get("type") == 3
            if race:
                # Official classification on last completed lap, provisional live order by measured progress.
                rows.sort(key=lambda d: (-d["laps"]-(d.get("spline",0) if now-d.get("seen",0)<5 else 0),
                                         d.get("rank") or 999, d["car"]))
            else:
                rows.sort(key=lambda d:(d["best"] is None,d["best"] or 0,d["car"]))
            for i,d in enumerate(rows,1):
                d["position"]=i
                d["fresh"] = now-d.get("seen",0)<5
                d["gap"] = None if race or not rows[0]["best"] or not d["best"] else d["best"]-rows[0]["best"]
            return {"session":dict(self.session),"session_id":self.session_id,"drivers":rows,"session_ended":self.ended,
                    "live": now-self.last_packet<10,"last_packet":self.last_packet,
                    "bad_packets":self.bad_packets,"trace":[[i,*p] for i,p in sorted(self.samples.items())]}

class Listener:
    def __init__(self, timing, receive_port, server_port):
        self.timing=timing
        self.sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", receive_port))
        self.peer=("127.0.0.1",server_port)
        self.sock.settimeout(.5)
        self.closed=threading.Event()
        self.thread=threading.Thread(target=self.loop,daemon=True)
        self.thread.start()
    def send(self,data):
        if not self.closed.is_set():
            try:self.sock.sendto(data,self.peer)
            except OSError:pass
    def request(self):
        self.send(struct.pack("<BH",200,200))
        self.send(struct.pack("<Bh",204,-1))
    def loop(self):
        next_request=0
        while not self.closed.is_set():
            if time.monotonic()>=next_request:
                self.request()
                next_request=time.monotonic()+5
            try:data,peer=self.sock.recvfrom(65535)
            except socket.timeout:continue
            except OSError:break
            if peer != self.peer:continue
            try:
                event=self.timing.receive(data)
                if event and event["kind"] in (50,56):
                    self.request()
                if event and event["kind"] in (51,53):
                    with self.timing.lock:
                        d=self.timing.driver(event["car"])
                        need=not d.get("model")
                        previous = d.get("info_request",0)
                        if need and time.monotonic()-previous>=4:
                            d["info_request"]=time.monotonic()
                            self.send(bytes((201,event["car"])))
            except OSError:
                continue
    def close(self):
        self.closed.set()
        self.sock.close()
        self.thread.join(timeout=1)

DEFAULTS = {"title":"HostStick Racing","track":"monza","layout":"","cars":"ks_abarth500_assetto_corse",
            "slots":12,"game_port":9600,"http_port":8081,"plugin_port":11000,"timing_port":12000,
            "practice":20,"qualify":15,"race_laps":10,"password":"","admin_password":"",
            "mode":"hotlap","challenge_days":21,"hotlap_minutes":1440,"challenge_title":"3-week hotlap challenge",
            "content_enabled":False,"content_port":8050,"content_host":"","content_links":{}}

class AssettoManager:
    def __init__(self, root=ROOT):
        self.root=Path(root)
        self.base=self.root/"data"/"assetto"
        self.template=self.root/"runtime"/"assetto"
        self.instances=self.base/"instances"
        self.instances.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock()
        self.active={}
        self._board_cache={}
    def path(self,name):
        return self.instances/token(name)
    def names(self):
        return sorted(p.name for p in self.instances.iterdir() if p.is_dir() and (p/"hoststick.json").is_file())
    def load(self,name):
        p=self.path(name)/"hoststick.json"
        if not p.is_file():raise FileNotFoundError("Server does not exist")
        saved=json.loads(p.read_text(encoding="utf-8"))
        return {**DEFAULTS,"mode":"weekend",**saved}
    def runtime_ready(self):
        return (self.template/("acServer.exe" if os.name=="nt" else "acServer")).is_file()
    def available(self,name=None):
        roots=[self.template]+([self.path(name)/"server"] if name else [])
        cars={};tracks={}
        for root in roots:
            for kind,items in (("cars",cars),("tracks",tracks)):
                folder=root/"content"/kind
                if folder.is_dir():
                    for path in sorted(folder.iterdir()):
                        if path.is_dir() and not path.is_symlink() and TOKEN.fullmatch(path.name):items[path.name]=path
        def meta(path):
            try:
                if path.is_file() and not path.is_symlink() and path.stat().st_size<=262144:
                    obj=json.loads(path.read_text(encoding="utf-8-sig"))
                    if isinstance(obj,dict):return {k:str(obj[k])[:120] for k in ("name","version") if isinstance(obj.get(k),(str,int,float))}
            except (OSError,ValueError):pass
            return {}
        def entries(path):
            result={"name":path.name,"layouts":[""]+[x.name for x in sorted(path.iterdir()) if x.is_dir() and not x.is_symlink() and TOKEN.fullmatch(x.name) and ((x/"data").exists() or (x/"map.png").exists()) and x.name not in ("data","ui","ai")]}
            info=meta(path/"ui"/"ui_track.json")
            result.update(label=info.get("name",path.name),version=info.get("version",""))
            return result
        return {"cars":sorted(cars),"car_details":[{"id":n,"label":meta(cars[n]/"ui"/"ui_car.json").get("name",n),"version":meta(cars[n]/"ui"/"ui_car.json").get("version","")} for n in sorted(cars)],"tracks":[entries(tracks[n]) for n in sorted(tracks)]}
    @staticmethod
    def ports(d):
        return {d[k] for k in ("game_port","http_port","plugin_port","timing_port")} | ({d["content_port"]} if d["content_enabled"] else set())
    def validated(self, values, old=None):
        if not isinstance(values,dict):raise ValueError("Expected configuration")
        d={**DEFAULTS,**(old or {}),**{k:v for k,v in values.items() if k in DEFAULTS}}
        for k in ("title","password","admin_password"):
            d[k]=str(d[k]).strip()
            if len(d[k])>80 or any(ord(c)<32 for c in d[k]):raise ValueError("Invalid text")
        d["mode"]=str(d["mode"])
        if d["mode"] not in ("hotlap","weekend"):raise ValueError("Choose Hotlap or Race weekend")
        d["challenge_title"]=str(d["challenge_title"]).strip()
        if not d["challenge_title"] or len(d["challenge_title"])>100 or any(ord(c)<32 for c in d["challenge_title"]):
            raise ValueError("Enter a valid challenge title")
        d["challenge_days"]=integer(d["challenge_days"],1,90)
        d["hotlap_minutes"]=integer(d["hotlap_minutes"],1,30240)
        d["track"]=token(d["track"])
        d["layout"]=token(d["layout"]) if d["layout"] else ""
        d["cars"]=";".join(dict.fromkeys(token(c.strip()) for c in str(d["cars"]).split(";") if c.strip()))
        if not d["cars"]:raise ValueError("Choose at least one car")
        for k,lo,hi in (("slots",1,100),("practice",1,180),("qualify",1,180),("race_laps",1,200)):
            d[k]=integer(d[k],lo,hi)
        if len(d["cars"].split(";"))>d["slots"]:raise ValueError("Provide at least one grid slot for each selected car.")
        if not isinstance(d["content_enabled"],bool):raise ValueError("Invalid content sharing switch.")
        d["content_port"]=integer(d["content_port"],1024,65535)
        d["content_host"]=host_name(d["content_host"])
        d["content_links"]=clean_links(d["content_links"])
        ports=[]
        for k in ("game_port","http_port","plugin_port","timing_port"):
            d[k]=integer(d[k],1024,65535)
            ports.append(d[k])
        if d["content_enabled"]:ports.append(d["content_port"])
        if len(set(ports))<len(ports) or any(p in (64000,64001,64002,64003) for p in ports):raise ValueError("Use separate, non-panel ports for the game, telemetry and player downloads")
        return d
    def running(self,name):
        state=self.active.get(name)
        return bool(state and state["process"].poll() is None)
    def save(self,name,values,create=False):
        with self.lock:
            name=token(name)
            folder=self.path(name)
            if create and folder.exists():raise ValueError("Server already exists")
            if self.running(name):raise ValueError("Stop the server before editing.")
            d=self.validated(values,None if create else self.load(name))
            active = self.latest_challenge(name) if not create else None
            if active and self.challenge_state(active)=="open":
                locked=("mode","track","layout","cars","challenge_days","challenge_title","hotlap_minutes")
                old=self.load(name)
                if any(d[k]!=old[k] for k in locked):
                    raise ValueError("Close the current hotlap challenge before changing its rules.")
            if not d["admin_password"]:
                # An empty Kunos admin password can allow anyone to become admin.
                d["admin_password"]=secrets.token_urlsafe(20)

            for other in self.names():
                if other==name:continue
                q=self.load(other)
                if self.ports(d)&self.ports(q):raise ValueError("Port is assigned to another Assetto server.")
            folder.mkdir(parents=True,exist_ok=True)
            atomic(folder/"hoststick.json",json.dumps(d,indent=2))
            return self.get(name)
    @staticmethod
    def challenge_state(event, now=None):
        now=time.time() if now is None else now
        if event.get("closed") or now>=event["end"]:return "closed"
        if now<event["start"]:return "pending"
        return "open"
    def events(self,name):
        p=self.path(name)/"challenges.json"
        if not p.is_file():return []
        data=json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data,list):raise ValueError("Invalid challenge archive")
        return data
    def latest_challenge(self,name):
        events=self.events(name)
        return events[-1] if events else None
    def new_challenge(self,name,commit=True):
        with self.lock:
            if self.running(name):raise ValueError("Stop the server before starting another challenge.")
            cfg=self.load(name)
            if cfg["mode"]!="hotlap":raise ValueError("Choose Hotlap mode and save it first.")
            events=self.events(name)
            if events and self.challenge_state(events[-1])=="open":
                raise ValueError("Close the current challenge first. Its results will be archived.")
            now=time.time()
            event={"id":uuid.uuid4().hex,"title":cfg["challenge_title"],"start":now,
                   "end":now+cfg["challenge_days"]*86400,"duration_days":cfg["challenge_days"],
                   "track":cfg["track"],"layout":cfg["layout"],"cars":cfg["cars"],"closed":False,
                   "practice_minutes":cfg["hotlap_minutes"]}
            if commit:
                events.append(event)
                atomic(self.path(name)/"challenges.json",json.dumps(events,indent=2))
            return event
    def close_challenge(self,name):
        with self.lock:
            if self.running(name):raise ValueError("Stop the server to close the challenge.")
            events=self.events(name)
            if not events:raise ValueError("No current challenge")
            event=events[-1]
            if self.challenge_state(event)=="open":
                event["closed"]=True;event["closed_at"]=time.time()
                atomic(self.path(name)/"challenges.json",json.dumps(events,indent=2))
            return event
    def challenge_board(self,name,event_id="",car=""):
        self.load(name)
        events=self.events(name)
        if not events:return {"events":[],"event":None,"rows":[]}
        current=next((x for x in events if x["id"]==event_id),events[-1])
        path=self.path(name)/"laps.jsonl"
        stat=path.stat() if path.is_file() else None
        signature=(stat.st_size, stat.st_mtime_ns) if stat else (0,0)
        cache_key=(name,current["id"],car)
        cached=self._board_cache.get(cache_key)
        if cached and cached[0]==signature and cached[1]==current:
            data=cached[2]
            event={**current,"state":self.challenge_state(current),"remaining":max(0,int(current["end"]-time.time())) if self.challenge_state(current)=="open" else 0}
            return {"events":[{**x,"state":self.challenge_state(x)} for x in reversed(events)],"event":event,"rows":data,"car":car}
        rows={}
        if path.is_file():
            with path.open(encoding="utf-8") as f:
                for line in f:
                    try:d=json.loads(line)
                    except (ValueError,TypeError):continue
                    if d.get("challenge")!=current["id"] or not d.get("challenge_driver"):continue
                    if car and d.get("model") != car:continue
                    ts=d.get("timestamp",0)
                    if ts<current["start"] or ts>=min(current["end"],current.get("closed_at",current["end"])):continue
                    key=d["challenge_driver"]
                    r=rows.setdefault(key,{"name":d.get("name",""),"model":d.get("model",""),
                                           "pace":new_pace(),"top":[],"best_at":None,"last_at":None})
                    r["name"]=d.get("name",r["name"]);r["last_at"]=ts
                    ms=d.get("milliseconds",0); cuts=d.get("cuts",0)
                    previous_best=r["pace"]["best"]
                    add_pace(r["pace"],ms,cuts)
                    if not cuts and ms>0:
                        if previous_best is None or ms<previous_best:r["best_at"]=ts
                        r["top"]=sorted(r["top"]+[ms])[:3]
        data=[]
        for r in rows.values():
            top=r.pop("top")
            r["pace"]=public_pace(r["pace"])
            r["top3_average"]=round(sum(top)/3) if len(top)==3 else None
            data.append(r)
        data.sort(key=lambda r:(r["pace"]["best"] is None,r["pace"]["best"] or 0,r["best_at"] or float("inf"),r["name"]))
        last_time=None;last_rank=None
        for i,r in enumerate(data,1):
            best=r["pace"]["best"]
            r["rank"]=None if best is None else (last_rank if best==last_time else i)
            last_time,best_rank=best,r["rank"];last_rank=best_rank
        pace_order=sorted([r for r in data if r["pace"]["valid"]>=3],key=lambda r:(r["pace"]["avg"],r["pace"]["best"],r["name"]))
        for i,r in enumerate(pace_order,1):r["pace_rank"]=i
        if len(self._board_cache)>128:self._board_cache.clear()
        self._board_cache[cache_key]=(signature,dict(current),data)
        event={**current,"state":self.challenge_state(current),"remaining":max(0,int(current["end"]-time.time())) if self.challenge_state(current)=="open" else 0}
        public_events=[{**x,"state":self.challenge_state(x)} for x in reversed(events)]
        return {"events":public_events,"event":event,"rows":data,"car":car}
    def prepare(self,name,d):
        folder=self.path(name)
        dest=folder/"server"
        if not dest.exists():
            if not self.runtime_ready():raise FileNotFoundError("Copy the licensed AC dedicated server folder to runtime/assetto first.")
            stage=folder/"server-import"
            if stage.exists():shutil.rmtree(stage)
            if any(p.is_symlink() for p in self.template.rglob("*")):raise ValueError("Symlinks not supported in server template.")
            shutil.copytree(self.template,stage)
            os.replace(stage,dest)
        executable=dest/("acServer.exe" if os.name=="nt" else "acServer")
        if not executable.is_file():raise FileNotFoundError("Native acServer binary not found in this instance.")
        # Newly selected local template assets; never overwrite existing instance content.
        for kind,names in (("tracks",[d["track"]]),("cars",d["cars"].split(";"))):
            for item in names:
                target=dest/"content"/kind/item
                source=self.template/"content"/kind/item
                if not target.exists() and source.is_dir():
                    if source.is_symlink() or any(p.is_symlink() for p in source.rglob("*")):
                        raise ValueError("Symlinks not supported in copied server content.")
                    target.parent.mkdir(parents=True,exist_ok=True)
                    stage=target.with_name("hoststick-import-"+item)
                    if stage.exists():raise ValueError("A previous content import was interrupted; remove the temporary folder first.")
                    try:
                        shutil.copytree(source,stage)
                        os.replace(stage,target)
                    except Exception:
                        if stage.exists():shutil.rmtree(stage)
                        raise
        if not (dest/"content"/"tracks"/d["track"]).is_dir():raise ValueError("Track is not installed in the server content.")
        if d["layout"] and not (dest/"content"/"tracks"/d["track"]/d["layout"]).is_dir():raise ValueError("Track layout is not installed.")
        cars=d["cars"].split(";")
        if any(not (dest/"content"/"cars"/car).is_dir() for car in cars):raise ValueError("A selected car is not installed.")
        ini=dest/"cfg"/"server_cfg.ini"
        if not ini.is_file():raise FileNotFoundError("Copy the complete dedicated server package, including cfg/server_cfg.ini.")
        p=config(ini)
        for section in ("SERVER","PRACTICE","QUALIFY","RACE"):
            if not p.has_section(section):p.add_section(section)
        p["SERVER"].update(NAME=d["title"]+(" ℹ"+str(d["content_port"]) if d["content_enabled"] else ""),TRACK=d["track"],CONFIG_TRACK=d["layout"],CARS=d["cars"],
                           MAX_CLIENTS=str(d["slots"]),TCP_PORT=str(d["game_port"]),UDP_PORT=str(d["game_port"]),
                           HTTP_PORT=str(d["http_port"]),UDP_PLUGIN_LOCAL_PORT=str(d["plugin_port"]),
                           UDP_PLUGIN_ADDRESS=f'127.0.0.1:{d["timing_port"]}',PASSWORD=d["password"],
                           ADMIN_PASSWORD=d["admin_password"],REGISTER_TO_LOBBY="0",PICKUP_MODE_ENABLED="1")
        p["PRACTICE"].update(NAME="Practice",TIME=str(d["practice"]),IS_OPEN="1")
        p["QUALIFY"].update(NAME="Qualifying",TIME=str(d["qualify"]),IS_OPEN="1")
        p["RACE"].update(NAME="Race",LAPS=str(d["race_laps"]),TIME="0",WAIT_TIME="30",IS_OPEN="1")
        if d["mode"]=="hotlap":
            for section in ("BOOK","QUALIFY","RACE"):
                if p.has_section(section):p.remove_section(section)
            p["PRACTICE"].update(NAME="Hotlap Practice",TIME=str(d["hotlap_minutes"]),IS_OPEN="1")
            p["SERVER"]["LOOP_MODE"]="1"
        else:
            p["SERVER"]["LOOP_MODE"]="1"
            if p.has_section("BOOK"):p.remove_section("BOOK")
        save_ini(ini,p)
        entry=config(dest/"cfg"/"entry_list.ini")
        # Managed public slots; preserve valid skin where possible from copied content.
        known_skins={}
        for section in list(entry.sections()):
            if section.startswith("CAR_"):
                known_skins.setdefault(entry[section].get("MODEL",""),entry[section].get("SKIN",""))
                entry.remove_section(section)
        for i in range(d["slots"]):
            model=cars[i%len(cars)]
            skins=dest/"content"/"cars"/model/"skins"
            skin_dirs=sorted(p.name for p in skins.iterdir() if p.is_dir()) if skins.is_dir() else []
            skin=skin_dirs[i % len(skin_dirs)] if skin_dirs else known_skins.get(model,"")
            entry[f"CAR_{i}"]={"MODEL":model,"SKIN":skin,"DRIVERNAME":"","TEAM":"","GUID":"","SPECTATOR_MODE":"0","BALLAST":"0","RESTRICTOR":"0"}
        save_ini(dest/"cfg"/"entry_list.ini",entry)
        (dest/"results").mkdir(exist_ok=True)
        return dest,executable
    def start(self,name):
        with self.lock:
            if self.running(name):raise ValueError("Server is already running")
            old=self.active.pop(name,None)
            if old:
                old["listener"].close()
                if old.get("share"):old["share"].close()
            d=self.load(name)
            dest,exe=self.prepare(name,d)
            probes=[]
            try:
                for port,kind in ((d["game_port"],socket.SOCK_STREAM),(d["game_port"],socket.SOCK_DGRAM),(d["http_port"],socket.SOCK_STREAM),(d["plugin_port"],socket.SOCK_DGRAM)):
                    probe=socket.socket(socket.AF_INET,kind);probes.append(probe);probe.bind(("0.0.0.0",port))
            except OSError as e:
                raise ValueError(f"Assetto server port is not available: {port}") from e
            finally:
                for probe in probes:probe.close()
            challenge=None
            first_challenge=False
            if d["mode"]=="hotlap":
                challenge=self.latest_challenge(name)
                if challenge is None:
                    challenge=self.new_challenge(name,commit=False)
                    first_challenge=True
                if self.challenge_state(challenge)!="open":challenge=None
            timing=Timing(self.path(name),challenge=challenge)
            listener=Listener(timing,d["timing_port"],d["plugin_port"])
            process=None
            share=None
            try:
                if d["content_enabled"]:share=ContentShare(d)
                with (self.path(name)/"server.log").open("ab") as log:
                    kw={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
                    process=subprocess.Popen([str(exe.resolve())],cwd=dest,stdin=subprocess.DEVNULL,
                                             stdout=log,stderr=subprocess.STDOUT,**kw)
                if first_challenge:
                    atomic(self.path(name)/"challenges.json",json.dumps([challenge],indent=2))
            except Exception:
                listener.close()
                if share:share.close()
                if process is not None and process.poll() is None:
                    process.terminate();process.wait(timeout=5)
                raise
            self.active[name]={"process":process,"listener":listener,"timing":timing,"share":share}
            return self.get(name)
    def stop(self,name):
        with self.lock:
            state=self.active.pop(name,None)
            if state:
                p=state["process"]
                try:
                    if p.poll() is None:
                        p.send_signal(signal.CTRL_BREAK_EVENT if os.name=="nt" else signal.SIGINT)
                        try:p.wait(8)
                        except subprocess.TimeoutExpired:p.terminate();p.wait(5)
                except (OSError,subprocess.TimeoutExpired):
                    if p.poll() is None:p.kill();p.wait(5)
                finally:
                    state["listener"].close()
                    if state.get("share"):state["share"].close()
            return self.get(name)
    def shutdown(self):
        for name in list(self.active):
            try:self.stop(name)
            except Exception:pass
    def map_info(self,name,track,layout):
        try:
            track=token(track)
            base=self.path(name)/"server"/"content"/"tracks"/track
            if layout:base/=token(layout)
            path=base/"map.png"; ini=base/"data"/"map.ini"
            if not path.is_file() or not ini.is_file() or path.stat().st_size>8*1024*1024:return None
            with path.open("rb") as f:
                raw=f.read(24)
            if raw[:8]!=b"\x89PNG\r\n\x1a\n" or len(raw)<24:return None
            w,h=struct.unpack_from(">II",raw,16)
            p=config(ini)["PARAMETERS"]
            scale,x,z=map(float,(p.get("SCALE_FACTOR","1"),p["X_OFFSET"],p["Z_OFFSET"]))
            if not 0<w<=8192 or not 0<h<=8192 or not all(math.isfinite(v) for v in (scale,x,z)) or scale<=0:return None
            return dict(width=w,height=h,scale=scale,x=x,z=z,path=path)
        except (OSError,ValueError,KeyError,configparser.Error):return None
    def get(self,name,include_content=True):
        with self.lock:
            d=self.load(name)
            state=self.active.get(name)
            running=self.running(name)
            if state and not running:
                state["listener"].close()
                if state.get("share"):
                    state["share"].close()
                    state["share"]=None
            t=state["timing"].snapshot() if state else {"session":{},"drivers":[],"live":False,"trace":[]}
            if not running:t["live"]=False;t["drivers"]=[]
            track=t["session"].get("track") or d["track"];layout=t["session"].get("layout",d["layout"])
            m=self.map_info(name,track,layout)
            if m:m.pop("path")
            public={k:v for k,v in d.items() if k not in ("password","admin_password")}
            public["password_set"]=bool(d["password"]);public["admin_password_set"]=bool(d["admin_password"])
            result=dict(name=name,config=public,running=running,exit_code=state["process"].poll() if state else None,timing=t,map=m,track=track,layout=layout)
            challenge=self.latest_challenge(name)
            result["challenge"]=({**challenge,"state":self.challenge_state(challenge),
                                   "remaining":max(0,int(challenge["end"]-time.time())) if self.challenge_state(challenge)=="open" else 0}
                                  if challenge else None)
            if include_content:result["content"] = self.available(name)
            return result
    def overview(self):
        return {"servers":[self.get(n) for n in self.names()],"runtime_ready":self.runtime_ready(),
                "content":self.available(),"defaults":{k:v for k,v in DEFAULTS.items() if k not in ("password","admin_password")}}
    def map_bytes(self,name):
        s=self.get(name);m=self.map_info(name,s["track"],s["layout"])
        if not m:raise FileNotFoundError("Track map PNG and map.ini not available.")
        return m["path"].read_bytes()
    def history(self,name):
        self.load(name);path=self.path(name)/"laps.jsonl"
        if not path.is_file():return []
        from collections import deque
        with path.open(encoding="utf-8") as f:
            return [json.loads(l) for l in deque(f,maxlen=200) if l.strip()]
    def pace(self,name,session_id=""):
        """Historical per-session pace across the entire recorded session, not only last 200 laps."""
        self.load(name);path=self.path(name)/"laps.jsonl"
        if not path.is_file():return {"sessions":[],"rows":[],"selected":None}
        sessions={}
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:d=json.loads(line)
                except (ValueError,TypeError):continue
                sid=d.get("session")
                if not sid:continue
                sessions[sid]={"id":sid,"track":d.get("track",""),"layout":d.get("layout",""),
                               "name":d.get("session_name",""),"type":d.get("session_type"),
                               "started":d.get("session_started",d.get("timestamp",0))}
        ordered=sorted(sessions.values(),key=lambda d:d["started"],reverse=True)
        selected=session_id if session_id in sessions else ordered[0]["id"]
        drivers={}
        with path.open(encoding="utf-8") as f:
            for line in f:
                try:d=json.loads(line)
                except (ValueError,TypeError):continue
                if d.get("session") != selected:continue
                key=d.get("driver_key") or d.get("name","")
                row=drivers.setdefault(key,{"name":d.get("name",""),"model":d.get("model",""),"pace":new_pace()})
                add_pace(row["pace"],d.get("milliseconds",0),d.get("cuts",0))
        rows=[{**d,"pace":public_pace(d["pace"])} for d in drivers.values()]
        rows.sort(key=lambda d:(d["pace"]["avg"] is None,d["pace"]["avg"] or 0,d["name"]))
        return {"sessions":ordered[:100],"rows":rows,"selected":selected}

    def log(self,name):
        self.load(name);p=self.path(name)/"server.log"
        if not p.is_file():return ""
        with p.open("rb") as f:
            f.seek(max(0,p.stat().st_size-64000))
            return f.read().decode("utf-8",errors="replace")
