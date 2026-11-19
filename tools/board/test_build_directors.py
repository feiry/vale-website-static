"""test_build_directors.py — gate for the Directors renderer (build_directors).

Run:  python3 -I tools/board/test_build_directors.py

Checks:
  1. IDEMPOTENCY — rebuilding from the UNEDITED seed reproduces the current CLEAN
     page (cruft removed) byte-for-byte, for EN and ID.
  2. EDIT is LOCAL — changing one person's role/profile value changes only that
     person's block; every other person's block stays byte-identical.
  3. REORDER — moving a person reorders the output blocks and nothing else.
  4. REMOVE — dropping a person removes exactly that block.
"""

import copy
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import directors_extract as dx          # noqa: E402
import build_directors as bd            # noqa: E402

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
EN = os.path.join(REPO, "site/vale.com/indonesia/board-of-directors.html")
SEED = os.path.join(REPO, "site-data/directors.json")


def clean_page(html):
    return dx.regenerate(html, keep_order=dx.visible_order(html))


def output_blocks(html):
    """(ns, start, end) of each person block in a rebuilt (clean) page."""
    out = []
    for mm in re.finditer(re.escape(dx.ROW_MARKER), html):
        oi = html.rfind("<div", 0, mm.start())
        # climb to outer container (same as extractor)
        inner = dx._enclosing_div_open(html, oi)
        outer = dx._enclosing_div_open(html, inner)
        e = dx._match_div(html, outer)
        ns = re.search(r'id="modal-([a-z]{4})"', html[outer:e]).group(1)
        out.append((ns, outer, e))
    return out


def main():
    html = open(EN, encoding="utf-8").read()
    seed = json.load(open(SEED, encoding="utf-8"))
    clean = clean_page(html)
    failures = 0

    # 1. idempotency (EN + ID)
    for lang, path in [("en", EN),
                       ("id", os.path.join(REPO, "site/vale.com/in/indonesia/direksi.html"))]:
        h = open(path, encoding="utf-8").read()
        ok, detail = bd.rebuild_matches_clean(h, seed, lang)
        print("[%s] idempotency %s: %s" % ("PASS" if ok else "FAIL", lang, detail))
        failures += not ok

    # 2. edit is local: change Bernardus (tafg) role; other blocks unchanged.
    s = copy.deepcopy(seed)
    s["people"][0]["role_en"] = "Chief Executive Director"
    r = bd.regenerate(html, s, "en")
    base_blocks = {ns: clean[a:b] for ns, a, b in output_blocks(clean)}
    new_blocks = {ns: r[a:b] for ns, a, b in output_blocks(r)}
    changed = [ns for ns in base_blocks if base_blocks[ns] != new_blocks.get(ns)]
    tafg_ok = "Chief Executive Director" in new_blocks["tafg"]
    local_ok = changed == ["tafg"] and tafg_ok
    print("[%s] edit-local: changed blocks=%s, tafg updated=%s"
          % ("PASS" if local_ok else "FAIL", changed, tafg_ok))
    failures += not local_ok

    # 3. reorder: move last (bgpw) to front.
    s = copy.deepcopy(seed)
    s["people"] = [s["people"][-1]] + s["people"][:-1]
    r = bd.regenerate(html, s, "en")
    order = [ns for ns, a, b in output_blocks(r)]
    reorder_ok = order[0] == "bgpw" and set(order) == set(dx.visible_order(html))
    print("[%s] reorder: order=%s" % ("PASS" if reorder_ok else "FAIL", order))
    failures += not reorder_ok

    # 4. remove: drop Budiawansyah (lqew). Baseline visible roster is 7 → 6 left.
    s = copy.deepcopy(seed)
    s["people"] = [p for p in s["people"] if p["id"] != "budiawansyah"]
    r = bd.regenerate(html, s, "en")
    order = [ns for ns, a, b in output_blocks(r)]
    remove_ok = "lqew" not in order and len(order) == 6
    print("[%s] remove: order=%s" % ("PASS" if remove_ok else "FAIL", order))
    failures += not remove_ok

    # 5. add: a new director (no ns) gets a fresh unique namespace, a full card +
    #    modal with all 9 profile values, and no duplicate fragment ids.
    s = copy.deepcopy(seed)
    newp = {
        "id": "zzz-new", "name": "Added Director",
        "photo": "/documents/44618/9150154/ADDED.png",
        "role_en": "Director", "role_id": "Direktur",
        "bio_short_en": "A card bio.", "bio_short_id": "Bio kartu.",
        "profile": {k: {"value_en": "EN-%s" % k, "value_id": "ID-%s" % k}
                    for k in dx.PROFILE_FIELD_KEYS},
    }
    s["people"].append(newp)
    r = bd.regenerate(html, s, "en")
    new_ns = s["people"][-1]["ns"]
    blocks = output_blocks(r)
    frags = re.findall(r'id="fragment-([0-9a-f-]{36})"', r)
    # locate the new block and check all 9 profile values present in it.
    nb = None
    for ns, a, b in blocks:
        if ns == new_ns:
            nb = r[a:b]
    vals_ok = nb is not None and all("EN-%s" % k in nb for k in dx.PROFILE_FIELD_KEYS)
    # the new (templated) block must be VISIBLE — its outer container uuid must
    # NOT be in the hidden set (the old template was Heriyanto's HIDDEN block).
    import layout_visibility as lv
    new_outer = re.search(r'data-layout-structure-item-id="([0-9a-f]{8})', nb).group(1) if nb else ""
    vis_ok = nb is not None and not lv.outer_is_hidden(new_outer, dx.hidden_uuids(html))
    # baseline visible roster is 7 → adding one new director = 8 blocks.
    add_ok = (len(blocks) == 8 and "Added Director" in r
              and 'id="link-to-modal-%s"' % new_ns in r
              and len(frags) == len(set(frags)) and vals_ok and vis_ok)
    print("[%s] add: blocks=%d new_ns=%s all9=%s uniq_frag=%s visible=%s"
          % ("PASS" if add_ok else "FAIL", len(blocks), new_ns, vals_ok,
             len(frags) == len(set(frags)), vis_ok))
    failures += not add_ok

    print()
    if failures:
        print("RESULT: %d check(s) FAILED" % failures)
        sys.exit(1)
    print("RESULT: all checks passed")


if __name__ == "__main__":
    main()
