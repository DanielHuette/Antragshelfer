from pathlib import Path

from antragshelfer import deploy
from antragshelfer.config import Settings


def test_publish_page_copies_every_page_file(tmp_path: Path, monkeypatch) -> None:
    code = tmp_path / "code"
    (code / "web" / "schrift").mkdir(parents=True)
    (code / "web" / "index.html").write_text("<html>", encoding="utf-8")
    (code / "web" / "schrift" / "roboto.woff2").write_bytes(b"font")
    (code / "results").mkdir()
    (code / "results" / "summary.json").write_text("{}", encoding="utf-8")
    (code / "results" / "kostenwaechter.json").write_text("[]", encoding="utf-8")
    target = tmp_path / "web"
    monkeypatch.setattr(deploy, "WEB_DIR", target)
    deploy.publish_page(code)
    assert (target / "kostenwaechter.json").read_text(encoding="utf-8") == "[]"
    assert (target / "index.html").read_text(encoding="utf-8") == "<html>"
    assert (target / "schrift" / "roboto.woff2").read_bytes() == b"font"
    assert (target / "messung.json").read_text(encoding="utf-8") == "{}"
    assert not list(target.rglob(".*.tmp"))


def test_publish_page_removes_files_the_page_no_longer_has(tmp_path: Path, monkeypatch) -> None:
    code = tmp_path / "code"
    (code / "web").mkdir(parents=True)
    (code / "web" / "index.html").write_text("<html>", encoding="utf-8")
    (code / "results").mkdir()
    (code / "results" / "summary.json").write_text("{}", encoding="utf-8")
    (code / "results" / "kostenwaechter.json").write_text("{}", encoding="utf-8")
    target = tmp_path / "web"
    (target / "schrift").mkdir(parents=True)
    (target / "schrift" / "alt.woff2").write_bytes(b"alt")
    (target / "status.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(deploy, "WEB_DIR", target)
    deploy.publish_page(code)
    assert sorted(p.name for p in target.rglob("*")) == [
        "index.html",
        "kostenwaechter.json",
        "messung.json",
        "status.json",
    ]


def test_services_get_both_model_keys(tmp_path: Path, monkeypatch) -> None:
    calls: list[dict[str, str] | None] = []
    monkeypatch.setattr(deploy, "run", lambda args, env=None: calls.append(env) or "")
    monkeypatch.setattr(deploy, "wait_for_api", lambda: None)
    monkeypatch.setattr(deploy.os, "chown", lambda *args: None)
    for name, folder in (("LEDGER_DIR", "kosten"), ("WEB_DIR", "web"), ("ROOT", "")):
        monkeypatch.setattr(deploy, name, tmp_path / folder)
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "nginx.conf").write_text("server {}")
    settings = Settings(anthropic_api_key="a-key", openrouter_api_key="o-key", _env_file=None)
    deploy.start_services(tmp_path, settings)
    assert calls[-1] is not None
    assert (calls[-1]["ANTHROPIC_API_KEY"], calls[-1]["OPENROUTER_API_KEY"]) == ("a-key", "o-key")
