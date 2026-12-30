"""Playit address display: no Playit account credentials or tunnel control."""
import http.client
import json
import pathlib
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import ThreadingHTTPServer
from core.api import HostStickAPI

class PlayitTests(unittest.TestCase):
    def test_validation(self):
        for value, expected in [
            (" Example.tun.ply.gg ", "example.tun.ply.gg"),
            ("example.mctun.net:02221", "example.mctun.net:2221"),
            ("8.8.8.8:22210", "8.8.8.8:22210"),
            ("", ""),
        ]:
            with self.subTest(value=value):
                self.assertEqual(HostStickAPI.validate_playit_address(value), expected)
        for value in ["https://example.tun.ply.gg", "127.0.0.1:64001", "10.0.0.1:25565", "8.8.8.8", "224.0.0.1:123", "example.com:65536", "example.com:0", "example.com:-1", "example.com:１２３", "example.com:80/path", "<script>", "abc", "foo.local", None, {"password":"secret"}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                HostStickAPI.validate_playit_address(value)

    def test_actual_http_and_persistence(self):
        with tempfile.TemporaryDirectory() as tmp, patch("core.servers.SERVERS_DIR", pathlib.Path(tmp)):
            api = HostStickAPI()
            api.server_manager.create_server("PLAYIT-TEST", version="26.4", port=64005, management_port=64105)
            api.server_manager.create_server("SECOND", version="26.4", port=64006, management_port=64106)
            api.server_manager.create_server("BEDROCK", server_type="bedrock", version="26.4", port=64007, management_port=64107)
            server = ThreadingHTTPServer(("127.0.0.1",0),api.create_handler())
            t=threading.Thread(target=server.serve_forever,daemon=True);t.start()
            def request(method,path,body=None,source="127.0.0.1"):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=5,source_address=(source,0))
                try:
                    c.request(method,path, None if body is None else json.dumps(body), {"Content-Type":"application/json"})
                    r=c.getresponse();return r.status,json.loads(r.read())
                finally: c.close()
            try:
                path="/api/servers/PLAYIT-TEST"
                before=api.server_manager.load_server("PLAYIT-TEST")
                self.assertEqual(request("POST",path+"/playit",{"address":"example.tun.ply.gg"},"127.0.0.2")[0],403)
                self.assertEqual(request("POST",path+"/playit",{"address":"https://evil.test"})[0],400)
                self.assertEqual(request("POST",path+"/playit",{"address":"example.tun.ply.gg","token":"x"})[0],400)
                self.assertEqual(request("POST","/api/servers/BEDROCK/playit",{"address":"example.tun.ply.gg"})[0],400)
                self.assertEqual(request("POST",path+"/playit",{"address":"example.tun.ply.gg"}),(200,{"success":True,"playit_address":"example.tun.ply.gg"}))
                self.assertEqual(request("GET",path)[1]["playit_address"],"example.tun.ply.gg")
                self.assertEqual(request("GET","/api/servers/SECOND")[1]["playit_address"],"")
                after=api.server_manager.load_server("PLAYIT-TEST")
                self.assertEqual(after.extra["playit_address"],"example.tun.ply.gg")
                self.assertEqual(after.port,before.port)
                self.assertEqual(after.secure_access,before.secure_access)
                self.assertEqual(after.relay_enabled,before.relay_enabled)
                self.assertEqual(HostStickAPI().get_server("PLAYIT-TEST")["playit_address"],"example.tun.ply.gg")
                self.assertEqual(request("POST",path+"/playit",{"address":""})[0],200)
                self.assertNotIn("playit_address",api.server_manager.load_server("PLAYIT-TEST").extra)
            finally: server.shutdown();server.server_close();t.join()

if __name__=="__main__": unittest.main()
