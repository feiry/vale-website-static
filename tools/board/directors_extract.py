"""directors_extract.py — div-tree extractor for the Directors (Direksi) pages.

Pages (EN + ID twin):
  site/vale.com/indonesia/board-of-directors.html   (lang en-US)
  site/vale.com/in/indonesia/direksi.html           (lang in-ID)

Both pages render the board as a vertical list of *person units*. A person unit
is a Liferay layout block nested two `lfr-layout-structure-item-container` levels
deep whose innermost row carries:

  - a photo column (col-lg-3) with one or more responsive <img> variants,
  - a text column (col-lg-6): <h4 component-heading> ROLE + <h2 component-heading> NAME
    + a short-bio paragraph + a "read more" link id="link-to-modal-<ns>",
  - a profile <div id="modal-<ns>"> (4-letter namespace) holding the full profile.

The card role/name and the modal role/name are duplicated inside the same unit
(one pair shown on the card, one at the top of the modal). There are 10 units,
namespaces IN ORDER: tafg mkhu hrvy xkir jqtm lqew hiol vgbg hhuc bgpw. The EN and
ID pages share the SAME namespaces in the SAME order, which is how the two
languages pair up person-for-person.

CRUFT (stale/duplicate units) dropped from the clean roster:
  - mkhu : duplicate Bernardus Irmanto as "Acting President Director" + a stale
           "Febriany Eddy" block (orphan bernardus-irmanto.png photo).
  - jqtm : duplicate Heriyanto Agung Putra.

Like the rest of this repo's page tools, we work on raw offsets and never
reserialize: a regenerated page differs from the original only by (a) whitespace
between units and (b) the deliberately dropped cruft units. The round-trip test
(`roundtrip_diff`) enforces exactly that.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import layout_visibility as lv  # noqa: E402

# ---- the per-page board structure -----------------------------------------

# Marker that sits inside the class attribute of each person's innermost row div.
ROW_MARKER = "lfr-layout-structure-item-row container"

# Full observed namespace order on the live page (document order, cruft
# included). The EN and ID pages share the SAME namespaces in the SAME order,
# which is how the two languages pair up person-for-person.
NAMESPACE_ORDER = ["tafg", "mkhu", "hrvy", "xkir", "jqtm",
                   "lqew", "hiol", "vgbg", "hhuc", "bgpw"]

# CRUFT is no longer a hand-maintained list: a unit is cruft when its OUTERMOST
# layout-structure container is hidden with display:none in the external layout
# CSS (see layout_visibility). On the live page this resolves to:
#   mkhu (dup "Acting President Director" Bernardus + stale Febriany Eddy),
#   xkir (hidden/dead Heriyanto draft — his VISIBLE card is jqtm),
#   hhuc (hidden Luke Mahony).
# The visible roster, in document order, is the canonical board order:
#   tafg Bernardus, hrvy Abu Ashar, jqtm Heriyanto, lqew Budiawansyah,
#   hiol Rizky, vgbg Asril, bgpw Slamet.
# A per-page cache so repeated calls don't refetch; keyed by the page's own
# layout-CSS href (each board page loads a different plid-specific CSS).
_HIDDEN_CACHE = {}


def hidden_uuids(html):
    """The set of hidden outer-UUID prefixes for THIS page (cached; derived from
    the page's own layout CSS, falling back to the pinned set offline)."""
    import re as _re
    m = _re.search(r'/o/layout-common-styles/main\.css[^"]*', html)
    key = m.group(0) if m else ""
    if key not in _HIDDEN_CACHE:
        _HIDDEN_CACHE[key] = lv.hidden_for_page(html)
    return _HIDDEN_CACHE[key]


def cruft_namespaces(html):
    """Namespaces whose unit is hidden (display:none outer container) — cruft."""
    hidden = hidden_uuids(html)
    return {ns for ns, s, e in find_units(html)
            if lv.outer_is_hidden(_unit_outer_uuid(html, s), hidden)}


# Back-compat alias: the OLD (partly-wrong) hand-maintained cruft set. Kept so
# nothing imports a missing name; prefer cruft_namespaces(html) which is
# visibility-driven and correct (mkhu, xkir, hhuc on the live page).
CRUFT_NAMESPACES = {"mkhu", "xkir", "hhuc"}

# A tag token: name, closing flag, and self-close flag. Attribute values that
# contain '>' are protected by consuming quoted strings.
_TAG = re.compile(r'<(/?)(\w+)((?:[^>"\']|"[^"]*"|\'[^\']*\')*?)(/?)>', re.S)


class DirectorsStructureError(Exception):
    """The directors page does not have the expected 10-unit structure."""


def _match_div(html, open_idx):
    """Given the offset of a '<div' that opens a container, return the offset just
    past its matching '</div>' (depth-balanced, quote-aware). -1 if unbalanced."""
    depth = 0
    for m in _TAG.finditer(html, open_idx):
        if m.group(2).lower() != "div":
            continue
        if m.group(1) == "/":
            depth -= 1
            if depth == 0:
                return m.end()
        elif m.group(4) != "/":
            depth += 1
    return -1


def _enclosing_div_open(html, inner_open):
    """Offset of the '<div' that opens the parent container of the div at
    inner_open (the nearest preceding '<div' whose span fully encloses it)."""
    inner_end = _match_div(html, inner_open)
    i = inner_open
    while True:
        i = html.rfind("<div", 0, i)
        if i < 0:
            return -1
        if _match_div(html, i) >= inner_end:
            return i


def find_units(html):
    """Return the ordered list of person-unit spans [(ns, start, end), ...].

    A unit is the OUTER of the two container wrappers around each person's row,
    so consecutive units are flat siblings separated only by whitespace. There
    must be exactly len(NAMESPACE_ORDER) units in the expected namespace order.
    """
    row_marks = [m.start() for m in re.finditer(re.escape(ROW_MARKER), html)]
    units = []
    for rm in row_marks:
        row_open = html.rfind("<div", 0, rm)
        inner = _enclosing_div_open(html, row_open)
        outer = _enclosing_div_open(html, inner)
        if outer < 0:
            raise DirectorsStructureError("could not climb to person-unit wrapper")
        end = _match_div(html, outer)
        if end < 0:
            raise DirectorsStructureError("unbalanced person-unit wrapper")
        ns_m = re.search(r'id="modal-([a-z]{4})"', html[outer:end])
        if not ns_m:
            raise DirectorsStructureError("person unit has no modal namespace")
        units.append((ns_m.group(1), outer, end))

    got = [u[0] for u in units]
    if sorted(got) != sorted(NAMESPACE_ORDER) or got != NAMESPACE_ORDER:
        raise DirectorsStructureError(
            "unexpected unit namespaces/order: %r != %r" % (got, NAMESPACE_ORDER))
    return units


def _unit_outer_uuid(html, start):
    """The 8-char UUID prefix of the unit's outermost layout container (the div
    at `start`). Used to decide whether the unit is hidden (cruft)."""
    m = re.search(r'data-layout-structure-item-id="([0-9a-f]{8})',
                  html[start:start + 400])
    return m.group(1) if m else ""


def visible_order(html):
    """The namespaces of VISIBLE units, in document order — the canonical board
    order (cruft/hidden units removed)."""
    cruft = cruft_namespaces(html)
    return [ns for ns, s, e in find_units(html) if ns not in cruft]


def section_span(html):
    """(start, end) byte offsets of the whole people section (first unit open to
    last unit close). Everything outside this span is page chrome, untouched."""
    units = find_units(html)
    return units[0][1], units[-1][2]


# ---- field-level parse (for the roster display + future manager seed) ------

_H_RE = re.compile(
    r'<(h[1-6])[^>]*class="component-heading[^"]*"[^>]*>(.*?)</\1>', re.S)
_IMG_RE = re.compile(r'<img\b[^>]*\bsrc="(/documents/[^"]+)"[^>]*>')
_RICHTEXT_RE = re.compile(
    r'data-lfr-editable-type="rich-text"[^>]*>(.*?)</div>', re.S)

# A modal profile field label (left column of each 2-column modal row), e.g.
# "Period in Office" / "Periode Jabatan".
_LABEL_RE = re.compile(
    r'vale-fragmento-titulo-acessivel[^>]*>(.*?)</p>', re.S)

# The Directors modal uses a uniform 9-field schema (verified across every kept
# person). Stable keys pair the EN and ID label/value across the two pages.
PROFILE_FIELD_KEYS = [
    "period_in_office", "age", "nationality", "domicile",
    "legal_basis_appointment", "education_history", "concurrent_position",
    "work_experience", "affiliate_relationship",
]
PROFILE_LABELS_EN = [
    "Period in Office", "Age", "Nationality", "Domicile",
    "Legal Basis Appointment", "Education History", "Concurrent Position",
    "Work Experience", "Affiliate Relationship",
]
PROFILE_LABELS_ID = [
    "Periode Jabatan", "Usia", "Kewarganegaraan", "Domisili",
    "Dasar Hukum Pengangkatan", "Riwayat Pendidikan", "Rangkap Jabatan",
    "Pengalaman Kerja", "Hubungan Afiliasi",
]


def _strip_tags(s):
    return re.sub(r"<[^>]+>", "", s)


def _clean(s):
    # collapse whitespace; decode the few named entities that appear in text.
    s = _strip_tags(s)
    s = (s.replace("&amp;", "&").replace("&nbsp;", " ")
          .replace("&ldquo;", "“").replace("&rdquo;", "”")
          .replace("&lsquo;", "‘").replace("&rsquo;", "’")
          .replace("&quot;", '"').replace("&#39;", "'"))
    return re.sub(r"\s+", " ", s).strip()


def parse_unit(html, ns, start, end, hidden=None):
    """Parse a person unit into a record. The card (before the modal) gives the
    canonical role/name/short-bio; the modal gives the full profile body.

    `hidden` is the page's hidden outer-UUID set (for the is_cruft flag); if None
    it is derived from the page."""
    block = html[start:end]
    modal_at = block.find('id="modal-%s"' % ns)
    card = block[:modal_at]
    modal = block[modal_at:]

    # Role + name: the card's first h4/h2 component-heading pair. The modal
    # repeats a role/name pair at its top; usually identical to the card, but a
    # few live blocks differ (e.g. one card "Vice President Director" vs modal
    # "Director"), so we capture the modal pair too for faithful round-tripping.
    headings = [(m.group(1), _clean(m.group(2))) for m in _H_RE.finditer(card)]
    role = next((t for tag, t in headings if tag == "h4" and t), "")
    name = next((t for tag, t in headings if tag == "h2" and t), "")
    modal_heads = [(m.group(1), _clean(m.group(2))) for m in _H_RE.finditer(modal)]
    role_modal = next((t for tag, t in modal_heads if tag == "h4" and t), role)
    name_modal = next((t for tag, t in modal_heads if tag == "h2" and t), name)

    # Short bio: first non-empty rich-text block in the card.
    short_bio = ""
    for m in _RICHTEXT_RE.finditer(card):
        t = _clean(m.group(1))
        if t:
            short_bio = t
            break

    # Photos (responsive variants, in order, deduped by path).
    photos, seen = [], set()
    for m in _IMG_RE.finditer(card):
        p = m.group(1)
        if p not in seen:
            seen.add(p)
            photos.append(p)

    # Full profile: each modal row is (label | value). Walk the labels in order,
    # pairing each with the next rich-text value that follows it, and key by the
    # uniform 9-field schema. We keep both the raw-HTML value (for fidelity) and a
    # cleaned text value (for display).
    labels = list(_LABEL_RE.finditer(modal))
    profile = {}
    for i, lm in enumerate(labels):
        key = (PROFILE_FIELD_KEYS[i] if i < len(PROFILE_FIELD_KEYS)
               else "field_%d" % i)
        vm = _RICHTEXT_RE.search(modal, lm.end())
        raw = vm.group(1).strip() if vm else ""
        profile[key] = {
            "label": _clean(lm.group(1)),
            "value_html": raw,
            "value_text": _clean(raw),
        }

    # Any "Update: <date>" note that trails the fields (present for some people).
    upd = re.search(r"Update:\s*([^<]+)", modal)
    update_note = _clean(upd.group(0)) if upd else ""

    return {
        "ns": ns,
        "name": name,
        "role": role,
        "role_modal": role_modal,
        "name_modal": name_modal,
        "photos": photos,
        "short_bio": short_bio,
        "profile": profile,
        "update_note": update_note,
        "outer_uuid": _unit_outer_uuid(html, start),
        "is_cruft": lv.outer_is_hidden(
            _unit_outer_uuid(html, start),
            hidden if hidden is not None else hidden_uuids(html)),
        "span": (start, end),
    }


def extract(html):
    """Ordered list of parsed person records for the page (cruft flagged)."""
    hidden = hidden_uuids(html)
    return [parse_unit(html, ns, s, e, hidden) for ns, s, e in find_units(html)]


# ---- round-trip fidelity gate ---------------------------------------------

def regenerate(html, keep_order=None):
    """Rebuild the full page from the extracted units.

    keep_order: list of namespaces (in display order) to emit. Default = every
    non-cruft namespace in its original order. Units are re-emitted VERBATIM and
    joined with the page's own inter-unit whitespace, so for the default order
    the only differences from the original page are the dropped cruft units.
    """
    units = find_units(html)
    by_ns = {ns: (s, e) for ns, s, e in units}
    sec_start, sec_end = units[0][1], units[-1][2]

    if keep_order is None:
        keep_order = visible_order(html)

    # Inter-unit separator the page uses between sibling units (whitespace only).
    sep = html[units[0][2]:units[1][1]]

    body = sep.join(html[by_ns[ns][0]:by_ns[ns][1]] for ns in keep_order)
    return html[:sec_start] + body + html[sec_end:]


def roundtrip_diff(html):
    """Regenerate with ALL namespaces kept (no drops) and confirm the result is
    byte-identical to the original — proves the extractor partitions the section
    losslessly. Returns (ok, detail)."""
    regen = regenerate(html, keep_order=NAMESPACE_ORDER)
    if regen == html:
        return True, "byte-identical"
    # Locate first divergence for diagnostics.
    n = min(len(regen), len(html))
    i = next((k for k in range(n) if regen[k] != html[k]), n)
    return False, ("diverges at offset %d: orig=%r regen=%r"
                   % (i, html[i:i + 60], regen[i:i + 60]))
