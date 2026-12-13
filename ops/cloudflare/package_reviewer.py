"""Stage only the approved static assets, Worker and D1 binding in an empty folder."""
import argparse
import json
import shutil
from pathlib import Path
from uuid import UUID

root = Path(__file__).resolve().parents[2]
parser = argparse.ArgumentParser()
parser.add_argument("database", type=UUID)
parser.add_argument("name")
args = parser.parse_args()
if not args.name.isalnum():
    parser.error("Use an alphanumeric staging folder name.")
stage = root / "tmp" / args.name
dist = root / "tmp/reviewer-dist"
public = stage / "public"
public.mkdir(parents=True, exist_ok=False)
for name in ("schema.sql", "worker.mjs"):
    shutil.copyfile(root / "ops/cloudflare" / name, stage / name)
shutil.copyfile(root / "ops/cloudflare/headers.txt", public / "_headers")
shutil.copyfile(dist / "reviewer.html", public / "index.html")
shutil.copyfile(root / "frontend/public/scout.svg", public / "scout.svg")
(public / "assets").mkdir()
for asset in (dist / "assets").iterdir():
    if asset.suffix not in {".woff2", ".js", ".css"} or not asset.is_file() or asset.is_symlink():
        raise ValueError("Unexpected asset in reviewer build")
    shutil.copyfile(asset, public / "assets" / asset.name)
(public / "labels").mkdir()
for name in ("index.html", "review.css", "review.js"):
    shutil.copyfile(root / "review-form" / name, public / "labels" / name)
config = json.loads((root / "ops/cloudflare/wrangler.template.json").read_bytes())
config["d1_databases"][0]["database_id"] = str(args.database)
(stage / "wrangler.json").write_text(json.dumps(config, indent=2), encoding="utf8")
print(stage / "wrangler.json")
