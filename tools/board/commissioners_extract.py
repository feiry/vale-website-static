"""commissioners_extract.py — div-tree extractor for the Commissioners pages.

Pages (EN + ID twin):
  site/vale.com/indonesia/board-of-commisioners.html   (lang en-US, misspelled URL)
  site/vale.com/in/indonesia/dewan-komisaris.html       (lang in-ID)

The Commissioners page uses a DIFFERENT (simpler, messier) component than the
Directors page — there are no modals, no "read more" links, and no
`component-heading` tags. Each commissioner is a Liferay row:

  <div ... lfr-layout-structure-item-row container ...>
    <div class="row ...">
      <div class="col col-lg-3 ...">  spacer + <img src="/documents/44618/..."> + spacer
      <div class="col col-lg-9 ...">  spacer +
        <div class="... component-paragraph ..." data-lfr-editable-type="rich-text">
          <h4><span class="text-primary">ROLE</span></h4>
          <h2><span class="text-warning">NAME</span></h2>
          ...full bio inline (one block)...
        </div> + spacer

So role + name + the entire profile live inline in a SINGLE rich-text block;
there is no card/modal split. People are paired EN<->ID by POSITION (same count
and order on both pages), since there is no namespace to key on.

The people live as direct children of the section's `layout-content portlet-layout`
container, but the page was hand-built so the wrapping is inconsistent: some
people are a bare row child, some are wrapped in an extra `...container`, and one
child bundles TWO people (Emily Olson + Kristina Gauthier) in one container. We
therefore partition at TWO levels:

  * segments  — the section's direct children, each a verbatim span (person
                container(s) and interstitial spacer/divider blocks). Used for
                lossless, byte-faithful regeneration.
  * persons   — every `...row container` that carries an <h4>+<h2> paragraph,
                in document order (16 of them). Used for the roster + records.

CRUFT dropped from the clean roster:
  - the duplicate "Retno Marsudi" row (she appears twice, back to back, with the
    same photo). We keep the first and drop the second.

Like the rest of this repo's page tools we work on raw offsets and never
reserialize; the round-trip test enforces byte fidelity.
"""

import os
import re
import sys

from directors_extract import _match_div, _TAG  # reuse the proven div matcher

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout_visibility as lv  # noqa: E402

SECTION_PARENT_CLASS = "layout-content portlet-layout"
ROW_MARKER = "lfr-layout-structure-item-row container"

# A person-row's identifying paragraph: role in <h4> + name in <h2>.
_ROLE_RE = re.compile(r"<h4>(.*?)</h4>", re.S)
_NAME_RE = re.compile(r"<h2>(.*?)</h2>", re.S)
_IMG_RE = re.compile(r'<img\b[^>]*\bsrc="(/documents/[^"]+)"[^>]*>')
_PARA_RE = re.compile(
    r'data-lfr-editable-type="rich-text"[^>]*>(.*?)</div>', re.S)


class CommissionersStructureError(Exception):
    """The commissioners page lacks the expected person-row structure."""


def _strip_tags(s):
    return re.sub(r"<[^>]+>", "", s)


def _clean(s):
    s = _strip_tags(s)
    s = (s.replace("&amp;", "&").replace("&nbsp;", " ")
          .replace("&ldquo;", "“").replace("&rdquo;", "”")
          .replace("&lsquo;", "‘").replace("&rsquo;", "’")
          .replace("&quot;", '"').replace("&#39;", "'"))
    return re.sub(r"\s+", " ", s).strip()


def section_parent(html):
    """(open_idx, content_start, end) of the section container holding every
    person. open_idx = its '<div'; content_start = just past its '>' ; end =
    just past its matching '</div>'."""
    m = re.search(r'<div class="%s"' % re.escape(SECTION_PARENT_CLASS), html)
    if not m:
        raise CommissionersStructureError("no 'layout-content portlet-layout' container")
    open_idx = m.start()
    end = _match_div(html, open_idx)
    if end < 0:
        raise CommissionersStructureError("unbalanced section container")
    content_start = html.index(">", open_idx) + 1
    return open_idx, content_start, end


def segments(html):
    """Ordered verbatim spans of the section's direct children: [(start, end), ...].
    Consecutive segments are separated only by whitespace (asserted by the tests
    via lossless reassembly)."""
    _, cstart, send = section_parent(html)
    segs = []
    i = cstart
    while True:
        nxt = html.find("<div", i)
        if nxt < 0 or nxt >= send:
            break
        e = _match_div(html, nxt)
        if e < 0:
            raise CommissionersStructureError("unbalanced section child at %d" % nxt)
        segs.append((nxt, e))
        i = e
    return segs


def person_rows(html):
    """Ordered list of person-row spans [(start, end), ...] — every row-container
    whose subtree carries an <h4>ROLE + <h2>NAME paragraph."""
    rows = []
    for m in re.finditer(re.escape(ROW_MARKER), html):
        open_idx = html.rfind("<div", 0, m.start())
        end = _match_div(html, open_idx)
        blk = html[open_idx:end]
        if _ROLE_RE.search(blk) and _NAME_RE.search(blk):
            rows.append((open_idx, end))
    return rows


# The role/name headings inside the rich-text value, with their exact span.
_H4_SPAN_RE = re.compile(r"<h4>(.*?)</h4>", re.S)
_H2_SPAN_RE = re.compile(r"<h2>(.*?)</h2>", re.S)
# The inner text of a <span class="text-...">...</span> heading wrapper.
_SPAN_INNER_RE = re.compile(r'<span[^>]*>(.*?)</span>', re.S)


def parse_person(html, start, end):
    """Parse one person-row into a record.

    The row's one rich-text value carries everything:
        \\n  <h4><span class="text-primary">ROLE</span></h4>
        \\n  <h2><span class="text-warning">NAME</span></h2> BIO_HTML
    We keep the cleaned role/name/bio (for the roster + manager) AND the raw
    pieces needed to recompose the value byte-for-byte (for the renderer):
      - rich_prefix : everything up to and including the <h4>…</h4>\\n<h2>…</h2>
        BUT with the role/name inner text located by span so they can be swapped,
      - bio_raw     : the raw HTML after the </h2> (leading space kept)."""
    blk = html[start:end]
    img = _IMG_RE.search(blk)
    photo = img.group(1) if img else ""

    # The row-container's own layout UUID (8-char prefix). A commissioner card is
    # hidden when THIS uuid carries a display:none rule in the page's layout CSS.
    um = re.search(r'lfr-layout-structure-item-([0-9a-f]{8})', blk[:200])
    row_uuid = um.group(1) if um else ""

    pm = _PARA_RE.search(blk)
    raw = pm.group(1) if pm else ""

    role_m = _H4_SPAN_RE.search(raw)
    name_m = _H2_SPAN_RE.search(raw)
    role = _clean(role_m.group(1)) if role_m else ""
    name = _clean(name_m.group(1)) if name_m else ""

    # bio_raw = everything after the </h2> close tag (keeps the leading space and
    # the <br>/<p> markup), so the renderer restores it verbatim when unchanged.
    bio_raw = raw[name_m.end():] if name_m else raw
    bio = _clean(bio_raw)

    # The heading inner texts (inside the <span>) and their absolute spans within
    # the page, for targeted replacement by the renderer.
    def span_inner(outer_m):
        if not outer_m:
            return None
        inner = _SPAN_INNER_RE.search(outer_m.group(1))
        if not inner:
            return None
        base = start + pm.start(1) + outer_m.start(1)
        return (base + inner.start(1), base + inner.end(1))

    return {"name": name, "role": role, "photo": photo,
            "bio": bio, "bio_raw": bio_raw,
            "row_uuid": row_uuid,
            "role_span": span_inner(role_m), "name_span": span_inner(name_m),
            "bio_raw_span": ((start + pm.start(1) + name_m.end(),
                              start + pm.start(1) + len(raw))
                             if (pm and name_m) else None),
            "span": (start, end)}


def _dup_person_index(records):
    """Index of the duplicate person to drop: the second of a back-to-back pair
    with the same (name, photo). Returns None if no such dup."""
    for i in range(1, len(records)):
        a, b = records[i - 1], records[i]
        if a["name"] == b["name"] and a["photo"] == b["photo"]:
            return i
    return None


def hidden_uuids(html):
    """Hidden row-UUID set for THIS commissioners page (from its own layout CSS;
    falls back to the pinned set offline)."""
    return lv.hidden_for_page(html)


def extract(html):
    """Ordered person records, cruft flagged.

    A record is cruft when EITHER its row-container is hidden (display:none in the
    page's layout CSS) OR it is the back-to-back duplicate (same name+photo). The
    visible roster is everything not flagged.
    """
    rows = person_rows(html)
    records = [parse_person(html, s, e) for s, e in rows]
    hidden = hidden_uuids(html)
    dup = _dup_person_index(records)
    for i, r in enumerate(records):
        r["is_cruft"] = (i == dup) or lv.outer_is_hidden(r["row_uuid"], hidden)
    return records


# ---- round-trip fidelity gate ---------------------------------------------

def regenerate_lossless(html):
    """Reassemble the section verbatim from its direct children — must equal the
    original exactly (proves the segment partition is lossless)."""
    _, cstart, send = section_parent(html)
    segs = segments(html)
    # rebuild cstart..send from the segment spans + the whitespace between them.
    out = [html[cstart:segs[0][0]]]
    for i, (s, e) in enumerate(segs):
        out.append(html[s:e])
        nxt = segs[i + 1][0] if i + 1 < len(segs) else send
        out.append(html[e:nxt])
    rebuilt = "".join(out)
    return html[:cstart] + rebuilt + html[send:]


def regenerate_clean(html):
    """Regenerate dropping ALL cruft person-rows (hidden display:none cards +
    the duplicate Retno). Returns the new page and the list of removed
    (start, end) row spans. Rows are excised back-to-front so offsets stay valid;
    each removed row takes the single whitespace separator that follows it, so the
    remaining siblings stay joined exactly as before."""
    records = extract(html)
    cruft = [r for r in records if r["is_cruft"]]
    if not cruft:
        return html, []
    removed = []
    new = html
    # Excise back-to-front (largest start first) to keep offsets valid.
    for r in sorted(cruft, key=lambda x: x["span"][0], reverse=True):
        s, e = r["span"]
        after = new[e:]
        ws = re.match(r"\s*", after).group(0)
        new = new[:s] + new[e + len(ws):]
        removed.append((s, e, ws))
    return new, removed


def roundtrip_diff(html):
    regen = regenerate_lossless(html)
    if regen == html:
        return True, "byte-identical"
    n = min(len(regen), len(html))
    i = next((k for k in range(n) if regen[k] != html[k]), n)
    return False, ("diverges at offset %d: orig=%r regen=%r"
                   % (i, html[i:i + 60], regen[i:i + 60]))
