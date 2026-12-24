#!/usr/bin/env python3
"""Turn the reports into two markdown files.

summary.md   what an approval would change. Empty when there is nothing to change: the workflow then stops.
security.md  known security problems in the versions used now, also the ones an update here can't fix.
"""
import json
import os
import sys

from deps_common import DOCKERFILE, NPM_DIR, REQUIREMENTS, load, npm_updates, numbers, pip_updates


def major(old, new):
    return " **(major)**" if numbers(old)[:1] != numbers(new)[:1] else ""


def updates_markdown(pip_report, requirements, npm_report, package, docker_report):
    lines = []
    pip = pip_updates(pip_report, requirements)
    if pip:
        lines.append(f"### Python ({REQUIREMENTS})")
        lines += [f"- [`{name}`](https://pypi.org/project/{key}/) {old} -> {new}{major(old, new)}" for key, (name, old, new) in pip.items()]
    npm = npm_updates(npm_report, package)
    if npm:
        lines.append(f"### npm ({NPM_DIR})")
        lines += [f"- [`{name}`](https://www.npmjs.com/package/{name}) {old} -> {new}{major(old, new)}" for name, (old, new) in npm.items()]
    if docker_report:
        lines.append(f"### Docker base images ({DOCKERFILE})")
        lines += [f"- `{e['image']}` {e['current']} -> {e['latest']}{major(e['current'], e['latest'])}" for e in docker_report]
    return "\n".join(lines)


def security_markdown(pip_audit, npm_audit):
    lines = []
    for package in pip_audit.get("dependencies", []):
        for v in package.get("vulns", []):
            fixed = ", ".join(v.get("fix_versions", [])) or "no fix yet"
            lines.append(f"- `{package['name']}` {package['version']}: {v['id']} (fixed in: {fixed})")
    for name, v in npm_audit.get("vulnerabilities", {}).items():
        fix = v.get("fixAvailable")
        lines.append(f"- `{name}` {v.get('range', '')} (npm): {v.get('severity', '?')}, {'fix available' if fix else 'no fix yet'}")
    return "\n".join(["### Known security problems in the versions used now", *dict.fromkeys(lines)]) if lines else ""


def read(path):
    if not os.path.exists(path):
        return ""
    with open(path) as fh:
        return fh.read()


def load_audit(path):
    """An audit that failed is worth a warning, but must not hold back the updates."""
    try:
        return load(path, {})
    except (ValueError, SystemExit) as e:
        print(f"::warning::{path}: the security check failed ({' '.join(str(e).split())[:200]})")
        return {}


def main():
    summary = updates_markdown(load("pip-outdated.json", []), read(REQUIREMENTS), load("npm-outdated.json", {}),
                               json.loads(read(os.path.join(NPM_DIR, "package.json")) or "{}"), load("docker-outdated.json", []))
    security = security_markdown(load_audit("pip-audit.json"), load_audit("npm-audit.json"))
    for path, text in (("summary.md", summary), ("security.md", security)):
        with open(path, "w") as fh:
            fh.write(text + "\n" if text else "")
    if security:
        print("::warning::Some dependencies have known security problems. See the run's summary.")
    print("has updates" if summary else "no updates", file=sys.stderr)


if __name__ == "__main__":
    main()
