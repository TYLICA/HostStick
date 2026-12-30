#!/usr/bin/env python3

import json
import shutil
import tempfile
import time
import zipfile
import uuid
from contextlib import nullcontext
from pathlib import Path

try:
    from .storage import backups_root
except ImportError:  # pragma: no cover
    from storage import backups_root

ROOT = Path(__file__).resolve().parent.parent
BACKUPS_DIR = ROOT / "backups"
SERVERS_DIR = ROOT / "servers"


class BackupManager:
    FORMAT_VERSION = 1

    def __init__(self, server_manager, controller=None, cloud=None):
        self.server_manager = server_manager
        self.controller = controller
        self.cloud = cloud
        backups_root().mkdir(parents=True, exist_ok=True)

    def _server(self, name):
        return self.server_manager.load_server(name)

    def _server_root(self, name):
        root = Path(self._server(name).directory).resolve()
        try:
            root.relative_to(SERVERS_DIR.resolve())
        except ValueError as error:
            raise RuntimeError("Server directory is outside HostStick server storage.") from error
        return root

    def _backup_dir(self, name):
        directory = (backups_root() / name).resolve()
        try:
            directory.relative_to(backups_root().resolve())
        except ValueError as error:
            raise RuntimeError("Invalid backup directory.") from error
        directory.mkdir(parents=True, exist_ok=True)
        return directory

    def _backup_path(self, name, backup_id):
        backup_id = str(backup_id)
        if not backup_id or backup_id in {".", ".."} or "/" in backup_id or "\\" in backup_id:
            raise ValueError("Invalid backup identifier.")
        if not backup_id.endswith(".zip"):
            backup_id += ".zip"
        directory = self._backup_dir(name)
        path = (directory / backup_id).resolve()
        try:
            path.relative_to(directory.resolve())
        except ValueError as error:
            raise ValueError("Invalid backup path.") from error
        return path

    def _metadata_path(self, archive):
        return archive.with_suffix(".json")

    def _timestamp_id(self):
        return time.strftime("%Y%m%d-%H%M%S", time.localtime()) + f"-{int(time.time() * 1000) % 1000:03d}-" + uuid.uuid4().hex[:8]

    def list_backups(self, name=None):
        directories = [self._backup_dir(name)] if name is not None else [p for p in backups_root().iterdir() if p.is_dir()]
        results = []
        for directory in directories:
            for archive in directory.glob("*.zip"):
                metadata = {}
                metadata_file = self._metadata_path(archive)
                if metadata_file.exists():
                    try:
                        metadata = json.loads(metadata_file.read_text(encoding="utf-8"))
                    except Exception:
                        pass
                stat = archive.stat()
                results.append({
                    "id": archive.stem,
                    "name": metadata.get("name", archive.stem),
                    "server": metadata.get("server", directory.name),
                    "file": archive.name,
                    "path": str(archive),
                    "size_bytes": stat.st_size,
                    "created_at": metadata.get("created_at", stat.st_mtime),
                    "format_version": metadata.get("format_version", self.FORMAT_VERSION),
                    "file_count": metadata.get("file_count"),
                    "description": metadata.get("description", ""),
                    "confirmed_stopped": metadata.get("confirmed_stopped", False),
                    "cloud": self.cloud.last_result("servers", directory.name, archive.name) if self.cloud else {"status": "not_uploaded"},
                })
        results.sort(key=lambda item: item["created_at"], reverse=True)
        return results

    def create_backup(self, name, description="", stop_running=False):
        guard = getattr(self.controller, "backup_guard", lambda _: nullcontext())
        with guard(name):
            result = self._create_local_backup(name, description, stop_running)
        # Release the guard before the upload. A scheduled or manual game
        # start no longer waits for cloud traffic after ZIP finalization.
        archive = Path(result["path"])
        try:
            if self.cloud and self.cloud.settings()["enabled"] and not result["confirmed_stopped"]:
                result["cloud"] = self.cloud.record_deferred("servers", name, archive)
            else:
                result["cloud"] = self.cloud.upload("servers", name, archive) if self.cloud else {"status": "disabled"}
        except (RuntimeError, OSError, ValueError):
            result["cloud"] = {"status": "failed", "message": "Cloud upload was not confirmed. The local backup was kept."}
        return result

    def _create_local_backup(self, name, description="", stop_running=False):
        server = self._server(name)
        root = self._server_root(name)
        if not root.exists():
            raise FileNotFoundError(f"Server directory does not exist: {root}")

        # Cloud only publishes snapshots whose server is confirmed stopped.
        # Existing manual/scheduled live local backups remain available, but
        # are not advertised or uploaded as consistent cloud snapshots.
        state = "UNKNOWN"
        if self.controller is not None:
            try: state = self.controller.status(name)["state"]
            except Exception: pass
        running = state == "RUNNING"
        if running and stop_running:
            self.controller.stop(name)
            state = self.controller.status(name)["state"]
            running = state == "RUNNING"
        elif running and server.server_type == "minecraft":
            try: self.controller.management_save(name)
            except Exception: pass
        confirmed_stopped = state == "STOPPED"

        backup_id = self._timestamp_id()
        directory = self._backup_dir(name)
        archive = directory / f"{backup_id}.zip"
        metadata_file = self._metadata_path(archive)
        created_at = time.time()
        file_count = 0

        temporary_archive = archive.with_suffix(".tmp")
        options = self.cloud.zip_options() if self.cloud else {"compression": zipfile.ZIP_DEFLATED, "compresslevel": 9, "allowZip64": True}
        try:
            with zipfile.ZipFile(temporary_archive, "w", **options) as zf:
                for path in root.rglob("*"):
                    if path.is_symlink() or path.is_dir():
                        continue
                    zf.write(path, arcname=path.relative_to(root).as_posix())
                    file_count += 1
                zf.writestr("hoststick-backup.json", json.dumps({
                    "format_version": self.FORMAT_VERSION,
                    "server": name,
                    "server_type": server.server_type,
                    "version": server.version,
                    "created_at": created_at,
                    "file_count": file_count,
                    "description": str(description or ""),
                }, indent=2))

            temporary_archive.replace(archive)
            if confirmed_stopped:
                try: confirmed_stopped = self.controller.status(name)["state"] == "STOPPED"
                except Exception: confirmed_stopped = False
            metadata = {
                "format_version": self.FORMAT_VERSION,
                "id": backup_id,
                "name": backup_id,
                "server": name,
                "server_type": server.server_type,
                "version": server.version,
                "created_at": created_at,
                "description": str(description or ""),
                "file_count": file_count,
                "archive": archive.name,
                "confirmed_stopped": confirmed_stopped,
            }
            metadata_file.write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")
        except Exception:
            for path in (temporary_archive, archive, metadata_file):
                try:
                    path.unlink()
                except OSError:
                    pass
            raise

        return {**metadata, "size_bytes": archive.stat().st_size, "path": str(archive)}

    def upload_backup(self, name, backup_id):
        if not self.cloud:
            raise ValueError("Cloud backups are unavailable.")
        archive = self._backup_path(name, backup_id)
        try:
            metadata = json.loads(self._metadata_path(archive).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            metadata = {}
        if not metadata.get("confirmed_stopped", False):
            raise ValueError("This backup was not verified as a stopped-server snapshot. Create a new backup with the server stopped.")
        return self.cloud.upload("servers", name, archive, manual=True)

    def _validate_member(self, member):
        name = member.filename.replace("\\", "/")
        if not name or name.startswith("/"):
            raise ValueError("Backup contains an invalid absolute path.")
        parts = Path(name).parts
        if any(part in {"", ".", ".."} for part in parts) or ":" in parts[0]:
            raise ValueError("Backup contains an unsafe path.")
        return name

    def restore_backup(self, name, backup_id):
        if self.controller is not None:
            state = self.controller.status(name)["state"]
            if state in {"RUNNING", "STARTING", "STOPPING"}:
                raise RuntimeError("Server must be stopped before a backup can be restored.")

        archive = self._backup_path(name, backup_id)
        if not archive.exists():
            raise FileNotFoundError(f"Backup '{backup_id}' was not found.")
        root = self._server_root(name)
        staging = Path(tempfile.mkdtemp(prefix=f".{root.name}-restore-", dir=str(root.parent)))
        old_dir = root.parent / f".{root.name}-pre-restore-{int(time.time())}"

        try:
            with zipfile.ZipFile(archive, "r") as zf:
                members = []
                for member in zf.infolist():
                    relative = self._validate_member(member)
                    if relative != "hoststick-backup.json":
                        members.append((member, relative))
                for member, relative in members:
                    target = (staging / relative).resolve()
                    try:
                        target.relative_to(staging.resolve())
                    except ValueError as error:
                        raise ValueError("Backup contains an unsafe extraction path.") from error
                    if member.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with zf.open(member, "r") as src, target.open("wb") as dst:
                            shutil.copyfileobj(src, dst, 1024 * 1024)

            if root.exists():
                root.rename(old_dir)
            staging.rename(root)
            if old_dir.exists():
                shutil.rmtree(old_dir)
        except Exception:
            shutil.rmtree(staging, ignore_errors=True)
            if old_dir.exists() and not root.exists():
                old_dir.rename(root)
            raise

        return {"success": True, "server": name, "backup_id": backup_id, "restored": True}

    def delete_backup(self, name, backup_id):
        archive = self._backup_path(name, backup_id)
        metadata = self._metadata_path(archive)
        if not archive.exists():
            raise FileNotFoundError(f"Backup '{backup_id}' was not found.")
        archive.unlink()
        try:
            metadata.unlink()
        except FileNotFoundError:
            pass
        return {"success": True, "server": name, "backup_id": backup_id, "deleted": True}
