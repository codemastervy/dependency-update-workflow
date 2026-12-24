#!/usr/bin/env python3
"""Bump the pins in the requirements file to the versions in pip-outdated.json. Everything else in it stays."""
import os

from deps_common import PIN_RE, REQUIREMENTS, load, normal, pip_updates


def bump(text, report):
    updates = pip_updates(report, text)
    out = []
    for line in text.splitlines():
        m = PIN_RE.match(line.strip())
        if m and normal(m["name"]) in updates and "--hash" not in line and not line.rstrip().endswith("\\"):
            line = f"{m['name']}{m['extras'] or ''}{m['eq']}{updates[normal(m['name'])][2]}{m['rest']}"
        out.append(line)
    return "\n".join(out) + "\n"


if __name__ == "__main__" and os.path.exists(REQUIREMENTS):
    with open(REQUIREMENTS) as fh:
        text = fh.read()
    with open(REQUIREMENTS, "w") as fh:
        fh.write(bump(text, load("pip-outdated.json", [])))
