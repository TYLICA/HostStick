"""Portable integration: real stdio, deterministic mock cloud, real HTTP access boundaries."""
import http.client
import json
import os
import pathlib
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from core.playit import PortablePlayit, PlayitError
from core.api import HostStickAPI

AGENT="11111111-2222-3333-4444-555555555555"
TUNNEL="aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
MARKER="HostStick-"+"a"*24

class Cloud:
    def __init__(self):
        self.items=[]; self.calls=[]
    def __call__(self,path,data,key):
        self.calls.append((path,data,key))
        if path=="/v1/agents/rundata":
            return {"agent_id":AGENT,"permissions":{"is_self_managed":True},"tunnels":self.items,"pending":[]}
        if path=="/v1/tunnels/create":
            self.items.append({"id":TUNNEL,"name":data["name"],"port_type":"tcp","port_count":1,"tunnel_type":"minecraft-java","agent_config":data["origin"]["data"]["config"],"display_address":"sample.tun.ply.gg","disabled_reason":None})
            return {"id":TUNNEL}
        if path=="/v1/tunnels/config":
            self.items[0]["agent_config"]=data["new_config"];return None
        if path=="/tunnels/delete":
            self.items=[];return None
        raise AssertionError(path)

class PortableTests(unittest.TestCase):
    def test_create_refresh_update_and_remove_only_matching(self):
        with tempfile.TemporaryDirectory() as d:
            cloud=Cloud();p=PortablePlayit(d,api=cloud)
            p.key_path.write_text("ab"*32);p.flag.touch()
            with patch.object(p,"running",return_value=True):
                result=p.publish(MARKER,64005)
                self.assertEqual(result["tunnel_id"],TUNNEL)
                call=cloud.calls[1]
                self.assertEqual(call[1]["ports"],{"type":"tunnel-type","details":"minecraft-java"})
                self.assertEqual(call[1]["origin"]["data"]["config"],p._config(64005))
                self.assertIsNone(call[1]["alloc"])
                self.assertEqual(p.publish(MARKER,64005)["address"],"sample.tun.ply.gg")
                self.assertEqual(len([c for c in cloud.calls if c[0]=="/v1/tunnels/create"]),1)
                self.assertTrue(p.publish(MARKER,64006,create=False)["disabled"])
                self.assertTrue(p.publish(MARKER,64006)["pending"])
                self.assertEqual(p.publish(MARKER,64006)["address"],"sample.tun.ply.gg")
                with self.assertRaises(PlayitError): p.publish(MARKER,64001)
                p.remove(MARKER)
                self.assertEqual(cloud.calls[-1][1],{"tunnel_id":TUNNEL})
                with self.assertRaises(PlayitError): p.publish(MARKER,64005,existing_id=TUNNEL)

    def test_claim_key_never_in_status(self):
        with tempfile.TemporaryDirectory() as d:
            p=PortablePlayit(d)
            p.key_path.write_text("ab"*32)
            p.flag.touch()
            status=p.status()
            self.assertTrue(status["linked"])
            self.assertNotIn("ab"*32,json.dumps(status))
            self.assertFalse(status["agent_running"])
            p.disconnect()
            self.assertFalse(p.flag.exists())
            self.assertTrue(p.key_path.exists())

    def test_mock_claim_and_persistence(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            def api(path,data,key=None):
                calls.append((path,data,key))
                return "UserAccepted" if path=="/claim/setup" else {"secret_key":"ab"*32}
            p=PortablePlayit(d,api)
            def provision(kind,**kwargs):
                self.assertEqual(kind,"set_secret")
                p.key_path.write_text(kwargs["secret"])
                return {"success":True}
            with patch.object(p,"_start"),patch.object(p,"_request",side_effect=provision):
                p._claim()
            self.assertTrue(p.flag.is_file())
            self.assertEqual(p.phase,"linked")
            self.assertEqual(calls[0][1]["agent_type"],"self-managed")
            self.assertEqual(calls[0][1]["code"],calls[1][1]["code"])
            self.assertIsNone(calls[1][2])
            self.assertFalse(p.claim_url)
            self.assertNotIn("ab"*32,json.dumps(p.status()))

    def test_native_daemon_no_account(self):
        binary=os.environ.get("PLAYIT_TEST_BINARY")
        if not binary: self.skipTest("Provide verified official platform binary using PLAYIT_TEST_BINARY.")
        with tempfile.TemporaryDirectory() as d:
            p=PortablePlayit(d);path,digest=p._binary()
            shutil.copy2(binary,path)
            p._start()
            try:
                self.assertTrue(p.running())
                self.assertEqual(p._request("get_state")["state"],"waiting_for_secret")
                self.assertFalse(p.status()["linked"])
            finally: p.shutdown()
            self.assertFalse(p.running())
            self.assertFalse(p.key_path.exists())

    def test_real_http_access_and_saved_address(self):
        with tempfile.TemporaryDirectory() as d,patch("core.servers.SERVERS_DIR",pathlib.Path(d)/"servers"):
            api=HostStickAPI();cloud=Cloud()
            api.playit=PortablePlayit(pathlib.Path(d)/"playit",cloud)
            api.playit.root.mkdir();api.playit.key_path.write_text("ab"*32);api.playit.flag.touch()
            api.server_manager.create_server("FIXTURE",version="26.4",port=64005,management_port=64105)
            server=ThreadingHTTPServer(("127.0.0.1",0),api.create_handler())
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            def call(method,path,body=None,source="127.0.0.1",origin=None):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=4,source_address=(source,0))
                headers={"Content-Type":"application/json"}
                if origin: headers["Origin"]=origin
                try:
                    c.request(method,path,None if body is None else json.dumps(body),headers)
                    r=c.getresponse();return r.status,json.loads(r.read())
                finally: c.close()
            try:
                self.assertEqual(call("GET","/api/playit/status")[0],200)
                self.assertEqual(call("GET","/api/playit/status",source="127.0.0.2")[0],403)
                self.assertEqual(call("POST","/api/playit/connect",{},origin="https://evil.example")[0],403)
                path="/api/servers/FIXTURE/playit-managed"
                with patch.object(api.playit,"running",return_value=True):
                    self.assertEqual(call("POST",path,{"action":"publish"})[0],200)
                    self.assertEqual(call("POST",path,{"action":"refresh"})[1]["address"],"sample.tun.ply.gg")
                    self.assertEqual(call("GET","/api/servers/FIXTURE")[1]["playit_address"],"sample.tun.ply.gg")
                    self.assertTrue(call("GET","/api/servers/FIXTURE")[1]["playit_managed"])
                    with self.assertRaises(ValueError):api.delete_server("FIXTURE")
                    self.assertEqual(call("POST",path,{"action":"remove"})[0],200)
                    self.assertFalse(call("GET","/api/servers/FIXTURE")[1]["playit_managed"])
                    self.assertEqual(call("GET","/api/servers/FIXTURE")[1]["playit_address"],"")
            finally:server.shutdown();server.server_close();worker.join()

if __name__=="__main__":unittest.main()
