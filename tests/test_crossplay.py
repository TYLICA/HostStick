import hashlib
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from core.crossplay import CrossplayManager, PROJECTS

def jar(project):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("plugin.yml", "name: " + project)
        z.writestr("config.yml", "bedrock:\n  port: 19132\n  clone-remote-port: true\njava:\n  auth-type: online\n")
    return buffer.getvalue()

class Releases:
    def __init__(self):
        self.version = 1
        self.fail = False
        self.corrupt = False
        self.calls = []
    def _compatible_version(self, project, game, loader):
        self.calls.append((project, game, loader))
        if self.fail:
            raise OSError("network down")
        data = jar(project + str(self.version))
        return {"project_id": project, "version_number": str(self.version), "id": project,
                "files": [{"filename": project + ".jar", "size": len(data), "primary": True,
                           "hashes":{"sha512":hashlib.sha512(data).hexdigest()}, "data":data}],
                "dependencies": [{"project_id": PROJECTS["fabric-api"], "dependency_type":"required"}]
                    if loader == "fabric" and project == PROJECTS["geyser"] else []}
    def _download(self, file):
        return file["filename"], b"bad" if self.corrupt else file["data"]

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.server = SimpleNamespace(directory=self.tmp.name, server_type="minecraft", software="paper", version="26.4.1", port=25565)
        self.runtime = "STOPPED"
        self.releases = Releases()
        self.manager = CrossplayManager(SimpleNamespace(load_server=lambda n:self.server),
            SimpleNamespace(status=lambda n: {"state":self.runtime}), self.releases)
    def tearDown(self):
        self.tmp.cleanup()
    def test_paper_both_disable(self):
        status = self.manager.configure("x", {"geyser":True,"via":True,"port":19134})
        self.assertEqual(len(status["managed"]),2)
        self.assertIn("port: 19134", (self.root/"plugins/Geyser-Spigot/config.yml").read_text())
        self.assertIn("auth-type: online",(self.root/"plugins/Geyser-Spigot/config.yml").read_text())
        self.assertTrue((self.root/"plugins/HostStick-viaversion.jar").exists())
        self.manager.configure("x", {"geyser":False})
        self.assertFalse((self.root/"plugins/HostStick-geyser.jar").exists())
        self.assertTrue((self.root/"plugins/HostStick-viaversion.jar").exists())
    def test_stable_release_preferred(self):
        class API(Releases):
            def _json(self,url):
                common = dict(project_id=PROJECTS["viaversion"],game_versions=["26.4.1"],loaders=["paper"],
                              files=[{"filename":"official.jar"}])
                return [dict(common,version_type="beta",date_published="2026-12-30"),
                        dict(common,version_type="release",date_published="2026-12-29")]
        self.manager.modrinth=API()
        entry=self.manager._version(PROJECTS["viaversion"],"26.4.1","paper")
        self.assertEqual(entry["version_type"],"release")
    def test_prerelease_requires_opt_in(self):
        class Beta(Releases):
            def _compatible_version(self,*args):
                return dict(super()._compatible_version(*args),version_type="beta")
        self.manager.modrinth=Beta()
        with self.assertRaises(ValueError):
            self.manager.configure("x", {"via":True})
        info=self.manager.configure("x", {"via":True,"allow_prerelease":True})
        self.assertEqual(info["managed"]["viaversion"]["version_type"],"beta")
    def test_auto_update_and_fail(self):
        self.manager.configure("x", {"via":True})
        self.releases.version=2
        self.manager.before_start(self.server)
        self.assertEqual(self.manager.status("x")["managed"]["viaversion"]["version"],"2")
        self.releases.fail=True
        self.manager.before_start(self.server)
        self.assertIn("network down",self.manager.status("x")["last_error"])
        self.assertEqual(self.manager.status("x")["managed"]["viaversion"]["version"],"2")
    def test_corrupt_no_partial(self):
        self.releases.corrupt=True
        with self.assertRaises(ValueError):
            self.manager.configure("x", {"geyser":True})
        self.assertFalse((self.root/"plugins/HostStick-geyser.jar").exists())
        self.assertFalse(self.manager.status("x")["geyser"])
    def test_manual_not_touched(self):
        folder=self.root/"plugins"; folder.mkdir()
        original=folder/"Geyser-Spigot.jar"; original.write_bytes(jar("Geyser-Spigot"))
        with self.assertRaises(ValueError):
            self.manager.configure("x", {"geyser":True})
        self.assertEqual(original.read_bytes(),jar("Geyser-Spigot"))
        self.assertEqual(self.manager.status("x")["unmanaged"]["geyser"],["Geyser-Spigot.jar"])
    def test_disable_independently_offline(self):
        self.manager.configure("x", {"geyser":True,"via":True})
        self.releases.fail=True
        status=self.manager.configure("x", {"geyser":False})
        self.assertFalse(status["geyser"])
        self.assertTrue(status["via"])
    def test_generated_default_config(self):
        from unittest.mock import patch
        original=jar
        def modern(project):
            buffer=io.BytesIO()
            with zipfile.ZipFile(buffer,"w") as z:
                z.writestr("plugin.yml","name: "+project)
            return buffer.getvalue()
        with patch(__name__+".jar", modern):
            self.manager.configure("x", {"geyser":True,"port":19140})
        conf=(self.root/"plugins/Geyser-Spigot/config.yml").read_text()
        self.assertIn("port: 19140",conf)
        self.assertIn("auth-type: online",conf)
    def test_transaction_rollback(self):
        from unittest.mock import patch
        from core import crossplay
        original=crossplay.write_atomic
        def bad(path,data):
            if path.name==".hoststick-crossplay.json":
                raise OSError("disk full")
            return original(path,data)
        with patch("core.crossplay.write_atomic",bad):
            with self.assertRaises(OSError):
                self.manager.configure("x", {"geyser":True,"via":True})
        self.assertFalse((self.root/"plugins/HostStick-geyser.jar").exists())
        self.assertFalse((self.root/"plugins/HostStick-viaversion.jar").exists())
        self.assertFalse((self.root/"plugins/Geyser-Spigot/config.yml").exists())
    def test_secure_access_restricts_even_without_auto_update(self):
        self.manager.configure("x", {"geyser":True,"auto_update":False})
        self.server.secure_access=True
        self.manager.before_start(self.server)
        conf=(self.root/"plugins/Geyser-Spigot/config.yml").read_text()
        self.assertIn("address: 127.0.0.1",conf)
    def test_current_geyser_transport(self):
        class Modern(Releases):
            def _compatible_version(self,*args):
                return dict(super()._compatible_version(*args),version_number="2.13.0-b1359",version_type="beta")
        self.manager.modrinth=Modern()
        self.manager.configure("x",{"geyser":True,"allow_prerelease":True,"port":19140})
        conf=(self.root/"plugins/Geyser-Spigot/config.yml").read_text()
        self.assertIn("transport: nethernet",conf)
        self.assertIn("port: 19140",conf)
    def test_port_collision(self):
        import socket
        with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as blocker:
            blocker.bind(("127.0.0.1",0));blocker.listen(1)
            port=blocker.getsockname()[1]
            self.manager.configure("x",{"geyser":True,"port":port})
            with self.assertRaisesRegex(ValueError,"already in use"):
                self.manager.before_start(self.server)
    def test_running_refuses(self):
        self.runtime="RUNNING"
        with self.assertRaises(ValueError):
            self.manager.configure("x", {"via":True})
        self.assertEqual(self.releases.calls,[])
    def test_fabric_dependency(self):
        self.server.software="fabric"
        status=self.manager.configure("x", {"geyser":True,"via":True})
        self.assertEqual(status["managed"]["viaversion"]["project"],PROJECTS["viafabric"])
        self.assertIn("fabric-api",status["managed"])
        self.manager.configure("x", {"geyser":False,"via":False})
        self.assertTrue((self.root/"mods/HostStick-fabric-api.jar").exists())
    def test_unsupported(self):
        self.server.software="vanilla"
        with self.assertRaises(ValueError):
            self.manager.configure("x", {"geyser":True})
    def test_unsafe_manifest(self):
        import json
        (self.root/".hoststick-crossplay.json").write_text(json.dumps({"managed":{"geyser":{"filename":"../../other.jar","folder":"plugins","sha512":"a"*128}}}))
        with self.assertRaises(ValueError):
            self.manager.status("x")
    def test_tampered(self):
        self.manager.configure("x", {"via":True})
        p=self.root/"plugins/HostStick-viaversion.jar";p.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            self.manager.configure("x", {"via":False})
        self.assertEqual(p.read_bytes(),b"edited")
if __name__=="__main__":
    unittest.main()
