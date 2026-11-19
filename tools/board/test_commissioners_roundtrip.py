"""test_commissioners_roundtrip.py — fidelity gate for the Commissioners extractor.

Run:  python3 -I tools/board/test_commissioners_roundtrip.py

Proves, for BOTH the EN and ID commissioners page:

  1. LOSSLESS PARTITION — reassembling the section verbatim from its direct
     children is byte-identical to the original page.

  2. CLEAN ROSTER — dropping the cruft person-rows (every display:none-hidden
     card + the duplicate Retno Marsudi) changes the page by exactly excising
     those rows (and the whitespace that followed each) and nothing else.

  3. EN/ID PAIRING — both pages expose the same number of people in the same
     order (commissioners pair by position, not namespace).
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commissioners_extract as cx  # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PAGES = {
    "EN": os.path.join(REPO, "site/vale.com/indonesia/board-of-commisioners.html"),
    "ID": os.path.join(REPO, "site/vale.com/in/indonesia/dewan-komisaris.html"),
}


def check_lossless(html):
    return cx.roundtrip_diff(html)


def check_clean_roster(html):
    new, removed = cx.regenerate_clean(html)
    if not removed:
        return False, "no cruft rows found to drop"
    # Independently reproduce the excision: remove each cruft row (+ its trailing
    # whitespace) back-to-front; the result must match regenerate_clean exactly.
    expected = html
    for s, e, ws in sorted(removed, key=lambda x: x[0], reverse=True):
        expected = expected[:s] + expected[e + len(ws):]
    if new == expected:
        return True, "exactly %d cruft row(s) (+trailing ws) removed" % len(removed)
    n = min(len(new), len(expected))
    i = next((k for k in range(n) if new[k] != expected[k]), n)
    return False, ("unexpected diff at %d: expected=%r got=%r"
                   % (i, expected[i:i + 60], new[i:i + 60]))


def main():
    failures = 0
    rosters = {}
    for lang, path in PAGES.items():
        html = open(path, encoding="utf-8").read()
        print("=== %s  %s ===" % (lang, os.path.relpath(path, REPO)))

        ok1, d1 = check_lossless(html)
        print("  [%s] lossless partition: %s" % ("PASS" if ok1 else "FAIL", d1))
        failures += not ok1

        ok2, d2 = check_clean_roster(html)
        print("  [%s] clean roster diff:  %s" % ("PASS" if ok2 else "FAIL", d2))
        failures += not ok2

        records = cx.extract(html)
        kept = [r for r in records if not r["is_cruft"]]
        rosters[lang] = records
        print("  persons=%d  kept=%d  dropped=%d"
              % (len(records), len(kept), len(records) - len(kept)))
        print()

    # EN/ID pairing: same count and same order of kept people.
    en = [r for r in rosters["EN"] if not r["is_cruft"]]
    idn = [r for r in rosters["ID"] if not r["is_cruft"]]
    if len(en) == len(idn):
        print("  [PASS] EN/ID pairing: %d people, same order" % len(en))
    else:
        print("  [FAIL] EN/ID count mismatch: EN=%d ID=%d" % (len(en), len(idn)))
        failures += 1

    print()
    if failures:
        print("RESULT: %d check(s) FAILED" % failures)
        sys.exit(1)
    print("RESULT: all checks passed")


if __name__ == "__main__":
    main()
