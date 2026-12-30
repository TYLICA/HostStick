"""Public read-only player listener, separate from the admin panel.
CM protocol: https://github.com/gro-ove/ac-server-wrapper
https://assettoserver.org/docs/faq/#how-do-i-allow-players-to-download-missing-content
"""
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json,re,threading
from urllib.parse import urlsplit,urlencode
from urllib.request import build_opener,ProxyHandler,HTTPRedirectHandler

ITEM_ID=re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")
HOST_NAME=re.compile(r"(?=.{1,253}\Z)(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)*[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\Z")
def host_name(value):
    value=str(value).strip()
    if value and not HOST_NAME.fullmatch(value):raise ValueError("Enter an IPv4 address or hostname (no scheme, path, or port).")
    return value
def clean_links(value):
    if not isinstance(value,dict) or set(value)-{"cars","tracks"}:raise ValueError("Expected car/track download links.")
    result={}
    for kind in ("cars","tracks"):
        items=value.get(kind,{})
        if not isinstance(items,dict) or len(items)>100:raise ValueError("Invalid content links.")
        out={}
        for key,item in items.items():
            if not isinstance(key,str) or not ITEM_ID.fullmatch(key) or not isinstance(item,dict):raise ValueError("Invalid download content ID.")
            url=str(item.get("url","")).strip()
            if not url:continue
            if len(url)>1800 or any(ord(c)<33 or ord(c)==127 for c in url) or "\\" in url:raise ValueError("Invalid download URL.")
            try:
                parsed=urlsplit(url);port=parsed.port
            except ValueError as exc:raise ValueError("Invalid download URL.") from exc
            if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:raise ValueError("Use an HTTPS download URL from the mod author, without login credentials or a fragment.")
            version=str(item.get("version","")).strip()
            if len(version)>80 or any(ord(c)<32 for c in version):raise ValueError("Invalid mod version.")
            out[key]={"url":url}
            if version:out[key]["version"]=version
        result[kind]=out
    return result
def selected_content(cfg):
    links=clean_links(cfg.get("content_links",{}))
    return {"cars":{key:links["cars"][key] for key in cfg["cars"].split(";") if key in links["cars"]},"track":links["tracks"].get(cfg["track"],{})}
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None
_native_opener=build_opener(ProxyHandler({}),NoRedirect())
def native_json(port,path):
    with _native_opener.open(f"http://127.0.0.1:{port}"+path,timeout=2) as res:data=res.read(1024*1024+1)
    if len(data)>1024*1024:raise ValueError("Native response exceeds limit.")
    obj=json.loads(data)
    if not isinstance(obj,dict):raise ValueError("Invalid native response.")
    return obj
INFO_FIELDS={"cars","clients","country","cport","durations","extra","inverted","ip","l","maxclients","name","pass","pickup","pit","port","session","sessiontypes","timed","timeleft","timeofday","timestamp","tport","track"}
PLAYER_FIELDS={"DriverName","DriverNation","DriverTeam","IsConnected","IsEntryList","Model","Skin"}
def read_info(cfg):
    info=native_json(cfg["http_port"],"/INFO")
    out={k:v for k,v in info.items() if k in INFO_FIELDS}
    out.update(name=cfg["title"]+" ℹ"+str(cfg["content_port"]),cport=cfg["http_port"],**{"pass":cfg["password_set"]})
    return out
def read_players(cfg):
    data=native_json(cfg["http_port"],"/JSON|-1")
    return {"Cars":[{k:v for k,v in d.items() if k in PLAYER_FIELDS} for d in data.get("Cars",[])[:100] if isinstance(d,dict)]}
def details(cfg):
    out=read_info(cfg)
    durations=out.get("durations",[]);kinds=out.get("sessiontypes",[])
    if isinstance(durations,list):
        out["durations"]=[v if i<len(kinds) and kinds[i]==3 and cfg["mode"]=="weekend" else v*60 for i,v in enumerate(durations) if isinstance(v,int)]
    out.update(name=cfg["title"],players=read_players(cfg),wrappedPort=cfg["content_port"],content=selected_content(cfg),description="Install the selected mods from authorized sources before joining. The stock launcher requires manual installation.")
    if cfg.get("content_host"):out["ip"]=cfg["content_host"]
    return out
def landing(cfg,host):
    title=escape(cfg["title"]);selected=selected_content(cfg)
    items=[("Car",car,selected["cars"].get(car,{})) for car in cfg["cars"].split(";")]
    items.append(("Track",cfg["track"]+(f" / {cfg['layout']}" if cfg["layout"] else ""),selected["track"]))
    rows=[]
    for kind,name,info in items:
        url=escape(info.get("url",""),quote=True);version=escape(info.get("version",""))
        link=f'<a rel="noopener noreferrer" href="{url}">Download from author</a>' if url else "<span>Install from your own licensed source</span>"
        rows.append(f"<li><small>{kind}</small><strong>{escape(name)}{' · '+version if version else ''}</strong>{link}</li>")
    target=escape(f"{host}:{cfg['game_port']}")
    join_url=escape("https://acstuff.ru/s/q:race/online/join?"+urlencode({"ip":host,"httpPort":cfg["http_port"]}),quote=True)
    return (f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} · Join race</title>
<style>body{{margin:0 auto;max-width:760px;padding:32px 18px;font:16px system-ui;background:#0e1115;color:#e8eef5}}h1{{font-size:30px}}p{{color:#aab8c5;line-height:1.55}}li{{display:grid;gap:8px;padding:16px;background:#181e25;border:1px solid #2b3642;border-radius:10px;margin-bottom:12px}}ul{{list-style:none;padding:0}}a{{color:#50da91}}small{{text-transform:uppercase;color:#92a1af;font-weight:bold}}.join{{display:inline-block;background:#50da91;color:#092415;padding:12px 20px;font-weight:bold;text-decoration:none;border-radius:8px}}footer{{color:#93a1af;font-size:13px}}</style>
<h1>{title}</h1><p>Server address: <strong>{target}</strong> · {'Password required; ask your host.' if cfg['password_set'] else 'No join password.'}</p>
<p>Install the exact car/track versions below in your own Assetto Corsa installation. Game DLC is not included. Content Manager can offer supported direct download links if content is missing.</p><ul>{''.join(rows)}</ul><a class="join" href="{join_url}" rel="noopener noreferrer">Open with Content Manager</a>
<p>Standard launcher: use the game server address / LAN browser after installing mods manually.</p><footer>HostStick · Player downloads only. No administration.</footer></html>""").encode("utf-8")
class ReadOnlyServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=True
class ContentShare:
    def __init__(self,cfg):
        public={k:cfg[k] for k in ("title","track","layout","cars","game_port","http_port","content_port","content_host","content_links","mode")}
        public["password_set"]=bool(cfg.get("password"))
        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                self.request.settimeout(4);super().setup()
            def log_message(self,*a):pass
            def deliver(self,body,mime,status=200):
                self.send_response(status);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(body)))
                self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
                self.send_header("Referrer-Policy","no-referrer")
                self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
                self.end_headers();self.wfile.write(body)
            def do_GET(self):
                try:
                    path=urlsplit(self.path).path
                    if path in ("/","/join"):
                        host=public["content_host"]
                        if not host:
                            try:host=host_name(urlsplit("//"+self.headers.get("Host","")).hostname or "")
                            except ValueError:host=""
                        self.deliver(landing(public,host or "127.0.0.1"),"text/html; charset=utf-8");return
                    if path=="/api/details":data=details(public)
                    elif path=="/INFO":data=read_info(public)
                    elif path=="/JSON" or re.fullmatch(r"/JSON\|(?:-1|[0-9]{1,24})",path):data=read_players(public)
                    else:self.deliver(b"Not found","text/plain",404);return
                    self.deliver(json.dumps(data,ensure_ascii=False).encode("utf-8"),"application/json; charset=utf-8")
                except (OSError,ValueError,TypeError):
                    self.deliver(b'{"error":"Game server not ready"}',"application/json",503)
        self.server=ReadOnlyServer(("0.0.0.0",cfg["content_port"]),Handler)
        self.thread=threading.Thread(target=self.server.serve_forever,args=(.15,),daemon=True,name="assetto-player-downloads");self.thread.start()
    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join(timeout=3)
