#!/usr/bin/env python3
"""Rewrite Dockerfile FROM lines using docker-outdated.json."""
import os

from deps_common import DOCKERFILE, FROM_RE, load


def bump(text, report):
    latest = {(u["image"], u["current"]): u["latest"] for u in report}

    def replace(m):
        new = latest.get((m["image"].lower(), m["tag"]))
        return f"{m['head']}{m['image']}:{new}" if new and not m["digest"] else m.group()
    return FROM_RE.sub(replace, text)


if __name__ == "__main__" and os.path.exists(DOCKERFILE):
    with open(DOCKERFILE) as fh:
        text = fh.read()
    with open(DOCKERFILE, "w") as fh:
        fh.write(bump(text, load("docker-outdated.json", [])))
