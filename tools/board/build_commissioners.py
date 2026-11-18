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


def _slug(name):
    s = name.lower().replace(".", "").replace("&", " ")
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return re.sub(r"^-+|-+$", "", s)


def _seed_order_matches(kept, people, lang):
    """True when the seed is the same people in the same order as the clean page
    (so only field edits are needed — the byte-faithful in-place path applies).

    A new person has no `_orig_name`; any add/remove/reorder changes the
    position-by-position identity. Matching is per-language because a person may
    carry a different name on the ID page (e.g. "Retno L.P. Marsudi")."""
    if len(kept) != len(people):
        return False
    for rec, sp in zip(kept, people):
        # the seed records the person's ORIGINAL name per language via name/
        # name_id; a brand-new person won't match the page name at this index.
        want = (sp.get("name_id") or sp.get("name")) if lang == "id" else sp.get("name")
        if _slug(rec["name"]) != _slug(want or ""):
            return False
    return True


def regenerate(html, seed, lang):
    """Rebuild the page for `lang`.

    The known cruft row (duplicate Retno) is excised first, so we work from the
    CLEAN page. If the seed is the same people in the same order (edit-only, the
    common case), we edit in place — byte-faithful, and what the idempotency gate
    checks. If people were added, removed, or reordered, we rebuild the people
    section from a uniform per-person container template (a structural change
    already alters the page, so byte-identity with the old layout isn't the aim —
    correctness and no-redesign of each person card is)."""
    html = _clean_page(html)
    records = cx.extract(html)
    kept = [r for r in records if not r["is_cruft"]]
    people = seed["people"]

    if _seed_order_matches(kept, people, lang):
        return _render_inplace(html, kept, people, lang)
    return _render_structural(html, kept, people, lang)


def _render_inplace(html, kept, people, lang):
    edits = []  # (start, end, text) absolute
    for rec, sp in zip(kept, people):
        person = _lang_person(sp, lang)
        rs = rec["role_span"]
        if rs and cx._clean(html[rs[0]:rs[1]]) != cx._clean(person["role"]):
            edits.append((rs[0], rs[1], person["role"]))
        ns = rec["name_span"]
        if ns and cx._clean(html[ns[0]:ns[1]]) != cx._clean(person["name"]):
            edits.append((ns[0], ns[1], person["name"]))
        bs = rec["bio_raw_span"]
        if bs:
            cur = html[bs[0]:bs[1]]
            if cx._clean(cur) != cx._clean(person["bio"]):
                lead = cur[:len(cur) - len(cur.lstrip())]
                edits.append((bs[0], bs[1], lead + person["bio"].strip()))
        img_sp = _photo_span(html, rec["span"])
        if img_sp:
            old = html[img_sp[0]:img_sp[1]]
            if person["photo"] and person["photo"] != old:
                edits.append((img_sp[0], img_sp[1], person["photo"]))

    out = html
    for s, e, t in sorted(edits, key=lambda x: x[0], reverse=True):
        out = out[:s] + t + out[e:]
    return out


# ---- structural rebuild (add / remove / reorder) ----------------------------

# A clean single-person container segment used as the template for every card in
# a structurally-changed page. Patricia Renee Pegues' block: one person wrapped
# in a plain `...container` (no shared-pair wrapper), standard spacers.
_TEMPLATE_PERSON = "Patricia Renee Pegues"
import uuid as _uuid  # noqa: E402


def _template_container(html):
    """The verbatim container segment for the template person, plus the standard
    inter-person spacer segment and the section layout (header seg, trailing
    segs, separator)."""
    segs = cx.segments(html)
    header = html[segs[0][0]:segs[0][1]]
    # the separator between sibling segments (whitespace)
    sep = html[segs[0][1]:segs[1][0]]
    # a standard spacer segment (component-spacer, no person row)
    spacer = None
    for s, e in segs:
        blk = html[s:e]
        if "component-spacer" in re.search(r'class="([^"]*)"', blk).group(1) \
                and "item-row container" not in blk:
            spacer = blk
            break
    # the template person's own container segment
    tmpl = None
    for s, e in segs:
        blk = html[s:e]
        names = re.findall(r"<h2>(.*?)</h2>", blk, re.S)
        if (names and cx._clean(names[0]) == _TEMPLATE_PERSON
                and "item-container" in re.search(r'class="([^"]*)"', blk).group(1)):
            tmpl = blk
            break
    if not (spacer and tmpl):
        raise BuildError("could not locate commissioners template segments")
    # trailing non-person segments (spacer/divider after the last person) are
    # kept to preserve the section's closing chrome.
    last_person = max(i for i, (s, e) in enumerate(segs)
                      if "item-row container" in html[s:e])
    trailing = "".join(sep + html[s:e] for s, e in segs[last_person + 1:])
    _, cstart, send = cx.section_parent(html)
    head_ws = html[cstart:segs[0][0]]
    tail_ws = html[segs[-1][1]:send]
    return {"header": header, "sep": sep, "spacer": spacer, "tmpl": tmpl,
            "trailing": trailing, "cstart": cstart, "send": send,
            "head_ws": head_ws, "tail_ws": tail_ws}


def _fill_container(tmpl, person):
    """Return the template container with `person`'s values and fresh fragment
    ids (so no duplicate HTML ids). Layout-structure UUIDs are kept (shared
    styling). Role/name/bio/photo are located via the rich-text + image spans."""
    block = tmpl
    for frag in set(re.findall(r'id="fragment-([0-9a-f-]{36})"', block)):
        block = block.replace("fragment-%s" % frag, "fragment-%s" % _uuid.uuid4())

    # locate spans in the standalone block via a wrapped editable scan is overkill
    # here; role/name/bio live in one rich-text value we rewrite wholesale, and
    # the photo in the one <img src>.
    def repl_rich(m):
        inner = m.group(1)
        # rebuild: keep the heading scaffold, swap role/name text + bio.
        inner = re.sub(r"(<h4><span[^>]*>).*?(</span></h4>)",
                       lambda mm: mm.group(1) + _esc(person["role"]) + mm.group(2),
                       inner, count=1, flags=re.S)
        inner = re.sub(r"(<h2><span[^>]*>).*?(</span></h2>)",
                       lambda mm: mm.group(1) + _esc(person["name"]) + mm.group(2),
                       inner, count=1, flags=re.S)
        # bio = everything after the </h2>; keep a single leading space.
        h2end = inner.find("</h2>")
        if h2end != -1:
            bio = person.get("bio_raw") or (" " + _esc(person["bio"]))
            inner = inner[:h2end + len("</h2>")] + bio
        return m.group(0)[:m.start(1) - m.start()] + inner + \
            m.group(0)[m.end(1) - m.start():]

    block = cx._PARA_RE.sub(repl_rich, block, count=1)
    # photo
    if person["photo"]:
        block = cx._IMG_RE.sub(
            lambda m: m.group(0).replace(m.group(1), person["photo"], 1),
            block, count=1)
    return block


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _render_structural(html, kept, people, lang):
    T = _template_container(html)
    parts = [T["head_ws"], T["header"]]
    for sp in people:
        person = _lang_person(sp, lang)
        # a new person has no bio_raw → _fill_container uses the escaped bio.
        parts.append(T["sep"])
        parts.append(T["spacer"])
        parts.append(T["sep"])
        parts.append(_fill_container(T["tmpl"], person))
    parts.append(T["trailing"])
    parts.append(T["tail_ws"])
    body = "".join(parts)
    return html[:T["cstart"]] + body + html[T["send"]:]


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
