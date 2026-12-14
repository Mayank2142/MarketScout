"""Stage public static assets outside Git. No Wrangler credentials or automatic deployment."""

import argparse
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit


def package(args):
    root = Path(__file__).resolve().parents[2]
    origin = urlsplit(args.api)
    if (origin.scheme != "https" or args.api != f"https://{origin.netloc}"
            or not re.fullmatch(r"[a-z0-9.-]+(:[0-9]+)?", origin.netloc)):
        raise ValueError("Specify one HTTPS API origin")
    if not re.fullmatch("[a-z0-9-]+", args.name):
        raise ValueError("Invalid site name")
    dist = root / "frontend/dist"
    if not any(args.api.encode() in f.read_bytes() for f in dist.glob("assets/*.js")):
        raise ValueError("Build the frontend with VITE_SCOUT_API_ORIGIN first")
    frame = "'self'"
    config = None
    if args.firebase:
        raw = json.loads(args.firebase.read_text(encoding="utf-8-sig"))
        config = {k: raw[k] for k in ("projectId", "apiKey", "authDomain", "appId")}
        project = config["projectId"]
        if (not re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", project)
                or config["authDomain"] != project + ".firebaseapp.com"
                or not any(project.encode() in f.read_bytes() for f in dist.glob("assets/*.js"))):
            raise ValueError("Firebase project must match the build")
        frame += " https://" + config["authDomain"]
    # Only a new staging directory is permitted. Keep the input web config outside Git.
    out = root / "output" / ("publish-" + args.name)
    out.mkdir(parents=True, exist_ok=False)
    site = out / "site"
    for path in dist.rglob("*"):
        if not path.is_file():
            continue
        if path.is_symlink() or path.suffix not in {".html", ".css", ".js", ".woff2", ".woff",
                                                    ".svg", ".webp", ".png", ".jpg", ".glb"}:
            raise ValueError(f"Unexpected public file {path.name}")
        dest = site / path.relative_to(dist)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    if config:
        init = site / "__/firebase/init.json"
        init.parent.mkdir(parents=True)
        init.write_text(json.dumps(config), encoding="utf-8")
    headers = """/*
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: no-referrer
  Cross-Origin-Opener-Policy: same-origin-allow-popups
  Permissions-Policy: camera=(), microphone=(), geolocation=()
  Content-Security-Policy: default-src 'self'; script-src 'self' https://apis.google.com; connect-src 'self' API_ORIGIN https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; frame-src FRAME_ORIGINS; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'
  Cache-Control: no-cache
/assets/*
  Cache-Control: public, max-age=31536000, immutable"""
    (site / "_headers").write_text(
        headers.replace("API_ORIGIN", args.api).replace("FRAME_ORIGINS", frame) + "\n",
        encoding="utf-8",
    )
    wrangler = {
        "name": args.name, "compatibility_date": "2026-11-01",
        "workers_dev": True, "preview_urls": False, "observability": {"enabled": False},
        "assets": {"directory": "./site", "not_found_handling": "single-page-application"},
    }
    (out / "wrangler.json").write_text(json.dumps(wrangler, indent=2), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--name", required=True)
    parser.add_argument("--api", required=True)
    parser.add_argument("--firebase", type=Path)
    package(parser.parse_args())
