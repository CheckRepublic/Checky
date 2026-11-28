"""``checky org discover`` with a fake transport. No test here talks to the network or starts ``gh``."""

from __future__ import annotations

import json

import pytest
from typer.testing import CliRunner

from checky import discovery
from checky.cli import app
from checky.commands import fetch, org
from checky.config import load_org, org_cache_path, resolve_org
from test_org_config import config_folder, write


class FakeTransport:
    """Answers from a table. A list is paged by the ``page`` and ``per_page`` parameters."""

    name = "fake"

    def __init__(self, routes: dict):
        self.routes, self.calls = routes, []

    def get(self, path, params=None):
        params = dict(params or {})
        self.calls.append((path, params))
        answer = self.routes.get(path, fetch.Response(404, {}, {"message": "Not Found"}))
        if isinstance(answer, fetch.Response):
            return answer
        start = (params.get("page", 1) - 1) * params.get("per_page", 100)
        return fetch.Response(200, {}, answer[start:start + params.get("per_page", 100)])


def raw(name, **kw):
    return {"id": hash(name), "name": name, "full_name": f"acme-corp/{name}", "default_branch": "main",
            "archived": False, "fork": False, "language": "Java", "pushed_at": "2026-11-01T00:00:00Z",
            "private": False, "description": "not kept", "owner": {"login": "acme-corp"}, **kw}


@pytest.fixture()
def acme(tmp_path, monkeypatch):
    folder = config_folder(tmp_path, monkeypatch)
    write(folder / "orgs" / "acme.yaml", {"name": "acme", "github": "acme-corp", "discover": {"exclude": ["old"]}})
    return load_org("acme")


def read(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_discovery_pages_through_the_org_and_keeps_the_fields(acme, monkeypatch):
    monkeypatch.setattr(fetch, "PER_PAGE", 2)
    transport, lines = FakeTransport({"orgs/acme-corp/repos": [raw("web"), raw("api-gw", archived=True), raw("old"),
                                                               raw("billing", fork=True, language=None)]}), []
    assert discovery.refresh_discovery(acme, transport, lines.append) == 0
    rows = read(org_cache_path("acme"))
    # whole and unfiltered, by name: the filters of the org file apply when it is read
    assert [r["name"] for r in rows] == ["api-gw", "billing", "old", "web"]
    assert rows[1] == {"name": "billing", "full_name": "acme-corp/billing", "default_branch": "main",
                       "archived": False, "fork": True, "language": None, "pushed_at": "2026-11-01T00:00:00Z",
                       "private": False}
    assert [p["page"] for _path, p in transport.calls] == [1, 2, 3]
    assert lines == [f"acme: 4 repos of acme-corp via fake into {org_cache_path('acme')}"]
    assert [m.name for m in resolve_org(acme)] == ["web"]


def test_a_user_is_the_fallback_for_an_org_that_is_not_one(acme):
    transport = FakeTransport({"users/acme-corp/repos": [raw("tool")]})
    assert discovery.refresh_discovery(acme, transport, lambda _m: None) == 0
    assert [path for path, _p in transport.calls] == ["orgs/acme-corp/repos", "users/acme-corp/repos"]
    assert [r["name"] for r in read(org_cache_path("acme"))] == ["tool"]


def test_a_rate_limit_keeps_the_old_list(acme, monkeypatch):
    monkeypatch.setattr(fetch, "PER_PAGE", 1)
    path = org_cache_path("acme")
    path.parent.mkdir(parents=True)
    path.write_text('{"name": "kept"}\n', encoding="utf-8")

    class Limited(FakeTransport):
        def get(self, path, params=None):
            if (params or {}).get("page") == 2:
                return fetch.Response(403, {"x-ratelimit-remaining": "0"}, {"message": "API rate limit exceeded"})
            return super().get(path, params)

    lines: list[str] = []
    assert discovery.refresh_discovery(acme, Limited({"orgs/acme-corp/repos": [raw("a"), raw("b")]}), lines.append) == 1
    assert path.read_text(encoding="utf-8") == '{"name": "kept"}\n' and not list(path.parent.glob("*.tmp"))
    assert "rate limit" in lines[0] and "not changed" in lines[0]
    failed = fetch.Response(500, {}, {"message": "boom"})
    assert discovery.refresh_discovery(acme, FakeTransport({"orgs/acme-corp/repos": failed}), lines.append) == 1
    assert path.read_text(encoding="utf-8") == '{"name": "kept"}\n'


def test_the_command(acme, monkeypatch, tmp_path):
    monkeypatch.setenv("CHECKY_ENV_FILE", str(tmp_path / "no.env"))
    monkeypatch.setattr(org, "make_transport", lambda: FakeTransport({"orgs/acme-corp/repos": [raw("web")]}))
    result = CliRunner().invoke(app, ["org", "discover", "acme"])
    assert result.exit_code == 0, result.output
    assert [r["name"] for r in read(org_cache_path("acme"))] == ["web"]
    listed = CliRunner().invoke(app, ["org", "list", "acme"])
    assert listed.exit_code == 0 and "web" in listed.output and "discovered" in listed.output
    write(tmp_path / "config" / "orgs" / "solo.yaml", {"name": "solo", "discover": {}})
    assert CliRunner().invoke(app, ["org", "discover", "solo"]).exit_code == 1  # no login to discover
