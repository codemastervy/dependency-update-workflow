import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
import apply_docker_update  # noqa: E402
import apply_npm_updates  # noqa: E402
import apply_pip_updates  # noqa: E402
import check_docker_base  # noqa: E402
import summarize_updates  # noqa: E402

REQUIREMENTS = """\
# web
fastapi==0.100.0
uvicorn[standard]==0.30.0  # server
Foo_Bar == 1.0 ; python_version > "3.8"
hashed==1.0 --hash=sha256:aa
loose>=1.0
same==2.0
"""


def pip(**latest):
    return [{"name": n.replace("__", "-"), "version": "0", "latest_version": v} for n, v in latest.items()]


REPORT = pip(fastapi="1.0.0", uvicorn="0.31.0", foo__bar="1.1", hashed="2.0", loose="3.0", same="2.0", starlette="9")


def test_pip_pins_are_bumped_and_everything_else_stays():
    assert apply_pip_updates.bump(REQUIREMENTS, REPORT) == """\
# web
fastapi==1.0.0
uvicorn[standard]==0.31.0  # server
Foo_Bar == 1.1 ; python_version > "3.8"
hashed==1.0 --hash=sha256:aa
loose>=1.0
same==2.0
"""


def test_a_strange_version_is_not_written():
    assert apply_pip_updates.bump("a==1\n", pip(a="2\nevil==1")) == "a==1\n"


def test_npm_versions_keep_their_range():
    package = {"dependencies": {"react": "^18.0.0", "exact": "1.0.0", "git": "github:a/b", "next": "2.0.0-rc.1"},
               "devDependencies": {"vite": "~5.1.0"}, "name": "é"}
    report = {"react": {"current": "18.2.0", "latest": "19.0.0"}, "exact": {"latest": "1.0.1"}, "git": {"latest": "9.0.0"},
              "next": {"current": "2.0.0-rc.1", "latest": "1.9.0"}, "vite": [{"current": "5.1.2", "latest": "5.2.0"}, {}]}
    apply_npm_updates.bump(package, report)
    assert package["dependencies"] == {"react": "^19.0.0", "exact": "1.0.1", "git": "github:a/b", "next": "2.0.0-rc.1"}
    assert package["devDependencies"] == {"vite": "~5.2.0"}


DOCKERFILE = """\
FROM --platform=$BUILDPLATFORM node:20-slim AS a
from python:3.1
FROM python:3.12-slim
FROM python:3.12@sha256:abc
FROM nginx:1.0
"""


def test_docker_lines_are_matched_whole():
    report = [{"image": "node", "current": "20-slim", "latest": "26-slim"}, {"image": "python", "current": "3.1", "latest": "3.15"},
              {"image": "python", "current": "3.12", "latest": "3.15"}, {"image": "python", "current": "3.12-slim", "latest": "3.15-slim"}]
    assert apply_docker_update.bump(DOCKERFILE, report) == """\
FROM --platform=$BUILDPLATFORM node:26-slim AS a
from python:3.15
FROM python:3.15-slim
FROM python:3.12@sha256:abc
FROM nginx:1.0
"""


def test_docker_check_stays_on_the_same_track(monkeypatch):
    names = ["26-slim", "26.8.1-slim", "27", "19-slim", "3.15-slim", "3.15.1-slim", "3.16-rc-slim"]
    monkeypatch.setattr(check_docker_base.urllib.request, "urlopen",
                        lambda url, timeout: io.StringIO(json.dumps({"results": [{"name": n} for n in names], "next": None})))
    assert check_docker_base.find_updates(DOCKERFILE) == [
        {"image": "node", "current": "20-slim", "latest": "26-slim"},
        {"image": "python", "current": "3.12-slim", "latest": "3.15-slim"}]


def test_summary_lists_only_what_would_change():
    text = summarize_updates.updates_markdown(REPORT, REQUIREMENTS, {"x": {"current": "1.0.0", "latest": "1.1.0"}},
                                              {"dependencies": {"x": "^1.0.0"}}, [])
    assert "0.100.0 -> 1.0.0 **(major)**" in text and "0.30.0 -> 0.31.0" in text and "[`x`]" in text
    for absent in ("starlette", "hashed", "loose", "same", "Docker"):
        assert absent not in text


def test_security_problems_are_listed():
    text = summarize_updates.security_markdown(
        {"dependencies": [{"name": "a", "version": "1", "vulns": [{"id": "CVE-1", "fix_versions": ["2"]}]}, {"name": "b", "version": "1", "vulns": []}]},
        {"vulnerabilities": {"c": {"severity": "high", "range": "<3", "fixAvailable": True}}})
    assert "`a` 1: CVE-1 (fixed in: 2)" in text and "`c` <3 (npm): high, fix available" in text and "`b`" not in text
    assert summarize_updates.security_markdown({"dependencies": []}, {"vulnerabilities": {}}) == ""


def run(folder, script):
    return subprocess.run([sys.executable, SCRIPTS / script], cwd=folder, capture_output=True, text=True)


def test_the_whole_round(tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "frontend").mkdir()
    (tmp_path / "backend/requirements.txt").write_text("a==1.0\n")
    (tmp_path / "frontend/package.json").write_text('{"dependencies": {"b": "^1.0.0"}}')
    (tmp_path / "pip-outdated.json").write_text(json.dumps(pip(a="2.0")))
    (tmp_path / "npm-outdated.json").write_text('{"b": {"current": "1.0.0", "latest": "1.2.0"}}')
    (tmp_path / "npm-audit.json").write_text('{"error": {"summary": "offline"}}')
    done = run(tmp_path, "summarize_updates.py")
    assert done.returncode == 0 and "the security check failed" in done.stdout
    assert "a" in (tmp_path / "summary.md").read_text() and (tmp_path / "security.md").read_text() == ""
    for script in ("apply_pip_updates.py", "apply_npm_updates.py", "apply_docker_update.py"):
        assert run(tmp_path, script).returncode == 0
    assert (tmp_path / "backend/requirements.txt").read_text() == "a==2.0\n"
    assert '"b": "^1.2.0"' in (tmp_path / "frontend/package.json").read_text()


@pytest.mark.parametrize("report", ["not json", '{"error": {"code": "E500"}}'])
def test_a_failed_check_is_not_no_updates(tmp_path, report):
    (tmp_path / "npm-outdated.json").write_text(report)
    assert run(tmp_path, "summarize_updates.py").returncode != 0


def test_nothing_there_means_nothing_to_do(tmp_path):
    assert run(tmp_path, "summarize_updates.py").returncode == 0
    assert (tmp_path / "summary.md").read_text() == ""
    assert run(tmp_path, "check_docker_base.py").stdout == "[]"
