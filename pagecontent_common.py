"""pagecontent_common.py — shared editable-content scanner for the page-content tools.

Used by extract-page-content.py and inject-page-content.py so both walk a page's
editable elements the SAME way (identical ordering and byte offsets). Keeping this
in one module is what makes the extract→inject round-trip lossless.

A Vale/Liferay page marks its editable content with `data-lfr-editable-type="..."`
attributes inside a single `id="main-content"` region. This scanner finds each such
element in document order and records the byte span of its editable payload:
  - text / rich-text / html / link : the INNER content (between `>` and the matching
    close tag). `link` also exposes its `href` attribute span.
  - image                          : the `src` and `alt` attribute value spans.

We work on raw bytes/offsets and never reserialize the HTML — the 500 KB pages must
stay byte-identical outside the specific spans we choose to change.
"""

import re
import hashlib

EDITABLE_TYPES = {"text", "rich-text", "html", "link", "image"}

# Void elements never have a separate close tag.
_VOID = {"img", "br", "hr", "input", "source", "meta", "link"}

_MAIN_RE = re.compile(r'id="main-content"')
# One editable element: capture the tag name and the attribute-carrying opening tag.
_EDITABLE_RE = re.compile(
    r'<(?P<tag>[a-zA-Z0-9]+)(?P<attrs>[^>]*\sdata-lfr-editable-type="(?P<etype>[a-z-]+)"[^>]*)>'
)
_ATTR_RE = lambda name: re.compile(r'\s' + name + r'="(?P<val>[^"]*)"')

# An <a ...> opening tag — used to auto-detect a link that WRAPS an editable image
# (e.g. a poster that links out). Such anchors are rarely marked editable in Liferay,
# but COMMs needs to edit where the poster points, so we expose their href automatically.
_ANCHOR_OPEN_RE = re.compile(r'<a\b(?P<attrs>[^>]*)>', re.IGNORECASE)


class PageStructureError(Exception):
    """The page doesn't have the expected single main-content region."""


def find_main_content(html):
    """Return (start, end) byte offsets of the main-content region to scan.

    start = just after the main-content opening tag's `>`.
    end   = end of the file (footer chrome lives after, but editables only appear
            inside the content area; the region bound is enforced by only accepting
            editables and by the fingerprint — see the module docstring). We bound at
            the LAST `</div>` before the footer copyright block when present, else EOF.
    """
    m = _MAIN_RE.search(html)
    if not m:
        raise PageStructureError('no id="main-content" found')
    if _MAIN_RE.search(html, m.end()):
        raise PageStructureError('multiple id="main-content" found')
    start = html.index(">", m.end()) + 1
    # Bound before the footer fragment if we can find it (keeps stray editables in
    # footer/menus out); otherwise scan to EOF (editables past content are rare).
    foot = html.find('lfr-layout-structure-item-footer', start)
    end = foot if foot != -1 else len(html)
    return start, end


def _match_close(html, tag, after):
    """Return the offset where the inner content ends (start of the matching close
    tag) for an element of `tag` whose opening tag ended at `after`. Handles nesting
    of same-tag children by depth counting."""
    open_re = re.compile(r'<' + tag + r'(?:\s[^>]*)?>', re.IGNORECASE)
    close_re = re.compile(r'</' + tag + r'\s*>', re.IGNORECASE)
    depth = 1
    pos = after
    while depth:
        no = open_re.search(html, pos)
        nc = close_re.search(html, pos)
        if nc is None:
            raise PageStructureError(f"unterminated <{tag}> at {after}")
        if no is not None and no.start() < nc.start():
            depth += 1
            pos = no.end()
        else:
            depth -= 1
            pos = nc.end()
            if depth == 0:
                return nc.start()
    return pos


def scan_editables(html):
    """Return an ordered list of editable descriptors within main-content.

    Each descriptor is a dict:
      { "type": <etype>, "tag": <tagname>,
        "inner": (s, e)          # for text/rich-text/html/link: inner-content span
        "src":   (s, e),         # for image: src value span
        "alt":   (s, e) or None, # for image: alt value span
        "href":  (s, e) or None, # for link: href value span
        "hint":  <short label>   # human context (from id / nearby heading text)
      }
    Spans are (start, end) byte offsets into `html`.
    """
    cstart, cend = find_main_content(html)
    out = []
    for m in _EDITABLE_RE.finditer(html, cstart, cend):
        etype = m.group("etype")
        tag = m.group("tag").lower()
        attrs = m.group("attrs")
        attrs_off = m.start("attrs")
        desc = {"type": etype, "tag": tag, "inner": None, "src": None,
                "alt": None, "href": None, "hint": ""}

        # element-id hint
        idm = _ATTR_RE("data-lfr-editable-id").search(attrs)
        desc["hint"] = idm.group("val") if idm else ""

        if etype == "image" or tag in _VOID:
            # Auto-expose the URL of an <a> that WRAPS this image (poster-style link),
            # unless that anchor is already a marked-editable link (then the regex above
            # emits it separately and we must not double-count). Emit the synthetic link
            # descriptor BEFORE the image so document order (and thus index numbering)
            # stays identical between the editor and the injector.
            if etype == "image":
                link_desc = _wrapping_anchor_link(html, m.start(), out, cstart)
                if link_desc is not None:
                    out.append(link_desc)
            for name in ("src", "alt", "href"):
                am = _ATTR_RE(name).search(attrs)
                if am:
                    desc[name] = (attrs_off + am.start("val"), attrs_off + am.end("val"))
        else:
            inner_start = m.end()
            inner_end = _match_close(html, tag, inner_start)
            desc["inner"] = (inner_start, inner_end)
            if etype == "link":
                am = _ATTR_RE("href").search(attrs)
                if am:
                    desc["href"] = (attrs_off + am.start("val"), attrs_off + am.end("val"))
        out.append(desc)
    return out


def _wrapping_anchor_link(html, img_tag_start, already, cstart):
    """If the editable <img> whose tag starts at `img_tag_start` is directly wrapped by an
    <a ...> (only inert wrappers like <picture> in between, no intervening </a>), return a
    synthetic `link` descriptor for that anchor's href span. Else return None.

    Guards:
      - skips if the anchor has data-lfr-editable-type (already emitted by the main scan),
      - skips if the anchor has no href,
      - skips if we already emitted a link for this same anchor (shared image twins).
    """
    # nearest <a ...> opening tag before the image
    am = None
    for am in _ANCHOR_OPEN_RE.finditer(html, cstart, img_tag_start):
        pass  # keep the last (closest) one
    if am is None:
        return None
    gap = html[am.end():img_tag_start]
    # the anchor must still be OPEN at the image: no </a> and no other <a> between them
    if "</a>" in gap or "<a" in gap:
        return None
    attrs = am.group("attrs")
    if "data-lfr-editable-type" in attrs:
        return None  # already a marked editable link; don't duplicate
    hm = _ATTR_RE("href").search(attrs)
    if not hm:
        return None
    attrs_off = am.start("attrs")
    href_span = (attrs_off + hm.start("val"), attrs_off + hm.end("val"))
    # de-dupe: an identical href span already emitted (shouldn't happen, but be safe)
    for d in already:
        if d.get("href") == href_span:
            return None
    idm = _ATTR_RE("data-lfr-editable-id").search(attrs)
    return {"type": "link", "tag": "a", "inner": None, "src": None, "alt": None,
            "href": href_span, "hint": (idm.group("val") if idm else "image-link")}


def type_sequence(editables):
    return ",".join(e["type"] for e in editables)


def type_sequence_sha(editables):
    return hashlib.sha256(type_sequence(editables).encode("utf-8")).hexdigest()[:16]


def file_sha(html):
    return hashlib.sha256(html.encode("utf-8")).hexdigest()[:16]


# ---- banner twins -------------------------------------------------------------
# Hero banners ship as TWO editable <img>s with the same picture: `img-desktop`
# (d-none d-md-block) and `img-mobile` (d-md-none). The editor only shows one at a
# time, so replacing "the banner" must replace both or phones keep the old one.
_TWIN_IDS = ("img-desktop", "img-mobile")


def image_twins(html, editables):
    """Return {index: twin_index} for desktop/mobile hero image pairs (both directions).
    A pair = an `img-desktop` image immediately followed (next editable) by an
    `img-mobile` image."""
    twins = {}
    for i in range(len(editables) - 1):
        a, b = editables[i], editables[i + 1]
        if (a["type"] == "image" and b["type"] == "image"
                and a["hint"] == _TWIN_IDS[0] and b["hint"] == _TWIN_IDS[1]):
            twins[i], twins[i + 1] = i + 1, i
    return twins


# ---- removable blocks (FAQ / accordion items) ----------------------------------
# Each FAQ row is one `lfr-layout-structure-item-expansivel` wrapper, usually followed
# by a `basic-component-spacer` sibling. Removing a row deletes the wrapper plus ONE
# adjacent spacer (the following one, else the preceding one) so no double gap remains.
_EXPANSIVEL_RE = re.compile(r'<div class="lfr-layout-structure-item-expansivel\b[^>]*>')
_SPACER_RE = re.compile(r'\s*<div class="lfr-layout-structure-item-basic-component-spacer\b[^>]*>')
_SCRIPT_BODY_RE = re.compile(r'(<script\b[^>]*>)(.*?)(</script\s*>)', re.DOTALL | re.IGNORECASE)


def _mask_scripts(html):
    """Blank script bodies (same length) so `<div` strings inside JS can't skew
    div-depth matching. Offsets stay valid against the original html."""
    return _SCRIPT_BODY_RE.sub(lambda m: m.group(1) + " " * len(m.group(2)) + m.group(3), html)


def _div_end(masked, open_end):
    """Offset just past the `</div>` closing the div whose opening tag ended at open_end."""
    close_start = _match_close(masked, "div", open_end)
    return masked.index(">", close_start) + 1


def scan_removables(html, editables=None):
    """Return an ordered list of removable blocks within main-content:
      { "span": (s, e),        # bytes to delete (block + one adjacent spacer)
        "block": (s, e),       # the item wrapper alone
        "editables": [i, ...], # indexes of editables inside the block
        "hint": <question/title text> }
    """
    if editables is None:
        editables = scan_editables(html)
    cstart, cend = find_main_content(html)
    masked = _mask_scripts(html)
    out = []
    for m in _EXPANSIVEL_RE.finditer(masked, cstart, cend):
        bstart, bend = m.start(), _div_end(masked, m.end())
        span = None
        nxt = _SPACER_RE.match(masked, bend)
        if nxt:
            span = (bstart, _div_end(masked, nxt.end()))
        else:
            # trailing item: take the spacer that ends right before it, if any
            last = None
            for last in _SPACER_RE.finditer(masked, cstart, bstart):
                pass  # keep the closest one before the block
            if last is not None:
                sp_start = last.start() + len(last.group(0)) - len(last.group(0).lstrip())
                sp_end = _div_end(masked, last.end())
                if masked[sp_end:bstart].strip() == "":
                    span = (sp_start, bend)
        inside = [i for i, e in enumerate(editables)
                  if bstart < _editable_pos(e) < bend]
        hint = ""
        for i in inside:
            e = editables[i]
            if e["inner"] and e["hint"] == "titulo":
                hint = re.sub(r"<[^>]+>", "", html[e["inner"][0]:e["inner"][1]]).strip()
                break
        out.append({"span": span or (bstart, bend), "block": (bstart, bend),
                    "editables": inside, "hint": hint})
    return out


def _editable_pos(e):
    span = e["inner"] or e["src"] or e["href"]
    return span[0] if span else -1


def removables_sha(removables):
    """Fingerprint of the removable skeleton: which editables each block owns."""
    sig = ";".join(",".join(map(str, r["editables"])) for r in removables)
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:16]
