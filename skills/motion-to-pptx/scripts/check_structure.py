#!/usr/bin/env python3
"""
motion-to-pptx · read back a PPTX and verify its animation structure

Checks, per slide:
  * how many click / with-previous / after-previous effect nodes exist;
  * that every group named in animations.json exists in the slide;
  * that each group carries exactly the number of effects animations.json asks for;
  * optionally, that every deck-plan unit id exists as a shape name.

This reads the exported package only. It does not open PowerPoint and cannot
judge how an animation looks — that is what the per-beat capture is for.

Usage:
    python scripts/check_structure.py deck.pptx \
        --animations animations.json \
        --plan handoff/deck-plan.json \
        --json

Exit code: 0 = all checks pass, 1 = mismatch, 2 = bad input.
Dependencies: Python 3.9+ standard library only.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

P = "http://schemas.openxmlformats.org/presentationml/2006/main"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
NS = {"p": P, "a": A}


def slide_index(name: str) -> int:
    m = re.search(r"slide(\d+)\.xml$", name)
    return int(m.group(1)) if m else 10**9


def read_slide(zf: zipfile.ZipFile, member: str) -> dict:
    root = ET.fromstring(zf.read(member))
    names: dict[str, str] = {}
    for c in root.iter(f"{{{P}}}cNvPr"):
        sid = c.get("id")
        if sid is not None:
            names[sid] = c.get("name") or ""

    node_counts = {"clickEffect": 0, "withEffect": 0, "afterEffect": 0}
    per_shape: dict[str, int] = {}
    for ctn in root.iter(f"{{{P}}}cTn"):
        node_type = ctn.get("nodeType")
        if node_type in node_counts:
            node_counts[node_type] += 1
            # One effect cTn contains several behavior nodes, each with its own
            # spTgt; the first one in document order is the effect's target.
            tgt = next(ctn.iter(f"{{{P}}}spTgt"), None)
            if tgt is not None:
                spid = tgt.get("spid")
                if spid is not None:
                    per_shape[spid] = per_shape.get(spid, 0) + 1
    return {"names": names, "counts": node_counts, "per_shape": per_shape}


def expected_effects(animations: dict, slide_key: str) -> dict[str, int]:
    slide = (animations.get("slides") or {}).get(slide_key)
    if not slide:
        return {}
    out: dict[str, int] = {}
    for group, cfg in (slide.get("groups") or {}).items():
        effects = cfg.get("effects")
        if isinstance(effects, list):
            out[group] = len(effects)
        else:
            out[group] = 1
    return out


def expected_clicks(animations: dict, slide_key: str) -> int:
    slide = (animations.get("slides") or {}).get(slide_key)
    if not slide:
        return 0
    total = 0
    for cfg in (slide.get("groups") or {}).values():
        effects = cfg.get("effects") or [cfg]
        total += sum(1 for e in effects if e.get("trigger") == "on-click")
    return total


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="Verify PPTX animation structure against animations.json")
    ap.add_argument("pptx")
    ap.add_argument("--animations", required=True)
    ap.add_argument("--plan", default=None, help="deck-plan.json; verifies unit ids exist as shape names")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    pptx = Path(args.pptx)
    if not pptx.is_file():
        print(f"error: not a file: {pptx}", file=sys.stderr)
        return 2
    try:
        animations = json.loads(Path(args.animations).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: cannot read animations.json: {exc}", file=sys.stderr)
        return 2
    plan = None
    if args.plan:
        try:
            plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"error: cannot read deck-plan.json: {exc}", file=sys.stderr)
            return 2

    try:
        zf = zipfile.ZipFile(pptx)
    except zipfile.BadZipFile as exc:
        print(f"error: not a valid pptx: {exc}", file=sys.stderr)
        return 2

    members = sorted(
        (n for n in zf.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)),
        key=slide_index,
    )
    if not members:
        print("error: no ppt/slides/slideN.xml found", file=sys.stderr)
        return 2

    slide_keys = list((animations.get("slides") or {}).keys())
    errors: list[str] = []
    report = {"ok": True, "slides": [], "errors": errors}

    for i, member in enumerate(members):
        key = slide_keys[i] if i < len(slide_keys) else f"slide{i + 1}"
        data = read_slide(zf, member)
        exp = expected_effects(animations, key)
        exp_clicks = expected_clicks(animations, key)
        missing = [g for g in exp if g not in data["names"].values()]
        mismatched = []
        for group, count in exp.items():
            sid = next((s for s, n in data["names"].items() if n == group), None)
            if sid is None:
                continue
            actual = data["per_shape"].get(sid, 0)
            if actual != count:
                mismatched.append({"group": group, "expected": count, "actual": actual})
        if data["counts"]["clickEffect"] != exp_clicks:
            mismatched.append({
                "group": "<slide>",
                "expected": exp_clicks,
                "actual": data["counts"]["clickEffect"],
                "field": "clickEffect",
            })

        row = {
            "slide": key,
            "file": member,
            "clicks": data["counts"]["clickEffect"],
            "withPrevious": data["counts"]["withEffect"],
            "afterPrevious": data["counts"]["afterEffect"],
            "effects": sum(data["counts"].values()),
            "groupsAnimated": len(data["per_shape"]),
            "missingGroups": missing,
            "mismatches": mismatched,
        }

        if plan:
            page = next((p for p in plan.get("pages") or [] if p.get("id") == key), None)
            if page is None:
                errors.append(f"{key}: no page with this id in deck-plan.json")
            else:
                names = set(data["names"].values())
                absent = [u["id"] for u in page.get("units") or [] if u["id"] not in names]
                absent += [
                    (c.get("id") or f"cap-{c.get('beat')}")
                    for c in page.get("captions") or []
                    if (c.get("id") or f"cap-{c.get('beat')}") not in names
                ]
                row["missingUnits"] = absent
                if absent:
                    errors.append(f"{key}: plan ids not found as shapes: {', '.join(absent)}")

        if missing:
            errors.append(f"{key}: animated groups missing from the slide: {', '.join(missing)}")
        for m in mismatched:
            errors.append(
                f"{key}: {m.get('group')} has {m['actual']} effect(s), expected {m['expected']}"
                + (f" ({m['field']})" if m.get("field") else "")
            )
        report["slides"].append(row)

    if len(slide_keys) > len(members):
        errors.append(f"animations.json names {len(slide_keys)} slides, the deck has {len(members)}")

    report["ok"] = not errors
    zf.close()

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for row in report["slides"]:
            print(
                f"{row['slide']}: {row['clicks']} clicks, {row['withPrevious']} with-previous, "
                f"{row['effects']} effects, {row['groupsAnimated']} groups"
            )
        if errors:
            print("\nFAIL:")
            for e in errors:
                print(f"  - {e}")
        else:
            print("\nPASS: structure matches animations.json")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
