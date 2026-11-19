"""test_directors_roundtrip.py — fidelity gate for the Directors extractor.

Run:  python3 -I tools/board/test_directors_roundtrip.py

Proves two things for BOTH the EN and ID directors page:

  1. LOSSLESS PARTITION — regenerate keeping all 10 units in original order is
     byte-identical to the original page. (The div-tree walk isolates each
     person unit with zero slop.)

  2. CLEAN ROSTER — regenerate dropping the cruft namespaces (every unit whose
     outer container is display:none-hidden in the layout CSS: mkhu, xkir, hhuc)
     differs from the original ONLY by removing those units (plus the whitespace
     that joined them). No other byte changes — so the clean roster is a faithful
     de-crufted copy, not a redesign.

  3. VISIBILITY — no KEPT (visible) unit's outer container is in the hidden set.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import directors_extract as dx  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PAGES = {
    "EN": os.path.join(REPO, "site/vale.com/indonesia/board-of-directors.html"),
    "ID": os.path.join(REPO, "site/vale.com/in/indonesia/direksi.html"),
}


def _spans_of(html, namespaces):
    units = {ns: (s, e) for ns, s, e in dx.find_units(html)}
    return [units[ns] for ns in namespaces]


def check_lossless(html):
    ok, detail = dx.roundtrip_diff(html)
    return ok, detail


def check_clean_roster(html):
    """The only diff vs the original must be the removal of the cruft (hidden)
    units — classified by CSS visibility, not a hand-maintained list."""
    cruft = dx.cruft_namespaces(html)
    clean = [ns for ns in dx.NAMESPACE_ORDER if ns not in cruft]
    regen = dx.regenerate(html, keep_order=clean)

    # Build what we EXPECT by deleting each cruft unit + its trailing separator
    # from the original, operating back-to-front so offsets stay valid.
    units = dx.find_units(html)
    by_ns = {ns: (s, e) for ns, s, e in units}
    sep = html[units[0][2]:units[1][1]]
    expected = html
    for ns in sorted(cruft, key=lambda n: by_ns[n][0], reverse=True):
        s, e = by_ns[ns]
        # remove the unit and the separator that follows it (the cruft units are
        # never last, so a trailing separator always exists).
        assert expected[e:e + len(sep)] == sep, "separator mismatch after %s" % ns
        expected = expected[:s] + expected[e + len(sep):]

    if regen == expected:
        return True, "only cruft (hidden) units %s removed" % sorted(cruft)
    n = min(len(regen), len(expected))
    i = next((k for k in range(n) if regen[k] != expected[k]), n)
    return False, ("unexpected diff at %d: expected=%r regen=%r"
                   % (i, expected[i:i + 60], regen[i:i + 60]))


def check_visible(html):
    """No kept (non-cruft) unit's outer container is hidden."""
    import layout_visibility as lv
    hidden = dx.hidden_uuids(html)
    bad = [r["ns"] for r in dx.extract(html)
           if not r["is_cruft"] and lv.outer_is_hidden(r["outer_uuid"], hidden)]
    if bad:
        return False, "kept units are HIDDEN: %s" % bad
    return True, "all kept units visible"


def main():
    failures = 0
    for lang, path in PAGES.items():
        html = open(path, encoding="utf-8").read()
        print("=== %s  %s ===" % (lang, os.path.relpath(path, REPO)))

        ok1, d1 = check_lossless(html)
        print("  [%s] lossless partition: %s" % ("PASS" if ok1 else "FAIL", d1))
        failures += not ok1

        ok2, d2 = check_clean_roster(html)
        print("  [%s] clean roster diff:  %s" % ("PASS" if ok2 else "FAIL", d2))
        failures += not ok2

        ok3, d3 = check_visible(html)
        print("  [%s] kept units visible: %s" % ("PASS" if ok3 else "FAIL", d3))
        failures += not ok3

        records = dx.extract(html)
        kept = [r for r in records if not r["is_cruft"]]
        print("  units=%d  kept=%d  dropped=%d"
              % (len(records), len(kept),
                 len(records) - len(kept)))
        print()

    if failures:
        print("RESULT: %d check(s) FAILED" % failures)
        sys.exit(1)
    print("RESULT: all checks passed")


if __name__ == "__main__":
    main()
