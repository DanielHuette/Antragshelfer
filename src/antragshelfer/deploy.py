import json
import os
import shutil
import subprocess
import time
from pathlib import Path

from antragshelfer.config import Settings
from antragshelfer.errors import HelperError

ROOT = Path("/opt/privat/antragshelfer")
WEB_DIR = ROOT / "web"
LEDGER_DIR = ROOT / "daten" / "kosten"
TRAEFIK_FILE = Path("/data/coolify/proxy/dynamic/antragshelfer.yaml")
API_CONTAINER = "antragshelfer-api"
APP_UID = 10001
HEALTH_URL = "http://127.0.0.1:8000/antragshelfer/api/gesund"
MEASUREMENT_FILE = "messung.json"
COST_GUARD_FILE = "kostenwaechter.json"
STATUS_FILE = "status.json"
GENERATED_FILES = frozenset({MEASUREMENT_FILE, COST_GUARD_FILE, STATUS_FILE})
WAIT_SECONDS = 120
POLL_SECONDS = 2


def run(args: list[str], *, env: dict[str, str] | None = None) -> str:
    try:
        completed = subprocess.run(
            args,
            capture_output=True,
            text=True,
            check=True,
            env=None if env is None else {**os.environ, **env},
        )
    except subprocess.CalledProcessError as error:
        output = f"{error.stdout}\n{error.stderr}".strip()[-800:]
        raise HelperError(f"{' '.join(args[:4])} failed: {output}") from error
    return completed.stdout


def api_ready() -> bool:
    probe = f"import urllib.request; urllib.request.urlopen('{HEALTH_URL}', timeout=5)"
    try:
        run(["docker", "exec", API_CONTAINER, "python", "-c", probe])
    except HelperError:
        return False
    return True


def wait_for_api() -> None:
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        if api_ready():
            return
        time.sleep(POLL_SECONDS)
    raise HelperError(f"API not ready after {WAIT_SECONDS} seconds")


def replace_file(source: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    shutil.copyfile(source, temporary)
    temporary.replace(target)


def start_services(code_dir: Path, settings: Settings) -> None:
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    os.chown(LEDGER_DIR, APP_UID, APP_UID)
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    replace_file(code_dir / "deploy" / "nginx.conf", ROOT / "nginx.conf")
    run(
        [
            "docker",
            "compose",
            "-f",
            str(code_dir / "deploy" / "compose.yaml"),
            "up",
            "-d",
            "--build",
            "--remove-orphans",
        ],
        env={
            "ANTHROPIC_API_KEY": settings.require("anthropic_api_key"),
            "OPENROUTER_API_KEY": settings.require("openrouter_api_key"),
            "ANTRAGSHELFER_DAILY_BUDGET_USD": str(settings.antragshelfer_daily_budget_usd),
        },
    )
    wait_for_api()


def install_routes(code_dir: Path) -> None:
    source = code_dir / "deploy" / "traefik-antragshelfer.yaml"
    if TRAEFIK_FILE.exists() and TRAEFIK_FILE.read_bytes() == source.read_bytes():
        return
    replace_file(source, TRAEFIK_FILE)


def publish_page(code_dir: Path) -> None:
    page = code_dir / "web"
    wanted = {path.relative_to(page) for path in page.rglob("*") if path.is_file()}
    for name in sorted(wanted):
        replace_file(page / name, WEB_DIR / name)
    replace_file(code_dir / "results" / "summary.json", WEB_DIR / MEASUREMENT_FILE)
    replace_file(code_dir / "results" / COST_GUARD_FILE, WEB_DIR / COST_GUARD_FILE)
    for stale in sorted(path for path in WEB_DIR.rglob("*") if path.is_file()):
        name = stale.relative_to(WEB_DIR)
        if name not in wanted and name.name not in GENERATED_FILES:
            stale.unlink()
    for folder in sorted((p for p in WEB_DIR.rglob("*") if p.is_dir()), reverse=True):
        if not any(folder.iterdir()):
            folder.rmdir()


def write_status(passed: bool, commit: str) -> None:
    WEB_DIR.mkdir(parents=True, exist_ok=True)
    status = {
        "schemaVersion": 1,
        "label": "tests",
        "message": "passed" if passed else "failed",
        "color": "brightgreen" if passed else "red",
        "commit": commit[:12],
    }
    temporary = WEB_DIR / ".status.json.tmp"
    temporary.write_text(json.dumps(status) + "\n", encoding="utf-8")
    temporary.replace(WEB_DIR / STATUS_FILE)


def deploy(code_dir: Path, settings: Settings) -> None:
    start_services(code_dir, settings)
    install_routes(code_dir)
    publish_page(code_dir)
