"""Prepare random reviewer keys locally. Provision only their digests in D1."""
import argparse
import hashlib
import os
import re
import secrets
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("accounts", nargs="+")
args = parser.parse_args()
if len(set(args.accounts)) != len(args.accounts) or not all(
    re.fullmatch("[a-z][a-z0-9_-]{2,39}", account) for account in args.accounts
):
    parser.error("Use unique lowercase account names, 3 to 40 characters.")
args.folder.mkdir(mode=0o700, parents=True, exist_ok=False)
sql = []
for name in args.accounts:
    key = secrets.token_urlsafe(32)
    digest = hashlib.sha256(key.encode()).hexdigest()
    stamp = secrets.token_hex(16)
    with os.fdopen(os.open(args.folder / f"{name}.txt", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
        out.write(key)
    sql.append(f"INSERT INTO accounts(account,stamp,keyhash) VALUES('{name}','{stamp}','{digest}');")
(args.folder / "provision.sql").write_text("\n".join(sql), encoding="utf8")
