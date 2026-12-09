"""test_pagecontent.py — gate for the page-editor pipeline (make-page-editor + inject-page-content).

Run:  python3 -I test_pagecontent.py

Checks (fixture: the KP-TA page, which has a hero banner twin + 12 FAQ accordions):
  1. BANNER TWIN — replacing the desktop hero image also replaces its mobile twin
     (and vice versa), even when the Save file names only one of them.
  2. REMOVE — `remove: [k]` deletes exactly FAQ item k (+ its spacer); every other
     question survives and the page's <div> balance is unchanged.
  3. REMOVE + EDITS — an edit inside a removed item is dropped; edits elsewhere apply.
  4. REMOVE GUARDS — out-of-range index and a stale removables fingerprint abort.
  5. EDITOR — the generated editor tags 12 removable FAQ items, carries the
     removables fingerprint + banner twin map, and lets banner clicks through the
     hero overlay (browser-verified separately with a real mouse click).
"""

import importlib.util
import json
import os
import re
import sys
import tempfile

REPO = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, REPO)
import pagecontent_common as pc  # noqa: E402


def _load(name, fn):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, fn))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


editor = _load("make_page_editor", "make-page-editor.py")
inject = _load("inject_page_content", "inject-page-content.py")

PAGE = os.path.join(REPO, "site/vale.com/in/indonesia/kerja-praktik-dan-penelitian-tugas-akhir.html")
BANNER = "KP+Periode+Agustus+2026-header-website.png"
TMP = tempfile.mkdtemp(prefix="pagecontent-test-")

failures = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


def src_html():
    with open(PAGE, encoding="utf-8") as fh:
        return fh.read()


def meta_for(html):
    eds = pc.scan_editables(html)
    rems = pc.scan_removables(html, eds)
    return {"page": os.path.basename(PAGE), "lang": "id", "count": len(eds),
            "type_sequence_sha": pc.type_sequence_sha(eds),
            "removables_sha": pc.removables_sha(rems),
            "source_page_sha": pc.file_sha(html)}


def run(values, remove=None, meta=None):
    html = src_html()
    data = {"_meta": meta or meta_for(html), "values": values}
    if remove is not None:
        data["remove"] = remove
    cpath = os.path.join(TMP, "content-id.json")
    with open(cpath, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    out = os.path.join(TMP, "kerja-praktik-dan-penelitian-tugas-akhir.html")
    inject.inject(cpath, PAGE, out, is_json=True)
    with open(out, encoding="utf-8") as fh:
        return fh.read()


def questions(html):
    return [re.sub(r"<[^>]+>", "", m.group(1)).strip()
            for m in re.finditer(r'data-lfr-editable-id="titulo" data-lfr-editable-type="rich-text">(.*?)</div>',
                                 html, re.S)]


def div_balance(html):
    html = pc._mask_scripts(html)  # JS bodies contain div strings that aren't markup
    return len(re.findall(r"<div\b", html)) - len(re.findall(r"</div\s*>", html))


def hero_srcs(html):
    return re.findall(r'<img class="img-(?:desktop|mobile)[^"]*" src="([^"]*)"', html)


html0 = src_html()
eds0 = pc.scan_editables(html0)
desk = next(i for i, e in enumerate(eds0) if e["hint"] == "img-desktop")
mob = next(i for i, e in enumerate(eds0) if e["hint"] == "img-mobile")
q0 = questions(html0)

print("1. banner twin")
check(pc.image_twins(html0, eds0) == {desk: mob, mob: desk}, f"twin map pairs desktop {desk} <-> mobile {mob}")
for only in (desk, mob):
    out = run({str(only): {"type": "image", "new": "new-banner.png"}})
    srcs = hero_srcs(out)
    check(len(srcs) == 2 and all(s.endswith("/new-banner.png") for s in srcs),
          f"replacing only #{only} updates both hero images -> {srcs}")
    check(BANNER not in out, f"old banner gone (replaced #{only})")

print("2. remove FAQ item")
rems0 = pc.scan_removables(html0, eds0)
check(len(rems0) == 12, f"12 removable FAQ items (got {len(rems0)})")
target = next(k for k, r in enumerate(rems0) if r["hint"].startswith("Bagaimana dengan timeline"))
out = run({}, remove=[target])
q1 = questions(out)
check(len(q1) == 11 and q0[target] not in q1, "target question removed, 11 left")
check(q1 == [q for k, q in enumerate(q0) if k != target], "other questions intact and in order")
check(div_balance(out) == div_balance(html0), "div balance unchanged")
check(len(re.findall(r"basic-component-spacer", out)) == len(re.findall(r"basic-component-spacer", html0)) - 1,
      "exactly one spacer removed with the item")
out_last = run({}, remove=[len(rems0) - 1])
check(len(questions(out_last)) == 11 and div_balance(out_last) == div_balance(html0),
      "removing the LAST item (no trailing spacer) stays balanced")

print("3. remove + edits")
inner_idx = rems0[target]["editables"][-1]   # answer text inside the removed item
other = rems0[0]["editables"][1]             # first question title
out = run({str(inner_idx): {"type": "rich-text", "inner": "SHOULD NOT APPEAR"},
           str(other): {"type": "rich-text", "inner": "Edited first question?"}}, remove=[target])
check("SHOULD NOT APPEAR" not in out, "edit inside removed item dropped")
check(questions(out)[0] == "Edited first question?", "edit outside removed item applied")

print("4. remove guards")
for bad, why in (([99], "out-of-range index"),):
    try:
        run({}, remove=bad); check(False, f"{why} aborts")
    except inject.InjectError:
        check(True, f"{why} aborts")
stale = meta_for(html0); stale["removables_sha"] = "0000000000000000"
try:
    run({}, remove=[target], meta=stale); check(False, "stale removables fingerprint aborts")
except inject.InjectError:
    check(True, "stale removables fingerprint aborts")
legacy = meta_for(html0); legacy.pop("removables_sha")
try:
    run({}, remove=[target], meta=legacy); check(False, "remove without removables fingerprint aborts")
except inject.InjectError:
    check(True, "remove without removables fingerprint aborts")
check(questions(run({}, meta=legacy)) == q0, "legacy Save file (no remove) still injects")

print("5. editor")
ed = editor.build_editor(PAGE, "id")
check(len(re.findall(r'data-gdi-removable="\d+"', ed)) == 12, "editor tags 12 removable items")
m = re.search(r"const GDI_META = (\{.*?\});", ed)
check(m and json.loads(m.group(1)).get("removables_sha") == pc.removables_sha(rems0), "editor meta carries removables_sha")
m = re.search(r"const GDI_TWINS = (\{.*?\});", ed)
check(m and json.loads(m.group(1)) == {str(desk): mob, str(mob): desk}, "editor carries banner twin map")
check(".lfr-layout-structure-item-header-interno *{ pointer-events:none" in ed,
      "editor lets banner clicks fall through the hero overlay")

print()
if failures:
    print(f"FAILED: {len(failures)} check(s)")
    sys.exit(1)
print("ALL PASS")
