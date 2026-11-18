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

import re

from directors_extract import _match_div, _TAG  # reuse the proven div matcher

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


def parse_person(html, start, end):
    """Parse one person-row into a record."""
    blk = html[start:end]
    role = _clean(_ROLE_RE.search(blk).group(1))
    name = _clean(_NAME_RE.search(blk).group(1))
    img = _IMG_RE.search(blk)
    photo = img.group(1) if img else ""
    # Full profile = the row's rich-text block, minus the leading role/name
    # headings (the bio text that follows).
    bio = ""
    pm = _PARA_RE.search(blk)
    if pm:
        body = pm.group(1)
        body = _NAME_RE.sub("", _ROLE_RE.sub("", body), count=1)
        bio = _clean(body)
    return {"name": name, "role": role, "photo": photo,
            "bio": bio, "span": (start, end)}


def _dup_person_index(records):
    """Index of the duplicate person to drop: the second of a back-to-back pair
    with the same (name, photo). Returns None if no such dup."""
    for i in range(1, len(records)):
        a, b = records[i - 1], records[i]
        if a["name"] == b["name"] and a["photo"] == b["photo"]:
            return i
    return None


def extract(html):
    """Ordered person records, cruft (duplicate) flagged."""
    rows = person_rows(html)
    records = [parse_person(html, s, e) for s, e in rows]
    dup = _dup_person_index(records)
    for i, r in enumerate(records):
        r["is_cruft"] = (i == dup)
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
    """Regenerate dropping the duplicate person-row. Returns the new page and the
    (start, end) of the removed row so the test can verify an exact excision."""
    records = extract(html)
    dup = next((r for r in records if r["is_cruft"]), None)
    if dup is None:
        return html, None
    s, e = dup["span"]
    # Remove the dup row and the single whitespace/separator that follows it,
    # so the remaining siblings stay joined exactly as before.
    after = html[e:]
    ws = re.match(r"\s*", after).group(0)
    new = html[:s] + html[e + len(ws):]
    return new, (s, e, ws)


def roundtrip_diff(html):
    regen = regenerate_lossless(html)
    if regen == html:
        return True, "byte-identical"
    n = min(len(regen), len(html))
    i = next((k for k in range(n) if regen[k] != html[k]), n)
    return False, ("diverges at offset %d: orig=%r regen=%r"
                   % (i, html[i:i + 60], regen[i:i + 60]))
