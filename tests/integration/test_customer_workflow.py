"""The customer workflow end to end, in the fast suite: one invoice reviewed and exported, a
client's batch with an unreadable file, review to the truth, a re-sent duplicate, the approved
and accounting CSV exports, then a restart on the same data that must change nothing.

The workflow itself is scripts/customer_workflow.py, which release checks run against a real
server process; here it runs on the in-process app (thread isolation) with the conftest
settings, and "restart" closes the app and builds a new one on the same data directory and
database. It uses the fictional invoices in tests/fixtures/acceptance and corrects whatever
differs from their truth.json, so an extractor that flags more values for checking does not
break it.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from tests.conftest import make_client

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "customer_workflow.py"


def load_workflow():
    spec = importlib.util.spec_from_file_location("customer_workflow", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_customer_workflow_survives_a_restart(settings):
    workflow = load_workflow()
    apps = [make_client(settings).__enter__()]

    def restart():
        apps[-1].__exit__(None, None, None)  # stops the worker and shuts the app down
        app = make_client(settings).__enter__()  # a new app on the same data dir and database
        apps.append(app)
        return app

    try:
        wf = workflow.Workflow(apps[0], restart=restart, files=6, strict=True)
        assert wf.run(), wf.summary()
    finally:
        apps[-1].__exit__(None, None, None)
    assert len(apps) == 2, "the restart step did not run"
    assert all(ok for _, ok, _ in wf.results) and len(wf.results) > 30, wf.summary()
