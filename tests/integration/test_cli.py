"""Integration tests: command line in CI mode."""

import json

from conftest import SAMPLES
from typer.testing import CliRunner

from aiqa import cli


def test_cli_run_auto_reports_gate1_failure(ws, monkeypatch):
    monkeypatch.setattr(cli, "ws", lambda: ws)
    r = CliRunner().invoke(cli.app, ["run", str(SAMPLES / "banking_requirements_v1.pdf"), "--auto"])
    assert r.exit_code == 2, r.output  # 'Session timeout' fails Gate 1 and CI never overrides
    start = r.output.index('{\n "run_id"')
    out = json.loads(r.output[start : r.output.index("\n}", start) + 2])
    assert out["gate1_failed"] and out["cases"] > 0


def test_cli_without_auto_waits_for_person(ws, monkeypatch):
    monkeypatch.setattr(cli, "ws", lambda: ws)
    assert CliRunner().invoke(cli.app, ["run", str(SAMPLES / "banking_requirements_v1.pdf")]).exit_code == 4


def test_cli_search_and_runs(ws, monkeypatch):
    monkeypatch.setattr(cli, "ws", lambda: ws)
    CliRunner().invoke(cli.app, ["run", str(SAMPLES / "banking_requirements_v1.pdf"), "--auto"])
    r = CliRunner().invoke(cli.app, ["search", "Tageslimit"])
    assert "Überweisungslimit" in r.output
    assert "v1" in CliRunner().invoke(cli.app, ["runs"]).output
