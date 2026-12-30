import hashlib, io, json, stat, tempfile, threading, unittest, urllib.error, urllib.request, zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from core.clientpack import ClientPackManager
from core.api import HostStickAPI

def fixture(version="26.4", files=None, entries=None):
    item={"path":"mods/demo.jar","hashes":{"sha1":"a"*40,"sha512":"b"*128},
          "downloads":["https://cdn.modrinth.com/data/demo/versions/test/demo.jar"],
          "fileSize":128,"env":{"client":"required","server":"unsupported"}}
    index={"formatVersion":1,"game":"minecraft","versionId":"1.0","name":"Roy optional",
           "files":[item] if files is None else files,"dependencies":{"minecraft":version,"fabric-loader":"0.20.1"}}
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("modrinth.index.json",json.dumps(index))
        for key,body in (entries if entries is not None else {
            "overrides/options.txt":"renderDistance:12\nkey_key.jump:key.keyboard.space",
            "client-overrides/config/demo.json":'{"enabled":true}'}).items():
            z.writestr(key,body)
    return out.getvalue()

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.server=SimpleNamespace(directory=self.temp.name,server_type="minecraft",version="26.4")
        self.servers=SimpleNamespace(load_server=lambda n:self.server if n=="roy" else self.missing())
        self.manager=ClientPackManager(self.servers)
    def tearDown(self):
        self.temp.cleanup()
    @staticmethod
    def missing():
        raise FileNotFoundError("Server not found")
    def upload(self,data=None,**kw):
        data=fixture() if data is None else data
        return self.manager.upload("roy",io.BytesIO(data),len(data),**kw)
    def test_import_keeps_server_unchanged(self):
        (self.root/"server.properties").write_text("online-mode=true\n")
        info=self.upload()
        self.assertEqual(info["settings"],["config/demo.json","options.txt"])
        self.assertEqual(info["loader"],{"fabric-loader":"0.20.1"})
        self.assertFalse(info["published"])
        self.assertFalse((self.root/"mods").exists())
        self.assertEqual((self.root/"server.properties").read_text(),"online-mode=true\n")
    def test_admin_public_lifecycle_persistence(self):
        data=fixture(); draft=self.upload(data)
        with self.assertRaises(ValueError): self.manager.publish("roy",False,draft["sha256"])
        with self.assertRaises(ValueError): self.manager.publish("roy",True,"bad")
        with self.assertRaises(FileNotFoundError): self.manager.open_public("roy","a"*43)
        published=self.manager.publish("roy",True,draft["sha256"])
        token=published["share_path"].split("/")[-2]
        self.manager=ClientPackManager(self.servers)
        h,filename,info=self.manager.open_public("roy",token)
        with h: self.assertEqual(h.read(),data)
        self.assertEqual(filename,"roy-1.0.mrpack")
        self.assertIn(b"vanilla",self.manager.player_page(info))
        self.manager.unpublish("roy")
        self.manager=ClientPackManager(self.servers)
        with self.assertRaises(FileNotFoundError): self.manager.open_public("roy",token)
    def test_reimport_revokes_link(self):
        draft=self.upload(); pub=self.manager.publish("roy",True,draft["sha256"])
        token=pub["share_path"].split("/")[-2]
        new=self.upload(fixture(entries={"overrides/options.txt":"renderDistance:20"}))
        self.assertNotEqual(draft["sha256"],new["sha256"]);self.assertFalse(new["published"])
        with self.assertRaises(FileNotFoundError): self.manager.open_public("roy",token)
    def test_version_mismatch_and_changed_server(self):
        with self.assertRaises(ValueError): self.upload(fixture(version="26.3"))
        draft=self.upload();pub=self.manager.publish("roy",True,draft["sha256"])
        self.server.version="26.4.1"
        self.assertFalse(self.manager.status("roy")["published"])
        with self.assertRaises(FileNotFoundError): self.manager.open_public("roy",pub["share_path"].split("/")[-2])
    def test_bundle_requires_explicit_rights(self):
        data=fixture(files=[],entries={"overrides/mods/my-private.jar":b"demo"})
        with self.assertRaises(ValueError): self.upload(data)
        self.assertEqual(self.upload(data,allow_bundles=True)["bundled"],["mods/my-private.jar"])
    def test_private_secret_or_unknown_path_blocked(self):
        for entries in [{"overrides/config/auth.json":"{}"},{"overrides/config/demo.json":'{"accessToken":"private"}'},
                        {"overrides/accounts.json":"{}"},{"overrides/saves/world/data":"private"},
                        {"server-overrides/config/demo.json":"{}"},{"overrides/config/../secret.json":"{}"},
                        {"overrides/config/C:/secret.json":"{}"},{"overrides/config/secret.bin":"binary"}]:
            with self.subTest(entries=entries),self.assertRaises(ValueError): self.upload(fixture(entries=entries))
        self.assertFalse(self.manager.status("roy")["present"])
    def test_url_hash_and_env_validation(self):
        with zipfile.ZipFile(io.BytesIO(fixture())) as z: valid=json.loads(z.read("modrinth.index.json"))["files"][0]
        for update in [{"path":"../../bad.jar"},{"downloads":["http://cdn.modrinth.com/a.jar"]},
                       {"downloads":["https://untrusted.example/a.jar"]},{"downloads":["https://cdn.modrinth.com/a.jar?token=secret"]},
                       {"hashes":{"sha1":"wrong"}},{"env":{"client":"unsupported","server":"required"}},{"path":"config/demo.txt"}]:
            with self.subTest(update=update),self.assertRaises(ValueError): self.upload(fixture(files=[dict(valid,**update)]))
    def test_duplicate_and_symlink_paths(self):
        with self.assertRaises(ValueError):
            self.upload(fixture(entries={"overrides/config/demo.json":"{}","client-overrides/config/DEMO.json":"{}"}))
        out=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(fixture())) as source,zipfile.ZipFile(out,"w") as archive:
            archive.writestr("modrinth.index.json",source.read("modrinth.index.json"))
            member=zipfile.ZipInfo("overrides/config/demo.json");member.create_system=3
            member.external_attr=(stat.S_IFLNK|0o777)<<16;archive.writestr(member,"/data/secret")
        with self.assertRaises(ValueError): self.upload(out.getvalue())
    def test_invalid_upload_does_not_replace_published(self):
        draft=self.upload();pub=self.manager.publish("roy",True,draft["sha256"])
        with self.assertRaises(ValueError): self.upload(b"invalid")
        self.assertEqual(self.manager.status("roy")["share_path"],pub["share_path"])
    def test_tampered_published_pack_denied(self):
        draft=self.upload();pub=self.manager.publish("roy",True,draft["sha256"])
        path=self.root/".hoststick-client-pack"/(draft["sha256"]+".mrpack")
        path.write_bytes(b"x"*draft["size"])
        with self.assertRaises(FileNotFoundError):
            self.manager.open_public("roy",pub["share_path"].split("/")[-2])
    def test_incomplete_upload(self):
        with self.assertRaises(ValueError): self.manager.upload("roy",io.BytesIO(b""),1)
    def test_http_local_remote(self):
        api=HostStickAPI();api.client_pack=self.manager
        api.panel_auth=SimpleNamespace(verify_token=lambda token:token=="admin")
        listeners=[]
        try:
            for remote in (False,True):
                server=ThreadingHTTPServer(("127.0.0.1",0),api.create_handler(remote=remote))
                threading.Thread(target=server.serve_forever,daemon=True).start();listeners.append(server)
            local,remote=["http://127.0.0.1:%s"%s.server_port for s in listeners]
            route="/api/servers/roy/client-pack"
            def request(base,path,body=None,admin=False):
                headers={"X-HostStick-Token":"admin"} if admin else {}
                req=urllib.request.Request(base+path,data=body,headers=headers)
                try:
                    with urllib.request.urlopen(req,timeout=4) as resp:return resp.status,resp.read()
                except urllib.error.HTTPError as error:return error.code,error.read()
            self.assertEqual(request(remote,route)[0],401)
            self.assertEqual(request(remote,route+"/upload",fixture())[0],401)
            status,body=request(local,route+"/upload",fixture())
            self.assertEqual(status,201);draft=json.loads(body);self.assertFalse(draft["published"])
            status,body=request(remote,route+"/publish",json.dumps({"reviewed":True,"sha256":draft["sha256"]}).encode(),admin=True)
            self.assertEqual(status,200);share=json.loads(body)["share_path"]
            self.assertEqual(request(remote,share)[0],200)
            status,payload=request(remote,share+"download")
            self.assertEqual(status,200);self.assertEqual(hashlib.sha256(payload).hexdigest(),draft["sha256"])
            self.assertEqual(request(remote,route+"/download")[0],401)
            self.assertEqual(request(remote,route+"/download",admin=True)[0],200)
            self.assertEqual(request(remote,share+"server.properties")[0],404)
            self.assertEqual(request(remote,"/client-pack/roy/"+"a"*43+"/download")[0],404)
            self.assertEqual(request(remote,route+"/unpublish",b"{}",admin=True)[0],200)
            self.assertEqual(request(remote,share+"download")[0],404)
        finally:
            for s in listeners:s.shutdown();s.server_close()
if __name__=="__main__":unittest.main()
