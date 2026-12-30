import os
import shutil
import socket
import tempfile
import time
import unittest
from pathlib import Path
from core.bedrock import BedrockManager, valid_config
class BedrockTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.m=BedrockManager(Path(self.temp.name))
    def tearDown(self):
        self.m.shutdown();self.temp.cleanup()
    def test_create_save_backup(self):
        s=self.m.save("test",{"level-seed":"42"},create=True)
        self.assertEqual(s["config"]["level-seed"],"42")
        self.assertTrue(s["config"]["allow-list"])
        self.assertTrue(s["config"]["online-mode"])
        self.m.save("test",{"difficulty":"hard"})
        self.assertEqual(self.m.get("test")["config"]["difficulty"],"hard")
        self.assertTrue(self.m.backup("test")["success"])
        self.assertEqual(len(self.m.get("test")["backups"]),1)
    def test_reject(self):
        for invalid in [{"online-mode":False},{"server-port":22},{"level-name":"../test"},{"server-name":"a\nb"},{"foo":1}]:
            with self.assertRaises(ValueError): valid_config(invalid)
        with self.assertRaises(ValueError): self.m.save("../bad",{},create=True)
        self.m.save("one",{},create=True)
        with self.assertRaises(ValueError): self.m.save("two",{},create=True)
        with self.assertRaises(ValueError): self.m.start("one")
        with self.assertRaises(ValueError): self.m.console("one","stop")
    @unittest.skipUnless(os.environ.get("BEDROCK_TEST_RUNTIME"),"requires operator-supplied official BDS package")
    def test_native(self):
        src=Path(os.environ["BEDROCK_TEST_RUNTIME"])
        self.m.template.mkdir(parents=True,exist_ok=True)
        # Only runtime files: manager will skip any existing user world files.
        for p in src.iterdir():
            if p.name in ("worlds","logs","allowlist.json","permissions.json","whitelist.json","hoststick.log","backups"): continue
            if p.is_dir(): shutil.copytree(p,self.m.template/p.name)
            elif p.is_file(): shutil.copy2(p,self.m.template/p.name)
        s4=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s4.bind(("127.0.0.1",0));port4=s4.getsockname()[1];s4.close()
        s6=socket.socket(socket.AF_INET6,socket.SOCK_DGRAM);s6.bind(("::1",0));port6=s6.getsockname()[1];s6.close()
        if port6==port4: port6+=1
        self.m.save("native",{"server-port":port4,"server-portv6":port6,"level-seed":"42"},create=True)
        self.m.start("native")
        deadline=time.monotonic()+60
        while time.monotonic()<deadline and self.m.running("native") and not self.m.get("native")["ready"]: time.sleep(.2)
        self.assertTrue(self.m.get("native")["ready"],self.m.log("native"))
        self.assertTrue(self.m.get("native")["version"])
        self.assertTrue(self.m.console("native","list")["success"])
        with self.assertRaises(ValueError): self.m.backup("native")
        self.m.stop("native")
        self.assertFalse(self.m.running("native"))
        self.assertTrue((self.m.directory("native")/"worlds"/"BedrockWorld").exists())
        self.assertTrue(self.m.backup("native")["success"])
        self.m.start("native")
        deadline=time.monotonic()+60
        while time.monotonic()<deadline and self.m.running("native") and not self.m.get("native")["ready"]: time.sleep(.2)
        self.assertTrue(self.m.get("native")["ready"],self.m.log("native"))
        self.m.stop("native")
        print("Native BDS version:",self.m.get("native")["version"],"persisted world and graceful stop")
if __name__=="__main__": unittest.main()
