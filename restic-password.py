#!/usr/bin/env python3
"""Set a local restic password; never sends it to the HostStick web panel."""
import argparse
import getpass
import os
import sys
from core.cloud_backups import password_path

p=argparse.ArgumentParser(description="Store a restic repository password in this OS user's private HostStick folder, outside the stick.")
p.add_argument("destination_id")
p.add_argument("--replace",action="store_true",help="Replace stored password only; this does NOT change the remote repository key.")
args=p.parse_args()
if not sys.stdin.isatty(): p.error('Run interactively in a local terminal; password input must not be echoed.')
try:
    path=password_path(args.destination_id)
    if path.exists() and not args.replace:
        raise ValueError("Password already stored. --replace only replaces the local credential, not the repository password.")
    password=getpass.getpass("Restic repository password: ")
    repeat=getpass.getpass("Repeat password: ")
    if password!=repeat or not password or "\n" in password or "\r" in password:
        raise ValueError("Passwords must match and be nonempty.")
    if len(password)<12:
        raise ValueError("Use a strong passphrase of at least 12 characters.")
    path.parent.mkdir(parents=True,exist_ok=True)
    if os.name!="nt":path.parent.chmod(0o700)
    # Exclusive initial creation; replace only when explicitly selected.
    flags=os.O_WRONLY|os.O_CREAT|(os.O_TRUNC if args.replace else os.O_EXCL)
    if hasattr(os,"O_NOFOLLOW"):flags|=os.O_NOFOLLOW
    fd=os.open(path,flags,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f:f.write(password+"\n")
    if os.name!="nt":path.chmod(0o600)
    print("Repository password saved for this OS user, outside HostStick. Keep an independent copy of the exact password in your password manager.")
except (ValueError,OSError) as e:
    p.error(str(e))
