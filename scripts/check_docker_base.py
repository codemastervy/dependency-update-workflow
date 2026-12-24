#!/usr/bin/env python3
"""Report the newest Docker Hub tag on the same track as each FROM line.

"Same track" means: matching suffix (e.g. "-slim-bookworm"), AND the same
number of dot-separated version components as what's currently pinned --
so a Dockerfile pinned to the major-only "20-bookworm-slim" gets offered
"26-bookworm-slim", never a fully-specified "26.8.1-bookworm-slim" that
would silently change the pinning granularity as a side effect of a
version bump.
"""
import json
import os
import re
import sys
import urllib.request

from deps_common import DOCKERFILE, FROM_RE


def _version_key(v: str) -> tuple:
    return tuple(int(p) for p in v.split("."))


def newest_tag(image: str, current: str) -> str | None:
    m = re.match(r'^([\d.]+)(-.*)?$', current)
    if not m:
        return None
    current_version, suffix = m.group(1), (m.group(2) or "")
    components = len(current_version.split("."))
    pattern = re.compile(r'^(\d+(?:\.\d+){%d})%s$' % (components - 1, re.escape(suffix)))

    best = None
    url = f"https://hub.docker.com/v2/repositories/library/{image}/tags?page_size=100"
    for _ in range(5):  # a few pages is enough for an actively maintained image
        if not url:
            break
        with urllib.request.urlopen(url, timeout=15) as resp:
            data = json.load(resp)
        for entry in data.get("results", []):
            m2 = pattern.match(entry.get("name", ""))
            if not m2:
                continue
            candidate = m2.group(1)
            if best is None or _version_key(candidate) > _version_key(best):
                best = candidate
        url = data.get("next")
    return f"{best}{suffix}" if best else None


def find_updates(dockerfile: str) -> list[dict]:
    updates = []
    images = dict.fromkeys((m["image"].lower(), m["tag"], bool(m["digest"])) for m in FROM_RE.finditer(dockerfile))
    for image, current, has_digest in images:
        if has_digest:
            print(f"WARNING: {image}:{current} is pinned by digest, so it is not updated here", file=sys.stderr)
            continue
        try:
            newest = newest_tag(image, current)
        except Exception as exc:  # noqa: BLE001
            # Visible in the CI log rather than silently reporting "nothing
            # to update" when the real story is "the check itself failed".
            print(f"::warning::could not check {image}:{current}: {exc}", file=sys.stderr)
            continue
        if newest and _version_key(newest.split("-")[0]) > _version_key(current.split("-")[0]):
            updates.append({"image": image, "current": current, "latest": newest})
    return updates


def main() -> None:
    text = ""
    if os.path.exists(DOCKERFILE):
        with open(DOCKERFILE) as fh:
            text = fh.read()
    json.dump(find_updates(text), sys.stdout, indent=2)


if __name__ == "__main__":
    main()
