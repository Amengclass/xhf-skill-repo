#!/usr/bin/env python3
"""
motion-to-pptx · rewrite preset motion paths to exact relative paths

ppt-master only emits preset paths (25% of the canvas). When a beat moves an
object by an arbitrary delta, bind_animations.mjs records it in the report;
this script writes the exact path into the exported PPTX:

    <p:animMotion path="M 0 0 L dx dy E" pathEditMode="relative">

It edits the slide XML inside the .pptx zip, byte-preserving every other part.
No PowerPoint, no lxml.

Usage:
    python scripts/patch_motion_paths.py deck.pptx --report handoff/bind-report.json
    python scripts/patch_motion_paths.py deck.pptx --paths paths.json

paths.json accepts either a bind report (key: customPaths) or
{"paths": [{"slide": "01_lookup", "group": "req-dot-a", "dx": -0.1357, "dy": 0.0667}]}.
`dx`/`dy` are fractions of the slide width/height. An optional `index`
(0-based) selects among several motion effects on the same group.

Exit code: 0 = every requested path was written, 1 = a target was not found.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import zipfile
from pathlib import Path

SLIDE_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
ATTR_PATH_RE = re.compile(r'\bpath="[^"]*"')
ATTR_MODE_RE = re.compile(r'\bpathEditMode="[^"]*"')
CNVPR_RE = re.compile(r'<p:cNvPr\s+id="(\d+)"\s+name="([^"]*)"')


def load_paths(*, report: str | None, paths: str | None) -> list[dict]:
    if report:
        data = json.loads(Path(report).read_text(encoding="utf-8"))
        return data.get("customPaths") or []
    data = json.loads(Path(paths).read_text(encoding="utf-8"))
    if isinstance(data, list):
        return data
    return data.get("paths") or data.get("customPaths") or []


def shape_ids_by_name(xml: str) -> dict[str, list[str]]:
    ids: dict[str, list[str]] = {}
    for m in CNVPR_RE.finditer(xml):
        ids.setdefault(m.group(2), []).append(m.group(1))
    return ids


def patch_one(xml: str, shape_id: str, dx: float, dy: float, occurrence: int) -> tuple[str, bool]:
    """Rewrite the occurrence-th animMotion that targets `shape_id`."""
    path_value = f"M 0 0 L {round(dx, 6)} {round(dy, 6)} E"
    hit = 0
    for m in re.finditer(r"<p:animMotion\b", xml):
        start = m.start()
        end = xml.find("</p:animMotion>", start)
        if end < 0:
            continue
        end += len("</p:animMotion>")
        block = xml[start:end]
        if not re.search(rf'<p:spTgt\s+spid="{re.escape(shape_id)}"', block):
            continue
        if hit != occurrence:
            hit += 1
            continue
        open_end = block.find(">")
        opening = block[: open_end + 1]
        opening = (
            ATTR_PATH_RE.sub(f'path="{path_value}"', opening, count=1)
            if ATTR_PATH_RE.search(opening)
            else opening[:-1] + f' path="{path_value}">'
        )
        opening = (
            ATTR_MODE_RE.sub('pathEditMode="relative"', opening, count=1)
            if ATTR_MODE_RE.search(opening)
            else opening[:-1] + ' pathEditMode="relative">'
        )
        return xml[:start] + opening + block[open_end + 1 :] + xml[end:], True
    return xml, False


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pptx")
    ap.add_argument("--report")
    ap.add_argument("--paths")
    args = ap.parse_args(argv)
    if not args.report and not args.paths:
        print("error: give --report bind-report.json or --paths paths.json", file=sys.stderr)
        return 2

    wanted = load_paths(report=args.report, paths=args.paths)
    if not wanted:
        print("no custom motion paths requested; nothing to do")
        return 0

    pptx = Path(args.pptx)
    with zipfile.ZipFile(pptx) as zf:
        members = sorted(
            (n for n in zf.namelist() if SLIDE_RE.match(n)),
            key=lambda n: int(SLIDE_RE.match(n).group(1)),
        )
        slides = {n: zf.read(n).decode("utf-8") for n in members}

    # Preferred: the report carries a 0-based slideIndex (page order == slideN
    # order). Fallback: map distinct slide keys positionally.
    if all("slideIndex" in item for item in wanted):
        def member_for(item):
            index = int(item["slideIndex"])
            return members[index] if 0 <= index < len(members) else None
    else:
        keys = []
        for item in wanted:
            key = item.get("slide")
            if key and key not in keys:
                keys.append(key)
        if len(keys) > len(members):
            print(f"error: report names {len(keys)} slides, the deck has {len(members)}", file=sys.stderr)
            return 2
        key_to_member = {key: members[i] for i, key in enumerate(keys)}

        def member_for(item):
            return key_to_member.get(item.get("slide"))

    patched: list[str] = []
    missing: list[str] = []

    for item in wanted:
        member = member_for(item)
        label = f"{item.get('slide')}/{item['group']}"
        if member is None:
            missing.append(label)
            continue
        xml = slides[member]
        ids = shape_ids_by_name(xml)
        ok = False
        for shape_id in ids.get(item["group"], []):
            xml, ok = patch_one(
                xml,
                shape_id,
                float(item["dx"]),
                float(item["dy"]),
                int(item.get("index", 0)),
            )
            if ok:
                break
        slides[member] = xml
        (patched if ok else missing).append(label)

    if missing:
        print("FAILED to find animMotion for:", ", ".join(missing), file=sys.stderr)
        return 1

    tmp = pptx.with_name(pptx.name + ".tmp")
    try:
        with zipfile.ZipFile(pptx) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = slides.get(item.filename)
                zout.writestr(item, data.encode("utf-8") if data is not None else zin.read(item.filename))
        os.replace(tmp, pptx)
    finally:
        tmp.unlink(missing_ok=True)

    print(f"patched {len(patched)} motion path(s): {', '.join(patched)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
