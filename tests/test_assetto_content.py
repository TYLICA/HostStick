"""Integration test against actual HostStick entry point and synthetic game HTTP/UDP fixture."""
import json,pathlib,shutil,socket,subprocess,sys,tempfile,threading,urllib.request,urllib.error
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from test_assetto import setup,free,wait_for
ROOT=pathlib.Path(__file__).resolve().parents[1]
def main():
 with tempfile.TemporaryDirectory() as tmp:
    root=pathlib.Path(tmp)
    for n in ("core","panel","config","tests"):shutil.copytree(ROOT/n,root/n,ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT/"api.py",root/"api.py");setup(root)
    mod=root/"runtime/assetto/content/cars/fixture_car";(mod/"ui").mkdir()
    (mod/"ui/ui_car.json").write_text(json.dumps({"name":"Example race car","version":"1.0"}));(mod/"data.acd").write_bytes(b"synthetic-checksum")
    p,game,http_port,plugin,timing,public=[free() for i in range(6)]
    assert len({p,game,http_port,plugin,timing,public})==6
    base=f"http://127.0.0.1:{p}";player=f"http://127.0.0.1:{public}"
    proc=subprocess.Popen([sys.executable,"api.py","--port",str(p)],cwd=root,stdout=subprocess.DEVNULL,stderr=subprocess.STDOUT);native=None
    def request(url,path,data=None,text=False):
        req=urllib.request.Request(url+path,data=None if data is None else json.dumps(data).encode(),headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req,timeout=4) as response:
            raw=response.read();return raw.decode() if text else json.loads(raw)
    def api(path,data=None,text=False):return request(base,path,data,text)
    def check(cond,msg):
        assert cond,msg
        print("PASS:",msg,flush=True)
    def reject(path,data,code=400):
        try:api(path,data);raise AssertionError("Expected HTTP failure")
        except urllib.error.HTTPError as error:assert error.code==code,error.code
    def not_listening():
        with socket.socket() as sock:
            sock.settimeout(.3);return sock.connect_ex(("127.0.0.1",public))!=0
    try:
        wait_for(lambda:api("/api"));ov=api("/api/assetto")
        check(ov["content"]["car_details"][0]["label"]=="Example race car","installed mod metadata discovered")
        check("Player downloads" in api("/assetto.html",text=True),"admin panel content card")
        conf={"title":"Test race <safe>","track":"fixture_circuit","cars":"fixture_car","mode":"weekend","slots":6,
              "game_port":game,"http_port":http_port,"plugin_port":plugin,"timing_port":timing,"content_port":public,
              "content_host":"127.0.0.1","password":"private-join","admin_password":"private-admin",
              "content_links":{"cars":{"fixture_car":{"url":"https://example.com/fixture.zip","version":"1.0"},"unselected":{"url":"https://example.com/never-show.zip"}},"tracks":{"fixture_circuit":{"url":"https://example.com/track.zip"}}}}
        name={"name":"racer"};api("/api/assetto/create",{**name,"config":conf});api("/api/assetto/start",name)
        check(not_listening(),"sharing defaults OFF");api("/api/assetto/stop",name)
        for url in ("javascript:alert(1)","https://secret:token@example.com/a.zip","http://example.com/x.zip"):
            reject("/api/assetto/save",{**name,"config":{"content_links":{"cars":{"fixture_car":{"url":url}}}}})
        check(True,"unsafe protocols and URL credentials refused");reject("/api/assetto/save",{**name,"config":{"content_enabled":True,"content_port":game}})
        check(True,"port collision blocked")
        new=mod.parent/"new_mod";new.mkdir();(new/"data.acd").write_bytes(b"new-synthetic")
        instance=root/"data/assetto/instances/racer/server/content/cars";(mod/"data.acd").write_bytes(b"different-template-version")
        check("new_mod" in api("/api/assetto/server?name=racer")["content"]["cars"],"new template car visible for existing instance")
        api("/api/assetto/save",{**name,"config":{"cars":"fixture_car;new_mod","content_enabled":True}});api("/api/assetto/start",name)
        check((instance/"new_mod/data.acd").read_bytes()==b"new-synthetic" and (instance/"fixture_car/data.acd").read_bytes()==b"synthetic-checksum","new car imported; existing content not overwritten")
        ini=(root/"data/assetto/instances/racer/server/cfg/server_cfg.ini").read_text();check("CARS=fixture_car;new_mod" in ini and "ℹ"+str(public) in ini,"native selection and CM discovery suffix")
        class Native(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def do_GET(self):
                if self.path=="/INFO":obj={"name":"Test","cars":["fixture_car","new_mod"],"track":"fixture_circuit","cport":http_port,"port":game,"tport":game,"durations":[20,15,10],"sessiontypes":[1,2,3],"pass":True,"admin_password":"private-admin","password":"private-join"}
                elif self.path=="/JSON|-1":obj={"Cars":[{"DriverName":"Fixture","Model":"fixture_car","Skin":"default","IsConnected":True,"GUID":"private-steam-guid"}]}
                else:self.send_error(404);return
                raw=json.dumps(obj).encode();self.send_response(200);self.send_header("Content-Length",str(len(raw)));self.end_headers();self.wfile.write(raw)
        native=ThreadingHTTPServer(("127.0.0.1",http_port),Native);threading.Thread(target=native.serve_forever,daemon=True).start()
        data=request(player,"/api/details")
        check(data["content"]["cars"]=={"fixture_car":{"url":"https://example.com/fixture.zip","version":"1.0"}} and data["content"]["track"]["url"].endswith("track.zip"),"selected authorized CM links only")
        check(data["durations"]==[1200,900,10] and data["wrappedPort"]==public,"CM durations and wrapper port")
        page=request(player,"/",text=True);serialized=json.dumps(data)+page
        check(not any(k in serialized for k in ("private-admin","private-join","private-steam-guid","never-show.zip")),"no credentials, GUID or unselected URL published")
        check("Test race &lt;safe&gt;" in page and "fixture.zip" in page and "Install from your own licensed source" in page and "httpPort="+str(http_port) in page,"escaped fallback page and CM join link")
        for path in ("/api/assetto","/api/servers","/api/assetto/log?name=racer","/../../cfg/server_cfg.ini"):
            try:request(player,path);raise AssertionError("Unsafe route accessible")
            except urllib.error.HTTPError as e:assert e.code==404
        try:request(player,"/api/assetto/stop",name);raise AssertionError("Public POST accepted")
        except urllib.error.HTTPError as e:assert e.code==501
        check(True,"public port cannot access admin, local files or mutate server");api("/api/assetto/stop",name)
        check(not_listening(),"player port closes when server stops")
    finally:
        if native:native.shutdown();native.server_close()
        try:api("/api/hoststick/shutdown",{})
        except Exception:pass
        try:proc.wait(20)
        except subprocess.TimeoutExpired:proc.terminate();proc.wait(5)
if __name__=="__main__":main()
