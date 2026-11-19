"""test_build_commissioners.py — gate for the Commissioners renderer.

Run:  python3 -I tools/board/test_build_commissioners.py

Checks:
  1. IDEMPOTENCY — rebuilding from the UNEDITED seed reproduces the current CLEAN
     page (all cruft — hidden display:none cards + duplicate Retno — removed)
     byte-for-byte, EN and ID. The clean page has 10 VISIBLE commissioners.
  2. EDIT is LOCAL — editing one person's bio changes only a small region around
     that bio; row count and everyone else's bytes are preserved.
  3. ROLE / NAME edits apply.
  4. ADD / REMOVE / REORDER (structural path), with no cross-card template leak.
  5. VISIBILITY — the rebuilt page has no hidden (display:none) rows.
"""

import copy
import json
import os
import re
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

    # The clean (visible-only) page has 10 commissioners.
    N = 10

    # edit one bio -> small local change, same row count, text present.
    s = copy.deepcopy(seed)
    s["people"][0]["bio_en"] = "A short replacement bio for the first person."
    r = bc.regenerate(html, s, "en")
    rows_ok = len(cx.person_rows(r)) == N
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

    # add / remove / reorder (structural path).
    s = copy.deepcopy(seed)
    s["people"].append({
        "id": "new-comm", "name": "New Commissioner",
        "photo": "/documents/44618/1029929/NEW.png",
        "role_en": "Commissioner", "role_id": "Komisaris",
        "bio_en": "A new commissioner bio.", "bio_id": "Bio baru."})
    r = bc.regenerate(html, s, "en")
    add_ok = len(cx.person_rows(r)) == N + 1 and "New Commissioner" in r
    print("[%s] add: rows=%d" % ("PASS" if add_ok else "FAIL", len(cx.person_rows(r))))
    failures += not add_ok

    # remove an EXISTING (visible) person from the seed — Shiro Imai.
    s = copy.deepcopy(seed)
    s["people"] = [p for p in s["people"] if p["id"] != "shiro-imai"]
    r = bc.regenerate(html, s, "en")
    rm_ok = len(cx.person_rows(r)) == N - 1 and "Shiro" not in r
    print("[%s] remove: rows=%d" % ("PASS" if rm_ok else "FAIL", len(cx.person_rows(r))))
    failures += not rm_ok

    s = copy.deepcopy(seed)
    s["people"] = [s["people"][-1]] + s["people"][:-1]
    r = bc.regenerate(html, s, "en")
    first = cx._clean(re.search(r"<h2>(.*?)</h2>", r, re.S).group(1))
    # no cross-card template leak: the template person's name appears only in
    # their own card.
    leak = False
    for rec in cx.extract(r):
        blk = r[rec["span"][0]:rec["span"][1]]
        if bc._TEMPLATE_PERSON in blk and rec["name"] != bc._TEMPLATE_PERSON:
            leak = True
    reorder_ok = (first == "Marita Alisjahbana"
                  and len(cx.person_rows(r)) == N and not leak)
    print("[%s] reorder: first=%s rows=%d leak=%s"
          % ("PASS" if reorder_ok else "FAIL", first, len(cx.person_rows(r)), leak))
    failures += not reorder_ok

    # 5. visibility: the rebuilt (unedited) page has NO hidden rows.
    import layout_visibility as lv
    r = bc.regenerate(html, seed, "en")
    hidden = lv.hidden_for_page(r)
    hid = [cx.parse_person(r, s0, e0)["name"] for s0, e0 in cx.person_rows(r)
           if lv.outer_is_hidden(cx.parse_person(r, s0, e0)["row_uuid"], hidden)]
    vis_ok = not hid
    print("[%s] visibility: hidden rows=%s" % ("PASS" if vis_ok else "FAIL", hid or "NONE"))
    failures += not vis_ok

    print()
    if failures:
        print("RESULT: %d check(s) FAILED" % failures)
        sys.exit(1)
    print("RESULT: all checks passed")


if __name__ == "__main__":
    main()
