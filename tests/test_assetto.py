"""Integration test through actual HostStick HTTP server; fake AC UDP process only."""
import os, sys, json, shutil, tempfile, subprocess, time, urllib.request, urllib.error, socket, pathlib, signal
from PIL import Image, ImageDraw
ROOT=pathlib.Path(__file__).resolve().parents[1]
def free():
    with socket.socket() as s:s.bind(("127.0.0.1",0));return s.getsockname()[1]
def setup(root):
    root=pathlib.Path(root)
    t=root/"runtime"/"assetto";(t/"cfg").mkdir(parents=True)
    (t/"cfg"/"server_cfg.ini").write_text("[SERVER]\nNAME=fixture\n[WEATHER_0]\nGRAPHICS=clear\n")
    (t/"cfg"/"entry_list.ini").write_text("[CAR_0]\nMODEL=fixture_car\n")
    shutil.copyfile(ROOT/"tests"/"ac_fixture_server.py",t/"acServer");(t/"acServer").chmod(0o755)
    (t/"content"/"cars"/"fixture_car").mkdir(parents=True)
    track=t/"content"/"tracks"/"fixture_circuit";(track/"data").mkdir(parents=True)
    (track/"data"/"map.ini").write_text("[PARAMETERS]\nWIDTH=640\nHEIGHT=400\nX_OFFSET=320\nZ_OFFSET=200\nSCALE_FACTOR=1\n")
    import math
    img=Image.new("RGBA",(640,400));d=ImageDraw.Draw(img)
    pts=[(320+200*math.cos(i*math.tau/360)+35*math.cos(3*i*math.tau/360),200+115*math.sin(i*math.tau/360)+38*math.sin(2*i*math.tau/360)) for i in range(361)]
    d.line(pts,fill=(60,76,80),width=17,joint="curve");d.line(pts,fill=(220,234,225),width=5,joint="curve")
    img.save(track/"map.png")
def wait_for(fn,seconds=12):
    until=time.monotonic()+seconds
    while time.monotonic()<until:
        try:
            r=fn()
            if r:return r
        except (OSError,ValueError,urllib.error.URLError):pass
        time.sleep(.2)
    raise AssertionError("Timed out waiting for expected state")
def main():
    demo=os.environ.get("HOSTSTICK_DEMO_ROOT")
    tmp=tempfile.TemporaryDirectory() if not demo else None
    root=pathlib.Path(demo or tmp.name)
    root.mkdir(exist_ok=True,parents=True)
    for name in ("core","panel","config","tests"):
        shutil.copytree(ROOT/name,root/name,dirs_exist_ok=True,ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT/"api.py",root/"api.py")
    setup(root)
    p=free()
    print("Fixture HTTP port",p,flush=True)
    log=(root/"panel-test.log").open("w")
    proc=subprocess.Popen([sys.executable,"api.py","--port",str(p)],cwd=root,stdout=log,stderr=subprocess.STDOUT)
    url=f"http://127.0.0.1:{p}"
    def http(path,data=None,raw=False):
        req=urllib.request.Request(url+path,data=None if data is None else json.dumps(data).encode(),headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=3) as r:
            b=r.read()
        return b if raw else json.loads(b)
    def check(v,msg):
        if not v:raise AssertionError(msg)
        print("PASS:",msg,flush=True)
    try:
        wait_for(lambda:http("/api"))
        check(http("/api")["name"]=="HostStick","ordinary HostStick entry point")
        check(isinstance(http("/api/servers"),list),"Minecraft list unaffected")
        check(b'Assetto Corsa' in http("/",raw=True),"Minecraft navigation contains race mode")
        check(b'Circuit map' in http("/assetto.html",raw=True),"real race dashboard route")
        ov=http("/api/assetto")
        check(ov["runtime_ready"] and not ov["servers"],"runtime detected, initial state empty")
        ports=[free() for _ in range(4)]
        check(len(set(ports))==4,"isolated ports")
        data={"name":"racing-test","config":{"title":"HostStick test race","track":"fixture_circuit","cars":"fixture_car","game_port":ports[0],"http_port":ports[1],"plugin_port":ports[2],"timing_port":ports[3],"slots":6,"mode":"weekend"}}
        s=http("/api/assetto/create",data)
        check(s["name"]=="racing-test" and not s["running"],"create server via actual API")
        s=http("/api/assetto/start",{"name":"racing-test"})
        check(s["running"],"start fixture process via HostStick adapter")
        def receive():
            val=http("/api/assetto/server?name=racing-test")
            return val if len(val["timing"]["drivers"])==6 and val["timing"]["drivers"][0]["best"] and val["timing"]["drivers"][0]["fresh"] else None
        s=wait_for(receive)
        check(s["timing"]["session"]["type"]==2,"real UDP session packet decoded")
        check(s["timing"]["live"],"live UDP status")
        check(s["timing"]["drivers"][0]["name"]=="Alex Morgan","driver identification and timing order")
        check(s["timing"]["drivers"][0]["best"]==91234 and s["timing"]["drivers"][1]["gap"]==546,"lap times and deltas")
        pace=s["timing"]["drivers"][0]["pace"]
        check(pace["valid"]==5 and pace["invalid"]==1 and pace["avg"]==92144 and pace["best"]==91234 and pace["stddev"]>0,"pace average and sample deviation exclude cut laps")
        history_pace=http("/api/assetto/pace?name=racing-test")
        check(next(d["pace"] for d in history_pace["rows"] if d["name"]=="Alex Morgan")==pace and len(history_pace["sessions"])==1,"historical session pace matches live pace")
        check(history_pace["rows"][0]["name"]=="Sam de Vries","pace can favour more consistent driver despite slower best lap")
        check(s["timing"]["drivers"][0]["speed"]>100 and s["timing"]["drivers"][0]["fresh"],"real UDP x/z speed telemetry")
        check(s["map"]["width"]==640 and s["map"]["scale"]==1,"licensed-map-compatible config read")
        check(http("/api/assetto/map?name=racing-test",raw=True).startswith(b"\x89PNG"),"map PNG API")
        check(len(http("/api/assetto/history?name=racing-test"))==36,"persisted lap history")
        try:http("/api/assetto/save",data);raise AssertionError("running config accepted")
        except urllib.error.HTTPError as e:check(e.code==400,"running edit blocked")
        try:http("/api/assetto/create",{"name":"../escape","config":{}});raise AssertionError("unsafe instance name accepted")
        except urllib.error.HTTPError as e:check(e.code==400,"path traversal blocked")
        # Race weekend remains native-style Practice / Qualify / Race.
        import configparser
        cfg=configparser.ConfigParser();cfg.read(root/"data/assetto/instances/racing-test/server/cfg/server_cfg.ini")
        check(all(k in cfg for k in ("PRACTICE","QUALIFY","RACE")),"complete weekend config preserved")
        s=http("/api/assetto/stop",{"name":"racing-test"})
        check(not s["running"],"stop weekend fixture")
        hotports=[free() for _ in range(4)]
        hot={"name":"hotlap-test","config":{"title":"21-day Hotlap League","mode":"hotlap","challenge_title":"3-week hotlap challenge","challenge_days":21,"hotlap_minutes":1440,"track":"fixture_circuit","cars":"fixture_car","game_port":hotports[0],"http_port":hotports[1],"plugin_port":hotports[2],"timing_port":hotports[3],"slots":6}}
        http("/api/assetto/create",hot);http("/api/assetto/start",{"name":"hotlap-test"})
        cfg=configparser.ConfigParser();cfg.read(root/"data/assetto/instances/hotlap-test/server/cfg/server_cfg.ini")
        check("PRACTICE" in cfg and "QUALIFY" not in cfg and "RACE" not in cfg and cfg["SERVER"]["LOOP_MODE"]=="1","practice only loop configuration")
        check(cfg["PRACTICE"]["TIME"]=="1440","24-hour native practice period")
        bq="/api/assetto/challenge?name=hotlap-test"
        def board():
            b=http(bq)
            return b if len(b["rows"])==6 and sum(x["pace"]["valid"] for x in b["rows"])==30 else None
        b=wait_for(board)
        check(b["event"]["end"]-b["event"]["start"]==1814400,"three week persistent deadline")
        check(b["rows"][0]["name"]=="Alex Morgan" and b["rows"][0]["pace"]["best"]==91234,"hotlap best-time rank")
        check(next(d for d in b["rows"] if d["name"]=="Sam de Vries")["pace_rank"]==1,"pace rank independent from fastest lap")
        check(b["rows"][0]["top3_average"] is not None,"best three average requires three valid laps")
        eid=b["event"]["id"]
        http("/api/assetto/stop",{"name":"hotlap-test"})
        check(len(http(bq)["rows"])==6,"leaderboard persists with all drivers offline")
        try:http("/api/assetto/save",{"name":"hotlap-test","config":{"track":"other"}});raise AssertionError("rules modified in open challenge")
        except urllib.error.HTTPError as e:check(e.code==400,"challenge rules locked")
        http("/api/assetto/start",{"name":"hotlap-test"})
        def again():
            q=http(bq)
            return q if sum(x["pace"]["valid"] for x in q["rows"])==60 else None
        b=wait_for(again)
        check(b["event"]["id"]==eid and len(b["rows"])==6 and b["rows"][0]["pace"]["valid"]==10,"same drivers and event preserved across actual process restart")
        pace=http("/api/assetto/pace?name=hotlap-test")
        check(len(pace["sessions"])==2 and all(r["pace"]["valid"]==5 for r in pace["rows"]),"per-session pace remains distinct from challenge totals")
        if demo:
            (root/"demo-url.txt").write_text(url+"/assetto.html")
            print("DEMO READY",url,flush=True)
            until=time.monotonic()+100
            while time.monotonic()<until and not (root/"demo-done").exists():time.sleep(.25)
        s=http("/api/assetto/stop",{"name":"hotlap-test"})
        check(not s["running"],"stop hotlap fixture")
        http("/api/assetto/challenge-close",{"name":"hotlap-test"})
        check(http(bq)["event"]["state"]=="closed","challenge can close without deleting results")
        new=http("/api/assetto/challenge-new",{"name":"hotlap-test"})
        check(new["id"]!=eid and len(http(bq)["rows"])==0,"new challenge has empty classification")
        check(len(http(bq+"&event="+eid)["rows"])==6,"archived challenge remains accessible")
        s=http("/api/assetto/stop",{"name":"racing-test"})
        check(not s["running"],"stop fixture process via HostStick adapter")
        check(len(http("/api/assetto/history?name=racing-test"))==36,"history retained after stopping")
        print("ALL INTEGRATION TESTS PASSED",flush=True)
    finally:
        try:http("/api/hoststick/shutdown",{})
        except Exception:pass
        try:proc.wait(20)
        except subprocess.TimeoutExpired:proc.terminate();proc.wait(8)
        log.close()
        if proc.returncode:print((root/"panel-test.log").read_text()[-4000:])
        if tmp:tmp.cleanup()
if __name__=="__main__":main()
