"""layout_visibility.py — which Liferay layout-structure blocks are hidden.

The Directors/Commissioners pages carry *cruft blocks* (stale duplicates, dead
drafts) that are hidden with `display:none`. Crucially, those hide-rules live in
an EXTERNAL stylesheet (``/o/layout-common-styles/main.css``), NOT inline in the
page — so grepping the page HTML cannot tell a visible card from a hidden one.
Only the rendered browser, or that external CSS, knows.

A person's card is HIDDEN when the UUID of its OUTERMOST
``lfr-layout-structure-item`` container matches a ``display:none`` rule in that
CSS. This module provides that set of hidden outer-UUID prefixes (first 8 hex
chars, which is how we key blocks elsewhere in the board tools).

We keep a hardcoded fallback (captured 2026-11-19) so the tools work offline and
deterministically; ``refresh_from_css()`` can re-derive the set from the live
stylesheet when needed.
"""

import re
import urllib.request

# The live stylesheet that carries the per-UUID visibility rules. The query-ish
# suffix is a Liferay cache-buster; it may change, but the path is stable.
LAYOUT_CSS_URL = (
    "https://www.valeindonesia.com/o/layout-common-styles/"
    "main.css@plid=588_segmentsExperienceId=822488_"
    "t=17858217546231782219130108.css"
)

# Hidden outer-container UUID prefixes (8 hex chars). Captured from the live CSS
# on 2026-11-19 and cross-checked against the rendered pages in a browser. Used
# as the authoritative fallback; prefer refresh_from_css() when online.
HIDDEN_OUTER_UUIDS = {
    "2eb0d620", "30ce5e33", "42d3a744", "8a23759b", "9b1951d5",
    "9c169e4d", "aabe7a7e", "d4206054", "e779e7f0", "fdcbe496",
}

# Matches `.lfr-layout-structure-item-<uuid> { ... }` rule bodies.
_RULE_RE = re.compile(
    r"\.lfr-layout-structure-item-([0-9a-f-]{36})[^{}]*\{([^}]*)\}")
_DISPLAY_NONE_RE = re.compile(r"display\s*:\s*none")


def parse_hidden_uuids(css):
    """Return the set of 8-char outer-UUID prefixes with a display:none rule."""
    hidden = set()
    for m in _RULE_RE.finditer(css):
        if _DISPLAY_NONE_RE.search(m.group(2)):
            hidden.add(m.group(1)[:8])
    return hidden


_LAYOUT_CSS_HREF_RE = re.compile(
    r'href="(/o/layout-common-styles/main\.css[^"]*)"')
_SITE_ORIGIN = "https://www.valeindonesia.com"


def refresh_from_css(url=LAYOUT_CSS_URL, timeout=40):
    """Fetch the live layout CSS and return its hidden outer-UUID set. Falls back
    to HIDDEN_OUTER_UUIDS on any network/parse failure (never raises)."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        css = urllib.request.urlopen(req, timeout=timeout).read().decode(
            "utf-8", "replace")
        found = parse_hidden_uuids(css)
        return found or set(HIDDEN_OUTER_UUIDS)
    except Exception:
        return set(HIDDEN_OUTER_UUIDS)


def hidden_for_page(html, timeout=40):
    """Hidden-UUID set for a SPECIFIC page: each board page loads its OWN
    `layout-common-styles/main.css` (different ``plid``), so the display:none
    rules differ per page. We read the page's own CSS href and fetch THAT file.
    Falls back to the pinned HIDDEN_OUTER_UUIDS if the href is absent or the fetch
    fails (never raises)."""
    m = _LAYOUT_CSS_HREF_RE.search(html)
    if not m:
        return set(HIDDEN_OUTER_UUIDS)
    href = m.group(1)
    url = href if href.startswith("http") else _SITE_ORIGIN + href
    return refresh_from_css(url, timeout=timeout)


def outer_is_hidden(outer_uuid, hidden=None):
    """True if the given container UUID (full or 8-char prefix) is hidden."""
    if not outer_uuid:
        return False
    prefix = outer_uuid[:8]
    pool = HIDDEN_OUTER_UUIDS if hidden is None else hidden
    return prefix in pool
