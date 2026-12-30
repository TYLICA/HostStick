"""Actual HostStick route/UI fixture; official downloads mocked for reproducibility."""
import sys, pathlib, os
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from core.api import HostStickAPI
from http.server import ThreadingHTTPServer
from test_crossplay import Releases
api=HostStickAPI()
api.crossplay.modrinth=Releases()
api.server_manager.create_server("crossplay-test",version="26.4.1",software="fabric",port=25567,management_port=25568)
api.crossplay.configure("crossplay-test",{"geyser":True,"via":True,"port":19140})
server=ThreadingHTTPServer(("127.0.0.1",0),api.create_handler())
print("READY",server.server_address[1],flush=True)
server.serve_forever()
