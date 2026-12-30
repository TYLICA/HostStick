"""Optional actual official file verification. Does not launch/download to a user server."""
import sys
import os,json,tempfile,pathlib,types
from urllib.parse import urlparse
import httpx
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from core.crossplay import CrossplayManager
c=httpx.Client(proxy=os.environ.get("HTTPS_PROXY"),verify=os.environ.get("SSL_CERT_FILE",True),trust_env=False,follow_redirects=True,timeout=60)
class OfficialReleaseSource:
 def _json(self,url):
  if urlparse(url).hostname!="api.modrinth.com":raise ValueError("Unexpected API")
  r=c.get(url);r.raise_for_status();return r.json()
 def _download(self,info):
  u=info["url"]
  if urlparse(u).hostname!="cdn.modrinth.com":raise ValueError("Unexpected CDN")
  r=c.get(u);r.raise_for_status()
  if r.url.host!="cdn.modrinth.com":raise ValueError("Unexpected redirected CDN")
  return info["filename"],r.content
for sw in ["fabric","paper"]:
 with tempfile.TemporaryDirectory() as td:
  s=types.SimpleNamespace(directory=td,server_type="minecraft",software=sw,version="26.4.1",port=25565,management_port=25575,secure_access=False)
  m=CrossplayManager(types.SimpleNamespace(load_server=lambda n:s),types.SimpleNamespace(status=lambda n:{"state":"STOPPED"}),OfficialReleaseSource())
  status=m.configure("official",{"geyser":True,"via":True,"allow_prerelease":True,"port":19134})
  print("VERIFIED OFFICIAL JARS",sw,json.dumps({k:{a:v.get(a) for a in ("version","version_type","sha512","folder","game")} for k,v in status["managed"].items()}),flush=True)
  cfg=pathlib.Path(td)/("config/Geyser-Fabric/config.yml" if sw=="fabric" else "plugins/Geyser-Spigot/config.yml")
  assert "port: 19134" in cfg.read_text() and "transport: nethernet" in cfg.read_text()
  assert "auth-type: online" in cfg.read_text()
  m.configure("official",{"geyser":False,"via":False})
  assert not list(pathlib.Path(td).rglob("HostStick-geyser.jar"))
  assert not list(pathlib.Path(td).rglob("HostStick-viaversion.jar"))
  print("Safe toggle OFF verified",sw,flush=True)
