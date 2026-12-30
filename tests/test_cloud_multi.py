"""Integration with real restic/rclone; two independent local-alias repositories."""
import json, os, random, shutil, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from core import backups
from core.cloud_backups import CloudBackupManager, password_path

RESTIC=os.environ.get("HOSTSTICK_RESTIC_TEST") or shutil.which("restic")
@unittest.skipUnless(RESTIC and shutil.which("rclone"),"requires actual restic and rclone")
class MultiCloudTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.base=Path(self.temp.name)
        self.root=self.base/"hoststick";self.root.mkdir()
        self.secrets=self.base/"secrets";self.secrets.mkdir(mode=0o700)
        self.remotes={name:self.base/name for name in ("drive","onedrive","localdisk")}
        for remote in self.remotes.values(): remote.mkdir()
        self.cfg=self.base/"rclone.conf";self.cfg.write_text("".join(f"[{name}]\ntype = alias\nremote = {path}\n" for name,path in self.remotes.items()))
        self.env=patch.dict(os.environ,{"RCLONE_CONFIG":str(self.cfg)});self.env.start()
        self.cloud=CloudBackupManager(self.root,restic_executable=RESTIC,password_root=self.secrets)
        self.srvs=self.root/"servers";self.srvs.mkdir()
        self.local=self.root/"backups";self.local.mkdir()
        self.patches=[patch.object(backups,"SERVERS_DIR",self.srvs),patch.object(backups,"backups_root",lambda:self.local)]
        for p in self.patches:p.start()
        self.world=self.srvs/"java";self.world.mkdir()
        self.unchanged=random.Random(42).randbytes(6*1024*1024)
        (self.world/"region.mca").write_bytes(self.unchanged)
        (self.world/"level.dat").write_bytes(b"first world")
        server=SimpleNamespace(directory=str(self.world),server_type="minecraft",version="fixture")
        self.manager=backups.BackupManager(SimpleNamespace(load_server=lambda n:server),
                     SimpleNamespace(status=lambda n:{"state":"STOPPED"}),cloud=self.cloud)
    def tearDown(self):
        for p in self.patches:p.stop()
        self.env.stop();self.temp.cleanup()
    def target(self,name,mode="restic"):
        return {"id":name,"label":name,"remote":name,"folder":"HostStick","mode":mode,"enabled":True}
    def password(self,name,value="this-is-only-the-fixture-password"):
        path=password_path(name,self.root,self.secrets)
        path.write_text(value+"\n");path.chmod(0o600)
    def size(self,name):
        return sum(p.stat().st_size for p in self.remotes[name].rglob("*") if p.is_file())
    def test_multi_dedup_restore_retry_and_failure(self):
        self.password("drive");self.password("onedrive")
        self.cloud.configure({"enabled":True,"targets":[self.target("drive"),self.target("onedrive")]})
        for name in ("drive","onedrive"):
            self.assertTrue(self.cloud.initialize(name)["success"])
            self.assertTrue(self.cloud.test_connection(name)["success"])
        # Refuse reinitialization of an existing repository.
        with self.assertRaises(RuntimeError): self.cloud.initialize("drive")
        before={n:self.size(n) for n in ("drive","onedrive")}
        first=self.manager.create_backup("java")
        self.assertEqual(first["cloud"]["status"],"uploaded",first)
        first_packed={x["id"]:x["data_added_packed"] for x in first["cloud"]["targets"]}
        after_first={n:self.size(n) for n in before}
        old_ids={x["id"]:x["snapshot_id"] for x in first["cloud"]["targets"]}
        (self.world/"level.dat").write_bytes(b"second world - small modification")
        second=self.manager.create_backup("java")
        self.assertEqual(second["cloud"]["status"],"uploaded",second)
        second_packed={x["id"]:x["data_added_packed"] for x in second["cloud"]["targets"]}
        after_second={n:self.size(n) for n in before}
        for n in before:
            self.assertLess(second_packed[n],first_packed[n]//10)
            self.assertLess(after_second[n]-after_first[n],(after_first[n]-before[n])//10)
            self.assertEqual(len(self.cloud.list_snapshots(n)["snapshots"]),2)
        print("PACKED first/second (bytes):",first_packed,second_packed)
        print("REPOSITORY GROWTH first/second (bytes):",{n:(after_first[n]-before[n],after_second[n]-after_first[n]) for n in before})
        # Same backup retry produces no extra logical snapshots.
        retry=self.manager.upload_backup("java",second["id"])
        self.assertEqual(retry["status"],"uploaded")
        self.assertTrue(all(x["data_added_packed"]==0 for x in retry["targets"]))
        self.assertEqual(len(self.cloud.list_snapshots("drive")["snapshots"]),2)
        # Reconstruct a fresh local ZIP from EACH independent repository.
        for n in before:
            recovered=self.cloud.recover(n,old_ids[n],lambda k,s:self.local/s)
            self.assertTrue(recovered["success"],recovered)
            new=self.local/"java"/recovered["file"]
            with zipfile.ZipFile(new) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(z.read("region.mca"),self.unchanged)
                self.assertEqual(z.read("level.dat"),b"first world")
            self.assertEqual((self.world/"level.dat").read_bytes(),b"second world - small modification")
        # Simulate unavailable/incorrect local password for first destination.
        self.cloud.configure({"targets":[self.target("onedrive"),self.target("drive")]})
        self.password("onedrive","incorrect-password-fixture")
        (self.world/"level.dat").write_bytes(b"third world")
        third=self.manager.create_backup("java")
        self.assertEqual(third["cloud"]["status"],"partial",third)
        self.assertEqual([x["status"] for x in third["cloud"]["targets"]],["failed","uploaded"])
        self.assertTrue(Path(third["path"]).is_file())
        self.assertEqual(len(self.cloud.list_snapshots("drive")["snapshots"]),3)
        self.password("onedrive")
        self.assertEqual(len(self.cloud.list_snapshots("onedrive")["snapshots"]),2)
        retry=self.manager.upload_backup("java",third["id"])
        self.assertEqual(retry["status"],"uploaded")
        self.assertEqual(len(self.cloud.list_snapshots("onedrive")["snapshots"]),3)
        self.assertEqual(len(self.cloud.list_snapshots("drive")["snapshots"]),3)
        self.assertFalse(any(self.local.rglob(".hoststick-restic-stage-*")))
        self.assertNotIn("fixture-password",self.cloud.settings_path.read_text())
        self.assertNotIn("fixture-password",json.dumps(self.cloud.snapshot()))
    def test_mixed_zip_and_restic_and_migration(self):
        self.cloud.settings_path.parent.mkdir(exist_ok=True)
        self.cloud.settings_path.write_text(json.dumps({"enabled":True,"remote":"localdisk","folder":"OldHostStick","compression":"compact"}))
        cfg=self.cloud.settings()
        self.assertEqual(cfg["targets"][0]["mode"],"zip")
        self.assertEqual(cfg["targets"][0]["folder"],"OldHostStick")
        self.password("drive")
        self.cloud.configure({"targets":[cfg["targets"][0],self.target("drive")]})
        self.cloud.initialize("drive")
        backup=self.manager.create_backup("java")
        self.assertEqual(backup["cloud"]["status"],"uploaded")
        zipped=self.remotes["localdisk"]/"OldHostStick"/"servers"/"java"/Path(backup["path"]).name
        self.assertEqual(zipped.read_bytes(),Path(backup["path"]).read_bytes())
        self.manager.delete_backup("java",backup["id"])
        self.assertTrue(zipped.is_file())
        self.assertEqual(len(self.cloud.list_snapshots("drive")["snapshots"]),1)
    def test_validate_targets_and_secret_storage(self):
        a=self.target("drive")
        with self.assertRaises(ValueError):self.cloud.configure({"enabled":True,"targets":[a,{**a,"id":"duplicate"}]})
        with self.assertRaises(ValueError):self.cloud.configure({"targets":[{**a,"password":"never-accept"}]})
        with self.assertRaises(ValueError):password_path("drive",self.root,self.root/"secrets")
        with self.assertRaises(ValueError):self.cloud.configure({"targets":[{**a,"folder":"../../escape"}]})
        self.cloud.configure({"enabled":True,"targets":[a]})
        with self.assertRaises(RuntimeError):self.cloud.initialize("drive")
        result=self.manager.create_backup("java")
        self.assertEqual(result["cloud"]["status"],"failed")
        self.assertTrue(Path(result["path"]).is_file())
        self.assertFalse((self.remotes["drive"]/"HostStick").exists())
    def test_bedrock_restore(self):
        from core.bedrock import BedrockManager
        self.password("drive")
        self.cloud.configure({"enabled":True,"targets":[self.target("drive")]})
        self.cloud.initialize("drive")
        b=BedrockManager(self.root,self.cloud);b.save("bds",{},create=True)
        w=b.directory("bds")/"worlds/A";w.mkdir(parents=True)
        (w/"level.dat").write_bytes(b"bedrock-world")
        r=b.backup("bds")
        self.assertEqual(r["cloud"]["status"],"uploaded")
        sid=r["cloud"]["targets"][0]["snapshot_id"]
        recovered=self.cloud.recover("drive",sid,lambda k,s:b.directory(s)/"backups")
        with zipfile.ZipFile(b.directory("bds")/"backups"/recovered["file"]) as z:
            self.assertEqual(z.read("worlds/A/level.dat"),b"bedrock-world")
        self.assertEqual((w/"level.dat").read_bytes(),b"bedrock-world")

if __name__=="__main__":unittest.main()
