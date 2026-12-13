"""Exercise a local Caddy/Uvicorn pilot with synthetic team traffic and SQLite restore."""

import argparse
import json
import os
import sqlite3
import ssl
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from statistics import median, quantiles
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import httpx

from scout.shared import SESSION_COOKIE, Accounts, SharedConfig

ROOT = Path(__file__).resolve().parents[1]
USERS = 5
BURSTS = 4
API = "/api/v1"
CLEAR = "Data Analyst, Austin, Texas"


def _serve() -> None:
    import uvicorn

    from scout import web_runtime
    from scout.api import create_app
    from scout.config import Limits
    from scout.fixtures import FixtureJobs, fixture_review
    from scout.graph import fixture_intake
    from scout.runtime import Runtime, open_runtime
    from scout.search import SearchAdapters, fixture_select
    from scout.service import RunService

    class SyntheticJobs(FixtureJobs):
        name = "Pilot synthetic provider"

        def fetch_page(self, query, page):
            sleep(0.65)
            return super().fetch_page(query, page)

    def pilot_runtime(directory, *, live, reserve_outbound=None, **options):
        if not live:
            return open_runtime(directory, live=False, **options)
        service = RunService(
            directory, fixture_intake, countries=SyntheticJobs.countries, model_version="pilot-synthetic",
            limits=Limits(target=6), paid_intake=True,
            search_adapters=SearchAdapters(fixture_select, SyntheticJobs()), analysis_adapter=fixture_review,
            reserve_outbound=reserve_outbound,
        )
        resources = ExitStack()
        resources.callback(service.close)
        return Runtime(service, resources)

    web_runtime.open_runtime = pilot_runtime
    uvicorn.run(
        create_app(shared=SharedConfig.from_env()), host="127.0.0.1", port=int(os.environ["SCOUT_HTTP_PORT"]),
        proxy_headers=True, forwarded_allow_ips="127.0.0.1", log_level="warning",
    )


@contextmanager
def _process(argv, env, log: Path):
    with log.open("w", encoding="utf-8") as output:
        process = subprocess.Popen(
            argv, env=env, cwd=ROOT, stdout=output, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def _wait_for(check, limit=75):
    start = monotonic()
    while monotonic() - start < limit:
        try:
            if result := check():
                return result
        except (httpx.TransportError, FileNotFoundError):
            pass
        sleep(0.04)
    raise RuntimeError("The pilot timed out waiting for its service or run.")


def _phase(path, env, caddy, config, origin, authority):
    @contextmanager
    def running():
        backend = [sys.executable, str(Path(__file__).resolve()), "--serve"]
        proxy = [str(caddy), "run", "--config", str(config), "--adapter", "caddyfile"]
        with _process(backend, env, path / "uvicorn.log"), _process(proxy, env, path / "caddy.log"):
            _wait_for(authority.is_file)
            verify = ssl.create_default_context(cafile=str(authority))
            with httpx.Client(base_url=origin, verify=verify, timeout=8, trust_env=False) as client:
                _wait_for(lambda: client.get(API + "/session").status_code == 200)
            yield verify
    return running()


def _accept(client, source, request, headers, **options):
    ident = str(uuid4())
    path = f"{API}/{source}/runs"
    start = monotonic()
    response = client.post(path, headers=headers, json={"run_id": ident, "request": request, **options})
    elapsed = round((monotonic() - start) * 1000, 1)
    if response.status_code != 202:
        return response.json()["error"]["code"], elapsed, None
    return path + "/" + ident, elapsed, start


def _settled(client, path):
    def poll():
        response = client.get(path)
        response.raise_for_status()
        view = response.json()
        return view["run"] if not view["activity"]["active"] else None
    return _wait_for(poll)


def _distribution(values):
    return {
        "count": len(values), "median": round(median(values), 1),
        "p95": round(quantiles(values, n=20, method="inclusive")[-1], 1) if len(values) > 1 else values[0],
    }


def _exercise(origin, verify, accounts, upstream_port, quota):
    headers = {"Origin": origin, "X-Scout-Request": "1"}
    with ExitStack() as stack:
        def client():
            return stack.enter_context(httpx.Client(base_url=origin, verify=verify, timeout=8, trust_env=False))

        anonymous = client()
        assert anonymous.get(API + "/fixture/library").status_code == 401
        assert httpx.get(f"http://127.0.0.1:{upstream_port}{API}/session", timeout=5, trust_env=False).status_code == 400
        clients = [client() for _ in range(USERS)]
        for i, web in enumerate(clients):
            key = accounts.issue_key(f"pilot-{i}")
            assert web.post(API + "/session", json={"access_key": key}, headers={
                **headers, "Origin": "https://another.invalid",
            }).status_code == 403
            response = web.post(API + "/session", headers=headers, json={"access_key": key})
            assert response.status_code == 200
            assert all(flag in response.headers["set-cookie"] for flag in ("Secure", "HttpOnly", "SameSite=strict"))

        submissions, terminal_ms = [], []
        results = Counter()
        with ThreadPoolExecutor(max_workers=USERS) as pool:
            for _ in range(BURSTS):
                latch = Barrier(USERS)

                def submit(web, latch=latch):
                    latch.wait(timeout=5)
                    # Live source routes through the work admission and synthetic provider in this lab.
                    return _accept(web, "live", CLEAR, headers)

                for web, (target, elapsed, began) in zip(clients, pool.map(submit, clients), strict=True):
                    submissions.append(elapsed)
                    if began is None:
                        results[target] += 1
                        continue
                    view = _settled(web, target)
                    results[view["status"]] += 1
                    if view["status"] == "complete":
                        terminal_ms.append((monotonic() - began) * 1000)
                    assert clients[(clients.index(web) + 1) % USERS].get(target).status_code == 404
        expected = USERS * BURSTS
        with accounts.connect() as db:
            timings = db.execute(
                "SELECT enqueued,started,finished,jobs,model FROM dispatch WHERE source='live' ORDER BY enqueued"
            ).fetchall()
            quotas = dict(db.execute("SELECT service,sum(used) FROM workspace_provider_usage GROUP BY service"))
            admissions = dict(db.execute("SELECT category,sum(used) FROM daily_usage GROUP BY category"))
        waiting = [(start-enqueue)*1000 for enqueue, start, *_ in timings]
        queued = sum(any(prev[2] > row[0] for prev in timings[:i]) for i, row in enumerate(timings))
        throughput = {
            "accepted": len(timings), "queued_behind_another": queued,
            "rejected_by_policy": sum(results.values())-len(timings),
            "completed": results["complete"], "lost": len(timings)-sum(bool(r[2]) for r in timings),
            "duplicate_jobs_calls": sum(max(0, r[3]-1) for r in timings),
            "queue_ms": _distribution(waiting), "provider_usage": quotas, "admission_usage": admissions,
        }
        assert len(timings) == results["complete"] == expected, (results, throughput)
        assert throughput["lost"] == throughput["duplicate_jobs_calls"] == 0
        assert quotas["jobs"] == admissions["live_run"] == expected

        first = clients[0]
        assert first.post(API + "/settings/preferences", headers=headers, json={
            "preferred_currency": "GBP",
        }).status_code == 200
        report, _, began = _accept(first, "fixture", CLEAR, headers)
        assert began is not None and _settled(first, report)["status"] == "complete"
        before = first.get(report + "/export/json").content
        pause, _, began = _accept(first, "fixture", "Engineer, Texas", headers, review_search_plan=True)
        assert began is not None and _settled(first, pause)["status"] == "waiting_input"
        for _ in range(quota.jobs_calls_per_day - results["complete"]):
            assert accounts.reserve_provider_call("jobs", quota)
        jobs_exhausted, _, began = _accept(first, "live", CLEAR, headers)
        assert began is not None
        exhausted = _settled(first, jobs_exhausted)
        assert exhausted["status"] == "failed" and exhausted["search_stop_reason"] == "jobs_budget_exhausted"
        return {
            "dispatch": throughput, "synthetic_delay_ms": 650,
            "traffic": {"accounts": USERS, "bursts": BURSTS, "submissions": len(submissions), "outcomes": dict(results)},
            "submit_ms": _distribution(submissions), "time_to_brief_ms": _distribution(terminal_ms),
            "jobs_allowance_exhausted": True, "tls_certificate_verified": True, "cross_account_denied": True,
        }, first.cookies[SESSION_COOKIE], report, before, pause


def _restore(source, target):
    copied = []
    # The primary is quiesced before taking a consistent multi-database set.
    for path in sorted(source.rglob("*.db")):
        relative = path.relative_to(source)
        output = target / relative
        output.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as primary, closing(sqlite3.connect(output)) as restore:
            primary.backup(restore)
            assert restore.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        copied.append(relative.as_posix())
    return copied


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--caddy", type=Path)
    parser.add_argument("--run-dir", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--port", type=int, default=8845)
    args = parser.parse_args()
    if args.serve:
        _serve()
        return
    if not args.caddy or not args.run_dir or not args.output:
        parser.error("Specify --caddy, --run-dir and --output.")
    path = args.run_dir.resolve()
    path.mkdir(parents=True)
    primary, restored = path / "primary", path / "restored"
    caddy = args.caddy.resolve(strict=True)
    config = path / "Caddyfile"
    config.write_text(
        "{\n\tadmin off\n\tskip_install_trust\n\tauto_https disable_redirects\n}\n"
        + (ROOT / "ops/Caddyfile").read_text(encoding="utf-8"), encoding="utf-8",
    )
    origin = f"https://localhost:{args.port}"
    quota = SharedConfig(origin, jobs_calls_per_day=USERS * BURSTS + 1)
    authority = path / "caddy-data/caddy/pki/authorities/local/root.crt"
    env = {
        **os.environ, "PYTHON_DOTENV_DISABLED": "1", "GEMINI_API_KEY": "", "ADZUNA_APP_KEY": "", "ADZUNA_APP_ID": "",
        "XDG_DATA_HOME": str(path / "caddy-data"), "XDG_CONFIG_HOME": str(path / "caddy-config"),
        "SCOUT_SHARED_ORIGIN": origin, "SCOUT_PROXY_ADDRESS": origin, "SCOUT_PROXY_BIND": "127.0.0.1",
        "SCOUT_SHARED_LIVE": "1", "SCOUT_SHARED_RUNS_PER_DAY": "30", "SCOUT_SHARED_LIVE_RUNS_PER_DAY": "20",
        "SCOUT_SHARED_JOBS_CALLS_PER_DAY": str(quota.jobs_calls_per_day), "SCOUT_SHARED_MODEL_CALLS_PER_DAY": "80",
        "SCOUT_DATA_DIR": str(primary), "SCOUT_HTTP_PORT": str(args.port - 1),
    }
    accounts = Accounts(primary / "shared" / "accounts.db")
    with _phase(path, env, caddy, config, origin, authority) as verify:
        result, token, report, before, pause = _exercise(origin, verify, accounts, args.port - 1, quota)

    result["restored_databases"] = _restore(primary, restored)
    env.update(SCOUT_DATA_DIR=str(restored), SCOUT_HTTP_PORT=str(args.port + 1))
    with _phase(path, env, caddy, config, origin, authority) as verify:
        headers = {"Origin": origin, "X-Scout-Request": "1"}
        with httpx.Client(base_url=origin, verify=verify, timeout=8, trust_env=False) as client:
            client.cookies.set(SESSION_COOKIE, token)
            assert client.get(API + "/session").json()["user"] == "pilot-0"
            assert client.get(API + "/settings/preferences").json()["preferred_currency"] == "GBP"
            assert client.get(report + "/export/json").content == before
            view = _settled(client, pause)
            answers = dict(zip((item["id"] for item in view["pending_questions"]),
                               ("Mechanical engineer", "Austin, Texas"), strict=True))
            resumed = client.post(pause + "/resume", headers=headers, json={
                "interrupt_id": view["interrupt_id"], "answers": answers,
            })
            assert resumed.status_code == 202
            approval = _settled(client, pause)
            assert approval["pending_plan"]["scope"]["currency"] == "GBP"
            assert approval["progress_counts"]["jobs_calls"] == 0
            approved = client.post(pause + "/plan", headers=headers, json={
                "interrupt_id": approval["interrupt_id"], "plan": {"action": "approve"},
            })
            assert approved.status_code == 202 and _settled(client, pause)["status"] == "complete"
            exhausted, _, began = _accept(client, "live", CLEAR, headers)
            assert began is not None and _settled(client, exhausted)["search_stop_reason"] == "jobs_budget_exhausted"

    result.update(restored_export_identical=True, restored_pause_resumed=True, restored_quota_enforced=True)
    result.update(restored_preferences_verified=True, restored_plan_approved=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
