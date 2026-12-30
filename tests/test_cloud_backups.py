"""No real cloud account: real rclone local alias as destination."""
import json, tempfile, subprocess, shutil, os, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from core import backups
from core.cloud_backups import CloudBackupManager
from core.bedrock import BedrockManager
from core.scheduler import Scheduler

@unittest.skipUnless(shutil.which("rclone"),"requires rclone")
class CloudTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.remote=self.root/"remote"; self.remote.mkdir()
        self.cfg=self.root/"rclone.conf"; self.cfg.write_text(f"[mydrive]\ntype = alias\nremote = {self.remote}\n")
        self.env=patch.dict(os.environ,{"RCLONE_CONFIG":str(self.cfg)}); self.env.start()
        self.cloud=CloudBackupManager(self.root)
        self.srvs=self.root/"servers"; self.srvs.mkdir()
        self.local=self.root/"backups"; self.local.mkdir()
        self.patches=[patch.object(backups,"SERVERS_DIR",self.srvs),patch.object(backups,"backups_root",lambda:self.local)]
        for p in self.patches:p.start()
        self.world=self.srvs/"java"; self.world.mkdir()
        self.original=b"unchanged world bytes"*8192
        (self.world/"world.dat").write_bytes(self.original)
        self.server=SimpleNamespace(directory=str(self.world),server_type="minecraft",version="fixture")
        self.state="STOPPED"
        def save(name): self.saved=True
        self.manager=backups.BackupManager(SimpleNamespace(load_server=lambda n:self.server),SimpleNamespace(status=lambda n:{"state":self.state},management_save=save),cloud=self.cloud)
    def tearDown(self):
        for p in self.patches:p.stop()
        self.env.stop();self.temp.cleanup()
    def enable(self, mode="compact"): return self.cloud.configure({"enabled":True,"remote":"mydrive","compression":mode})
    def test_settings_validation(self):
        self.assertFalse(self.cloud.settings()["enabled"])
        self.assertEqual(self.cloud.snapshot()["remotes"],["mydrive"])
        for bad in [{"remote":"--config=/etc/passwd"},{"folder":"../bad"},{"password":"private"},{"enabled":"yes"}]:
            with self.assertRaises(ValueError): self.cloud.configure(bad)
        self.enable()
        self.assertTrue(self.cloud.test_connection()["success"])
        self.assertNotIn("type = alias",json.dumps(self.cloud.snapshot()))
        self.assertNotIn(str(self.remote),self.cloud.settings_path.read_text())
    def test_real_transfer_restore_deflate_and_lzma(self):
        self.enable()
        for mode,method in [("compact",zipfile.ZIP_DEFLATED),("maximum",zipfile.ZIP_LZMA)]:
            self.enable(mode)
            backup=self.manager.create_backup("java")
            self.assertEqual(backup["cloud"]["status"],"uploaded")
            local=Path(backup["path"])
            remote=self.remote/"HostStick/servers/java"/local.name
            self.assertEqual(local.read_bytes(),remote.read_bytes())
            with zipfile.ZipFile(remote) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(z.getinfo("world.dat").compress_type,method)
                self.assertEqual(z.read("world.dat"),self.original)
            self.manager.delete_backup("java",backup["id"])
            self.assertTrue(remote.exists())
            # Re-download via rclone to the local backup directory, restore
            subprocess.run(["rclone","copyto","mydrive:HostStick/servers/java/"+local.name,str(local)],check=True,capture_output=True)
            (self.world/"world.dat").write_bytes(b"modified")
            self.assertTrue(self.manager.restore_backup("java",backup["id"])["success"])
            self.assertEqual((self.world/"world.dat").read_bytes(),self.original)
    def test_live_deferred_not_retryable(self):
        self.enable();self.state="RUNNING"
        result=self.manager.create_backup("java")
        self.assertTrue(self.saved)
        self.assertEqual(result["cloud"]["status"],"deferred")
        self.assertTrue(Path(result["path"]).is_file())
        self.assertFalse((self.remote/"HostStick").exists())
        with self.assertRaises(ValueError): self.manager.upload_backup("java",result["id"])
    def test_failed_transfer_preserves_local(self):
        self.enable()
        # Simulate quota/fatal provider exit; no destructive command follows.
        original=self.cloud._call
        def fail(args,timeout):
            if args[0]=="copyto": raise RuntimeError("rclone failed (exit 7); check quota.")
            return original(args,timeout)
        with patch.object(self.cloud,"_call",side_effect=fail):
            result=self.manager.create_backup("java")
        self.assertEqual(result["cloud"]["status"],"failed")
        self.assertTrue(Path(result["path"]).exists())
        self.assertEqual(self.cloud.last_result("servers","java",Path(result["path"]).name)["status"],"failed")
        self.assertEqual(self.manager.upload_backup("java",result["id"])["status"],"uploaded")
    def test_immutable_conflict(self):
        self.enable()
        backup=self.manager.create_backup("java")
        local=Path(backup["path"]); remote=self.remote/"HostStick/servers/java"/local.name
        original=remote.read_bytes(); local.write_bytes(b"changed")
        retry=self.manager.upload_backup("java",backup["id"])
        self.assertEqual(retry["status"],"failed")
        self.assertEqual(remote.read_bytes(),original)
        self.assertEqual(local.read_bytes(),b"changed")
    def test_bedrock_scheduled_and_skip_running(self):
        self.enable()
        bedrock=BedrockManager(self.root,self.cloud)
        bedrock.save("bedrock",{},create=True)
        world=bedrock.directory("bedrock")/"worlds/A";world.mkdir(parents=True)
        (world/"level.dat").write_bytes(self.original)
        fake=SimpleNamespace(bedrock=bedrock,controller=None)
        with patch("core.scheduler.SCHEDULE_FILE",self.root/"test-schedule.json"):
            scheduler=Scheduler(fake)
        targets=scheduler._targets({"action":"bedrock-backup","scope":"all"})
        self.assertEqual([x.name for x in targets],["bedrock"])
        result=scheduler._run_one({"action":"bedrock-backup"},"bedrock")
        self.assertTrue(result["ok"])
        self.assertIn("Cloud upload complete",result["message"])
        found=list((self.remote/"HostStick/bedrock/bedrock").glob("*.zip"))
        self.assertEqual(len(found),1)
        with zipfile.ZipFile(found[0]) as z: self.assertEqual(z.read("worlds/A/level.dat"),self.original)
        with patch.object(bedrock,"running",return_value=True):
            result=scheduler._run_one({"action":"bedrock-backup"},"bedrock")
        self.assertFalse(result["ok"])
        self.assertEqual(len(list((self.remote/"HostStick/bedrock/bedrock").glob("*.zip"))),1)

if __name__=="__main__":unittest.main()
