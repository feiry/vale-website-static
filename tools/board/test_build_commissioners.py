"""test_build_commissioners.py — gate for the Commissioners renderer.

Run:  python3 -I tools/board/test_build_commissioners.py

Checks:
  1. IDEMPOTENCY — rebuilding from the UNEDITED seed reproduces the current CLEAN
     page (duplicate Retno removed) byte-for-byte, EN and ID.
  2. EDIT is LOCAL — editing one person's bio changes only a small region around
     that bio; row count and everyone else's bytes are preserved.
  3. ROLE / NAME edits apply.
"""

import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import commissioners_extract as cx      # noqa: E402
import build_commissioners as bc        # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EN = os.path.join(REPO, "site/vale.com/indonesia/board-of-commisioners.html")
ID = os.path.join(REPO, "site/vale.com/in/indonesia/dewan-komisaris.html")
SEED = os.path.join(REPO, "site-data/commissioners.json")


def main():
    seed = json.load(open(SEED, encoding="utf-8"))
    failures = 0

    for lang, path in [("en", EN), ("id", ID)]:
        html = open(path, encoding="utf-8").read()
        ok, detail = bc.rebuild_matches_clean(html, seed, lang)
        print("[%s] idempotency %s: %s" % ("PASS" if ok else "FAIL", lang, detail))
        failures += not ok

    html = open(EN, encoding="utf-8").read()
    clean, _ = cx.regenerate_clean(html)

    # edit one bio -> small local change, same row count, text present.
    s = copy.deepcopy(seed)
    s["people"][0]["bio_en"] = "A short replacement bio for the first person."
    r = bc.regenerate(html, s, "en")
    rows_ok = len(cx.person_rows(r)) == 15
    text_ok = "A short replacement bio for the first person." in r
    # everyone else's row bytes unchanged: compare each row's own bytes between
    # the clean page and the rebuilt page, keyed by name (spans are relative to
    # their own string, so slice each from its own source).
    base = {rec["name"]: clean[rec["span"][0]:rec["span"][1]]
            for rec in cx.extract(clean)}
    now = {rec["name"]: r[rec["span"][0]:rec["span"][1]]
           for rec in cx.extract(r)}
    # the first person's block differs; all others identical.
    changed = [n for n in base if base[n] != now.get(n)]
    local_ok = changed == ["F. S. Multhazar"]
    ok2 = rows_ok and text_ok and local_ok
    print("[%s] edit-local: rows=%d text=%s changed=%s"
          % ("PASS" if ok2 else "FAIL", len(cx.person_rows(r)), text_ok, changed))
    failures += not ok2

    # role + name edits apply.
    s = copy.deepcopy(seed)
    s["people"][2]["role_en"] = "Deputy Commissioner"
    s["people"][0]["name"] = "F. S. Multhazar Jr."
    r = bc.regenerate(html, s, "en")
    ok3 = "Deputy Commissioner" in r and "F. S. Multhazar Jr." in r
    print("[%s] role/name edit applies" % ("PASS" if ok3 else "FAIL"))
    failures += not ok3

    print()
    if failures:
        print("RESULT: %d check(s) FAILED" % failures)
        sys.exit(1)
    print("RESULT: all checks passed")


if __name__ == "__main__":
    main()
