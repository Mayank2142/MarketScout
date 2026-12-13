"""Explicitly invoked offline integration harness. Never collected in the normal suite."""
import os

from scripts.check_shared_pilot import _serve, exercise


def test_proxy_backend():
    _serve()


def test_pilot():
    exercise(os.environ["SCOUT_PILOT_DIR"], os.environ["SCOUT_PILOT_CADDY"],
             os.environ["SCOUT_PILOT_OUTPUT"], int(os.environ["SCOUT_PILOT_PORT"]))
