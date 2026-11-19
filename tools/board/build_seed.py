#!/usr/bin/env python3
"""build_seed.py — build the bilingual people.json seed for each board.

Merges the EN and ID extraction of each board into ONE record per person
carrying both languages (shared name + photo; per-language role / short bio /
profile), in display order, with cruft dropped. Writes:

  site-data/directors.json
  site-data/commissioners.json

This is the source of truth the manager loads and the build regenerates from.
Directors pair EN<->ID by modal namespace; Commissioners pair by position.

Usage:  python3 tools/board/build_seed.py [--check]
  --check : print the seeds and do NOT write files.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, HERE)

import directors_extract as dx      # noqa: E402
import commissioners_extract as cx  # noqa: E402

DIR_EN = os.path.join(REPO, "site/vale.com/indonesia/board-of-directors.html")
DIR_ID = os.path.join(REPO, "site/vale.com/in/indonesia/direksi.html")
KOM_EN = os.path.join(REPO, "site/vale.com/indonesia/board-of-commisioners.html")
KOM_ID = os.path.join(REPO, "site/vale.com/in/indonesia/dewan-komisaris.html")

OUT_DIR = os.path.join(REPO, "site-data/directors.json")
OUT_KOM = os.path.join(REPO, "site-data/commissioners.json")


def _read(p):
    return open(p, encoding="utf-8").read()


def _slug(name):
    import re
    s = name.lower().replace(".", "").replace("&", " ")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"^-+|-+$", "", s)


def build_directors():
    en_html, id_html = _read(DIR_EN), _read(DIR_ID)
    en = {r["ns"]: r for r in dx.extract(en_html)}
    idn = {r["ns"]: r for r in dx.extract(id_html)}
    # VISIBLE namespaces in document order = the canonical board order. Cruft /
    # hidden (display:none) units are dropped; the EN and ID pages share the same
    # namespaces + order, so one order drives both. (Heriyanto's visible card is
    # jqtm, not the hidden xkir; Luke Mahony's only block is hidden → excluded.)
    order = dx.visible_order(en_html)
    if order != dx.visible_order(id_html):
        raise SystemExit("directors EN/ID visible order mismatch: %r vs %r"
                         % (order, dx.visible_order(id_html)))
    people = []
    for ns in order:
        e, d = en[ns], idn[ns]
        profile = {}
        for key in dx.PROFILE_FIELD_KEYS:
            ev = e["profile"].get(key, {})
            dv = d["profile"].get(key, {})
            profile[key] = {
                "label_en": ev.get("label", ""),
                "label_id": dv.get("label", ""),
                "value_en": ev.get("value_html", ""),
                "value_id": dv.get("value_html", ""),
            }
        rec = {
            "id": _slug(e["name"]),
            "ns": ns,                       # existing modal namespace (reused on build)
            "name": e["name"],
            "photo": e["photos"][0] if e["photos"] else "",
            "role_en": e["role"],
            "role_id": d["role"],
            "bio_short_en": e["short_bio"],
            "bio_short_id": d["short_bio"],
            "profile": profile,
            "update_note_en": e["update_note"],
            "update_note_id": d["update_note"],
        }
        # Preserve any card/modal divergence so the renderer can restore both
        # headings exactly (only written when they differ — rare live quirk).
        for lang, src in (("en", e), ("id", d)):
            if src["role_modal"] != src["role"]:
                rec["role_modal_%s" % lang] = src["role_modal"]
            if src["name_modal"] != src["name"]:
                rec["name_modal_%s" % lang] = src["name_modal"]
        people.append(rec)
    return {
        "_meta": {
            "board": "directors",
            "pages": ["indonesia/board-of-directors.html",
                      "in/indonesia/direksi.html"],
            "profile_schema": dx.PROFILE_FIELD_KEYS,
            "pair_by": "namespace",
        },
        "people": people,
    }


def build_commissioners():
    en = [r for r in cx.extract(_read(KOM_EN)) if not r["is_cruft"]]
    idn = [r for r in cx.extract(_read(KOM_ID)) if not r["is_cruft"]]
    if len(en) != len(idn):
        raise SystemExit("EN/ID commissioner count mismatch: %d vs %d"
                         % (len(en), len(idn)))
    people = []
    for e, d in zip(en, idn):
        people.append({
            "id": _slug(e["name"]),
            "name": e["name"],
            "name_id": d["name"] if d["name"] != e["name"] else "",
            "photo": e["photo"],
            "photo_id": d["photo"] if d["photo"] != e["photo"] else "",
            "role_en": e["role"],
            "role_id": d["role"],
            "bio_en": e["bio"],
            "bio_id": d["bio"],
            # Raw bio HTML (keeps <br>/<p>) so the renderer restores an unedited
            # bio byte-for-byte; the manager shows/edits the cleaned bio above.
            "bio_raw_en": e["bio_raw"],
            "bio_raw_id": d["bio_raw"],
        })
    return {
        "_meta": {
            "board": "commissioners",
            "pages": ["indonesia/board-of-commisioners.html",
                      "in/indonesia/dewan-komisaris.html"],
            "pair_by": "position",
        },
        "people": people,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true",
                    help="print the seeds; do not write files")
    args = ap.parse_args()

    directors = build_directors()
    commissioners = build_commissioners()

    if args.check:
        print(json.dumps({"directors": directors,
                          "commissioners": commissioners},
                         ensure_ascii=False, indent=2))
        return

    for path, data in [(OUT_DIR, directors), (OUT_KOM, commissioners)]:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        print("Wrote %s (%d people)"
              % (os.path.relpath(path, REPO), len(data["people"])))


if __name__ == "__main__":
    main()
