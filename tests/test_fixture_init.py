"""fixture-init edge cases: an empty leftover target is replaced, a full one is not."""

import argparse

from helpers import make_config

from nightcourt import cli


def args_for(target, force=False):
    return argparse.Namespace(config=None, target=str(target), force=force)


def test_empty_leftover_target_is_replaced(tmp_path, monkeypatch):
    cfg = make_config(tmp_path, tmp_path / "repo")
    monkeypatch.setattr(cli, "load_config", lambda path: cfg)
    target = tmp_path / "state" / "demo-repo"
    target.mkdir(parents=True)

    assert cli.cmd_fixture_init(args_for(target)) == 0
    assert (target / ".git").exists()
    assert any(target.rglob("test_*.py"))


def test_non_empty_target_is_refused_without_force(tmp_path, monkeypatch, capsys):
    cfg = make_config(tmp_path, tmp_path / "repo")
    monkeypatch.setattr(cli, "load_config", lambda path: cfg)
    target = tmp_path / "state" / "demo-repo"
    target.mkdir(parents=True)
    keep = target / "keep.txt"
    keep.write_text("mine", encoding="utf-8")

    assert cli.cmd_fixture_init(args_for(target)) == 1
    assert "already exists" in capsys.readouterr().err
    assert keep.read_text(encoding="utf-8") == "mine"


def test_force_replaces_a_non_empty_target(tmp_path, monkeypatch):
    cfg = make_config(tmp_path, tmp_path / "repo")
    monkeypatch.setattr(cli, "load_config", lambda path: cfg)
    target = tmp_path / "state" / "demo-repo"
    target.mkdir(parents=True)
    (target / "keep.txt").write_text("mine", encoding="utf-8")

    assert cli.cmd_fixture_init(args_for(target, force=True)) == 0
    assert not (target / "keep.txt").exists()
    assert (target / ".git").exists()
