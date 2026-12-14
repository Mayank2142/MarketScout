"""Interactive operator utility for the EC2 service. No key in arguments or output."""
import argparse
import hashlib
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from getpass import getpass
from pathlib import Path

DIRECTORY = Path("/etc/marketscout")
TARGET = DIRECTORY / "openai.env"


def prepare(action, key="", *, approved_until=None):
    if action == "disable":
        return b"# OpenAI disabled\n"
    if not re.fullmatch(r"sk-[A-Za-z0-9_.-]{16,512}", key):
        raise ValueError("Expected an OpenAI API key.")
    lines = [f"OPENAI_API_KEY={key}", "OPENAI_MODEL=gpt-4.1-mini"]
    if action == "enable":
        now = datetime.now(UTC)
        if not approved_until or not now < approved_until <= now + timedelta(days=30):
            raise ValueError("Approval must expire within 30 days.")
        lines.extend(["SCOUT_ADZUNA_OPENAI_TRANSFER=1",
                      "SCOUT_OPENAI_FREE_KEY_SHA256=" + hashlib.sha256(key.encode()).hexdigest(),
                      "SCOUT_OPENAI_FREE_UNTIL=" + approved_until.isoformat()])
    return ("\n".join(lines) + "\n").encode("ascii")


def install(content):
    with tempfile.NamedTemporaryFile(dir=DIRECTORY, delete=False) as handle:
        handle.write(content)
    temp = Path(handle.name)
    try:
        temp.chmod(0o600)
        temp.replace(TARGET)
    finally:
        temp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["stage", "enable", "disable"])
    args = parser.parse_args()
    if not sys.stdin.isatty() or not hasattr(os, "geteuid") or os.geteuid() != 0 or not DIRECTORY.is_dir():
        sys.exit("Run interactively with sudo on the MarketScout host.")
    key, until = "", None
    if args.action == "stage":
        key = getpass("OpenAI API key (hidden, remains disabled): ").strip()
    elif args.action == "enable":
        if not TARGET.exists():
            sys.exit("Stage a key first.")
        key = next((line.partition("=")[2] for line in TARGET.read_text().splitlines()
                    if line.startswith("OPENAI_API_KEY=")), "")
        if not key:
            sys.exit("Stage a key first.")
        print("This command cannot check billing. Do not proceed with prepaid or metered billing.")
        print("Verify this key's project has usable free access, no paid liability, and no auto-recharge.")
        print("Confirm permission to send job snippets to OpenAI and leave billing disabled.")
        if input("Type VERIFIED FREE AND AUTHORIZED to attest: ") != "VERIFIED FREE AND AUTHORIZED":
            sys.exit("No changes made.")
        until = datetime.strptime(input("Approval expiry (UTC, YYYY-MM-DD, within 30 days): "),
                                  "%Y-%m-%d").replace(tzinfo=UTC)
    content = prepare(args.action, key, approved_until=until)
    if input("Type APPLY to update the private file and restart the idle app: ") != "APPLY":
        sys.exit("No changes made.")
    install(content)
    subprocess.run(["systemctl", "restart", "marketscout"], check=True)
    print("Updated. Check readiness and Settings. No provider test was dispatched.")


if __name__ == "__main__":
    main()
