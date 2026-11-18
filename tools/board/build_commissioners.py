"""build_commissioners.py — regenerate the Commissioners pages from the seed.

The Commissioners page stores each person as one row whose single rich-text block
holds <h4>role + <h2>name + the full bio inline (no modal, no structured fields).
People pair EN<->ID by position. The page was hand-built with inconsistent
wrapping and one container that bundles TWO people (Emily Olson + Kristina
Gauthier), so the faithful unit for REORDER/REMOVE is the section-child segment
(see commissioners_extract.segments); the unit for EDIT is the person-row's
editable spans.

Strategy (mirrors build_directors):
  * EDIT existing people in place — replace only the role / name / bio / photo
    spans that changed; everything else byte-identical. The seed carries bio_raw
    so an unedited bio restores verbatim (<br>/<p> kept).
  * REORDER / REMOVE — re-emit the section's verbatim child segments in the new
    order, dropping removed people. (A segment that bundles two people moves as a
    unit; splitting such a pair is deferred — v1 reorders by segment.)
  * ADD — templated block; handled by build-board.py (not here yet).

Idempotency gate (`rebuild_matches_clean`): rebuilding from the UNEDITED seed
reproduces the current CLEAN page (duplicate removed) byte-for-byte.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))

import commissioners_extract as cx      # noqa: E402


class BuildError(Exception):
    pass


def _lang_person(seed_person, lang):
    L = lang
    return {
        "name": (seed_person.get("name_%s" % L) if L == "id"
                 and seed_person.get("name_id") else seed_person["name"]),
        "photo": (seed_person.get("photo_%s" % L) if L == "id"
                  and seed_person.get("photo_id") else seed_person["photo"]),
        "role": seed_person["role_%s" % L],
        "bio": seed_person["bio_%s" % L],
        "bio_raw": seed_person.get("bio_raw_%s" % L, ""),
    }


def regenerate(html, seed, lang):
    """Rebuild the page for `lang`. v1 handles EDIT in place (original person
    order preserved) — the common case and what the idempotency gate checks.
    Reorder/remove/add ride on top via build-board.py once needed.

    The known cruft row (duplicate Retno) is excised first, so we edit the CLEAN
    page; this keeps the renderer's output aligned with the clean baseline."""
    html = _clean_page(html)
    records = cx.extract(html)
    kept = [r for r in records if not r["is_cruft"]]
    people = seed["people"]
    if len(people) != len(kept):
        raise BuildError(
            "seed has %d people but page has %d non-cruft rows; reorder/remove/"
            "add path not wired in build_commissioners yet"
            % (len(people), len(kept)))

    edits = []  # (start, end, text) absolute
    for rec, sp in zip(kept, people):
        person = _lang_person(sp, lang)
        # role
        rs = rec["role_span"]
        if rs and cx._clean(html[rs[0]:rs[1]]) != cx._clean(person["role"]):
            edits.append((rs[0], rs[1], person["role"]))
        # name
        ns = rec["name_span"]
        if ns and cx._clean(html[ns[0]:ns[1]]) != cx._clean(person["name"]):
            edits.append((ns[0], ns[1], person["name"]))
        # bio: restore bio_raw verbatim when unchanged; otherwise write the new
        # text, keeping the original leading space.
        bs = rec["bio_raw_span"]
        if bs:
            cur = html[bs[0]:bs[1]]
            if cx._clean(cur) != cx._clean(person["bio"]):
                lead = cur[:len(cur) - len(cur.lstrip())]
                edits.append((bs[0], bs[1], lead + person["bio"].strip()))
        # photo
        img_sp = _photo_span(html, rec["span"])
        if img_sp:
            old = html[img_sp[0]:img_sp[1]]
            if person["photo"] and person["photo"] != old:
                edits.append((img_sp[0], img_sp[1], person["photo"]))

    out = html
    for s, e, t in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:s] + t + out[e:]
    return out


def _photo_span(html, span):
    m = cx._IMG_RE.search(html[span[0]:span[1]])
    if not m:
        return None
    base = span[0] + m.start(1)
    return (base, base + len(m.group(1)))


# ---- idempotency gate --------------------------------------------------------

def _clean_page(html):
    new, _ = cx.regenerate_clean(html)
    return new


def rebuild_matches_clean(html, seed, lang):
    regen = regenerate(html, seed, lang)
    clean = _clean_page(html)
    if regen == clean:
        return True, "rebuild == clean page (byte-identical)"
    n = min(len(regen), len(clean))
    i = next((k for k in range(n) if regen[k] != clean[k]), n)
    return False, ("diverges at %d: clean=%r regen=%r"
                   % (i, clean[i:i + 70], regen[i:i + 70]))
