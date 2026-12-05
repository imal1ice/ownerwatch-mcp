import json
from pathlib import Path

import pytest

import ownerwatch_mcp

tomllib = pytest.importorskip("tomllib")   # Python 3.11+

ROOT = Path(__file__).resolve().parent.parent


def test_versions_and_registry_name_agree():
    """The MCP Registry checks the PyPI README for `mcp-name: <server.json name>`; the versions must agree too."""
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    server = json.loads((ROOT / "server.json").read_text())
    assert project["version"] == ownerwatch_mcp.__version__ == server["version"] == server["packages"][0]["version"]
    assert server["packages"][0]["identifier"] == project["name"]
    assert f"<!-- mcp-name: {server['name']} -->" in (ROOT / "README.md").read_text()
    assert len(server["description"]) <= 100


def test_report_footer_present_and_suppressible(monkeypatch):
    """The probe report carries a short, price-free 'Work with me' pointer, suppressible via env."""
    from ownerwatch_mcp import server
    monkeypatch.delenv(server.NO_FOOTER_ENV, raising=False)
    f = server._footer()
    assert f.startswith("\n\n---\n")
    assert "Work with me" in f
    assert "github.com/imal1ice/ownerwatch" in f
    assert "$" not in f  # no price in outreach
    monkeypatch.setenv(server.NO_FOOTER_ENV, "1")
    assert server._footer() == ""


def test_out_of_scope_timelocks_reach_the_agent():
    """A disclosure can check clean while it says nothing about who holds the roles on its timelock. ownerwatch lists
    such timelocks; the tool has to pass the list on and say what the clean status leaves out."""
    from ownerwatch_mcp import reads, server
    assert reads.scope_note({"summary": {}}) == ""                       # an older ownerwatch: no such key
    assert reads.scope_note({"outOfScope": []}) == ""
    one = reads.scope_note({"outOfScope": [{"address": "0x1"}]})
    assert "1 timelock the disclosure leans on is not declared" in one and "see outOfScope" in one
    assert "2 timelocks the disclosure leans on are not declared" in reads.scope_note({"outOfScope": [{}, {}]})
    both = reads.scope_note({"outOfScope": [{"type": "TIMELOCK"}, {"type": "MULTISIG"}]})
    assert "1 timelock the disclosure leans on is not declared" in both and "1 multisig has a module or guard" in both
    assert "outOfScope" in server.DisclosureOutput.model_fields


def test_wards_are_replayed_when_the_installed_ownerwatch_can():
    """A wards mapping does not list its members. With roles_from_logs the walk replays rely / deny logs for every
    contract that has one, and says so when it did not. An ownerwatch release without the replay is left alone."""
    from types import SimpleNamespace

    from ownerwatch_mcp import reads

    calls = []

    class NewProber:
        def __init__(self):
            self.seen = {"0xA": SimpleNamespace(kind="contract", has_wards=True, address="0xA", implementation=None, beacon=None,
                                                proxy_admin=None),
                         "0xB": SimpleNamespace(kind="contract", has_wards=False, address="0xB", implementation=None, beacon=None,
                                                proxy_admin=None)}
            self.incomplete = []

        def _supports_access_control(self, x):
            return False

        def ward_history(self, x, from_block, logs_w3):
            calls.append(("wards", x))

        def refresh_ward_notes(self):
            calls.append(("refresh",))

    p = NewProber()
    reads._replay_roles(p, ["0xA"], None)
    assert calls == [("wards", "0xA"), ("refresh",)]
    session = SimpleNamespace(chain_name="x")
    assert any("list every ward" in g and "0xA" in g and "0xB" not in g for g in reads._gaps(session, p, [], False))
    assert not any("list every ward" in g for g in reads._gaps(session, p, [], True))

    class OldProber:                                  # ownerwatch 0.16: nodes have no has_wards, the prober no replay
        def __init__(self):
            self.seen = {"0xA": SimpleNamespace(kind="contract", address="0xA", implementation=None, beacon=None, proxy_admin=None)}
            self.incomplete = []

        def _supports_access_control(self, x):
            return False

    calls.clear()
    old = OldProber()
    reads._replay_roles(old, ["0xA"], None)
    assert calls == [] and not any("list every ward" in g for g in reads._gaps(session, old, [], False))

