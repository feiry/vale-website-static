"""build_directors.py — regenerate the Directors pages from directors.json.

Faithful, no-redesign renderer. The guiding idea (per the design doc and proven
by the round-trip tests) is that each existing person is a VERBATIM block on the
page; we never re-serialize a block we don't have to. So:

  * REORDER / REMOVE  — re-emit the original person blocks in the seed's order,
    dropping anyone absent. Untouched people stay byte-identical.
  * EDIT an existing person — start from their own original block and replace
    ONLY the editable spans whose values changed (card+modal role, card+modal
    name, short bio, the 9 profile values, photo). Everything else byte-identical.
  * ADD a new person — emit from a canonical template block (a real person's
    block) with a fresh modal namespace and the new values slotted in. New photos
    are written to the blob folder by the deploy step (this module only wires the
    src); see build-board.py.

Existing people are matched to their original block by modal namespace (`ns` in
the seed). New people (no `ns`) are rendered from the template.

This module renders a single language page. build-board.py drives both EN and ID
from the one bilingual seed. The idempotency gate (`rebuild_matches_clean`) proves
that rebuilding from the UNEDITED seed reproduces the current clean page exactly.
"""

import re
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..")))

import directors_extract as dx          # noqa: E402
import pagecontent_common as pc         # noqa: E402


class BuildError(Exception):
    pass


# ---- locate a block's editable value spans, keyed to seed fields -------------

def _block_editables(html, start, end):
    """The editables inside [start, end), in document order, each as
    (type, hint, span) where span is the (s, e) of the value to replace."""
    out = []
    for x in pc.scan_editables(html):
        span = x.get("inner") or x.get("src")
        if span and start <= span[0] < end:
            out.append((x["type"], x["hint"], span, x))
    return out


def _map_block_fields(html, start, end):
    """Map a director block's editables to logical field slots. Returns a dict
    with the spans we may edit:
        photos:        [span, ...]  (all image-square srcs — card + modal)
        role_spans:    [span, span] (card role, modal role)
        name_spans:    [span, span]
        short_bio:     span
        profile:       {field_key: value_span} in schema order
    Raises BuildError if the block's editable skeleton isn't the expected shape.
    """
    els = _block_editables(html, start, end)
    photos = [sp for (t, h, sp, x) in els if t == "image"]
    texts = [(h, sp) for (t, h, sp, x) in els if t == "text"]
    richs = [sp for (t, h, sp, x) in els if t == "rich-text"]

    # text editables in order: card-role, card-name, "Learn more",
    #                          modal-role, modal-name, then 9 field labels.
    # rich-text in order: short-bio, then 9 field values.
    role_texts = [sp for (h, sp) in texts if h == "element-text"]
    # role_texts = [card-role, card-name, modal-role, modal-name, label*9]
    if len(role_texts) < 4 + len(dx.PROFILE_FIELD_KEYS):
        raise BuildError("unexpected text-editable count: %d" % len(role_texts))
    card_role, card_name, modal_role, modal_name = role_texts[:4]
    label_spans = role_texts[4:4 + len(dx.PROFILE_FIELD_KEYS)]

    if len(richs) < 1 + len(dx.PROFILE_FIELD_KEYS):
        raise BuildError("unexpected rich-text count: %d" % len(richs))
    short_bio = richs[0]
    value_spans = richs[1:1 + len(dx.PROFILE_FIELD_KEYS)]

    profile = {}
    for i, key in enumerate(dx.PROFILE_FIELD_KEYS):
        profile[key] = {"label": label_spans[i], "value": value_spans[i]}

    return {
        "photos": photos,
        "role_spans": [card_role, modal_role],
        "name_spans": [card_name, modal_name],
        "short_bio": short_bio,
        "profile": profile,
    }


# ---- render an existing person's block with edits applied -------------------

def _apply(block, edits):
    """edits: list of (start, end, text) in BLOCK-relative coords. Apply
    back-to-front so earlier offsets stay valid."""
    for s, e, t in sorted(edits, key=lambda x: x[0], reverse=True):
        block = block[:s] + t + block[e:]
    return block


def render_existing(html, ns, person, span):
    """Return the person's block with only the changed editable spans replaced.
    `person` is the (new) seed record for this ns; `span` is their original
    (start, end) in `html`. Values are compared against the current page text so
    unchanged fields produce no edit (byte-faithful)."""
    start, end = span
    fields = _map_block_fields(html, start, end)
    edits = []  # block-relative (s, e, text)

    def rel(sp):
        return (sp[0] - start, sp[1] - start)

    def edit_if_changed(sp, want, cleaned_current):
        """Replace span `sp` with `want` only when it actually changed. The seed
        stores CLEANED text for role/name/bio, so we judge "changed" by comparing
        the cleaned forms — an unchanged field is left byte-identical. When it did
        change, we keep the span's original leading/trailing whitespace so block
        indentation survives."""
        if dx._clean(want) == cleaned_current:
            return
        cur = html[sp[0]:sp[1]]
        lead = cur[:len(cur) - len(cur.lstrip())]
        trail = cur[len(cur.rstrip()):]
        s, e = rel(sp)
        edits.append((s, e, lead + want.strip() + trail))

    # role/name: fields["*_spans"] is [card_span, modal_span]. The card span
    # takes the person's role/name; the modal span takes its modal variant
    # (equal to the card value unless the live block diverged).
    card_role_sp, modal_role_sp = fields["role_spans"]
    edit_if_changed(card_role_sp, person["role"], dx._clean(html[card_role_sp[0]:card_role_sp[1]]))
    edit_if_changed(modal_role_sp, person["role_modal"], dx._clean(html[modal_role_sp[0]:modal_role_sp[1]]))
    card_name_sp, modal_name_sp = fields["name_spans"]
    edit_if_changed(card_name_sp, person["name"], dx._clean(html[card_name_sp[0]:card_name_sp[1]]))
    edit_if_changed(modal_name_sp, person["name_modal"], dx._clean(html[modal_name_sp[0]:modal_name_sp[1]]))
    # short bio
    sp = fields["short_bio"]
    edit_if_changed(sp, person["bio_short"], dx._clean(html[sp[0]:sp[1]]))
    # profile values (seed stores RAW html; compare cleaned forms)
    for key, slot in fields["profile"].items():
        sp = slot["value"]
        want = person["profile"].get(key, "")
        edit_if_changed(sp, want, dx._clean(html[sp[0]:sp[1]]))
    # photo: the block may carry several responsive variants, and some people
    # have variants in DIFFERENT folders (e.g. Bernardus has /9150154/ and
    # /12279173/). We only act on a real change: when the seed's photo differs
    # from the block's PRIMARY (first) image src, we replace only the variants
    # that match that old primary path — unrelated variant folders are left
    # byte-identical. An unchanged seed touches no photo at all.
    if fields["photos"]:
        old_primary = html[fields["photos"][0][0]:fields["photos"][0][1]]
        if person["photo"] and person["photo"] != old_primary:
            for sp in fields["photos"]:
                cur = html[sp[0]:sp[1]]
                if cur == old_primary:
                    s, e = rel(sp)
                    edits.append((s, e, person["photo"]))

    return _apply(html[start:end], edits)


# ---- whole-page regeneration -------------------------------------------------

def _lang_person(seed_person, lang):
    """Flatten a bilingual seed record into the single-language shape used above."""
    L = lang
    return {
        "ns": seed_person.get("ns", ""),
        "name": seed_person["name"],
        "name_modal": seed_person.get("name_modal_%s" % L, seed_person["name"]),
        "photo": seed_person["photo"],
        "role": seed_person["role_%s" % L],
        "role_modal": seed_person.get("role_modal_%s" % L, seed_person["role_%s" % L]),
        "bio_short": seed_person["bio_short_%s" % L],
        "profile": {k: v["value_%s" % L]
                    for k, v in seed_person["profile"].items()},
    }


def regenerate(html, seed, lang):
    """Rebuild the page for `lang` ('en'/'id') from the bilingual `seed`.
    Existing people (with `ns`) are rendered from their own block; the people
    section is replaced with the rendered blocks in seed order. New people (no
    `ns`) are not yet supported here — build-board.py handles templating."""
    units = {ns: (s, e) for ns, s, e in dx.find_units(html)}
    sec_start, sec_end = dx.section_span(html)
    sep = None
    # inter-unit separator (whitespace) — same as directors_extract.regenerate
    all_units = dx.find_units(html)
    sep = html[all_units[0][2]:all_units[1][1]]

    blocks = []
    for sp in seed["people"]:
        ns = sp.get("ns", "")
        if ns and ns in units:
            person = _lang_person(sp, lang)
            blocks.append(render_existing(html, ns, person, units[ns]))
        else:
            raise BuildError("person %r has no existing block; add-path is in "
                             "build-board.py" % sp.get("id"))
    body = sep.join(blocks)
    return html[:sec_start] + body + html[sec_end:]


# ---- idempotency gate --------------------------------------------------------

def rebuild_matches_clean(html, seed, lang):
    """Rebuild from the UNEDITED seed and confirm it equals the current CLEAN
    page (original with cruft units removed). Returns (ok, detail)."""
    regen = regenerate(html, seed, lang)
    clean = dx.regenerate(
        html, keep_order=[ns for ns in dx.NAMESPACE_ORDER
                          if ns not in dx.CRUFT_NAMESPACES])
    if regen == clean:
        return True, "rebuild == clean page (byte-identical)"
    n = min(len(regen), len(clean))
    i = next((k for k in range(n) if regen[k] != clean[k]), n)
    return False, ("diverges at %d: clean=%r regen=%r"
                   % (i, clean[i:i + 70], regen[i:i + 70]))
