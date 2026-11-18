#!/usr/bin/env python3
"""build-board.py — regenerate a board's EN + ID pages from its people.json.

Drives the board renderers from the one bilingual seed, writing the two language
pages of a board. Directors and Commissioners use separate renderers (different
page markup); this is the single entry point for both.

Usage:
  python3 build-board.py directors      [--seed site-data/directors.json] [-n]
  python3 build-board.py commissioners  [--seed site-data/commissioners.json] [-n]

  -n / --dry-run : build in memory and report what WOULD change per page (byte
                   delta + whether a person was added/removed/reordered), without
                   writing any file. Always run this first.

Without --dry-run the regenerated pages overwrite the mirror pages in site/. The
deploy to dev/prod is a separate, manual step (upload the 4 changed blobs); this
tool never touches the network.

Fidelity contract: rebuilding from the UNEDITED seed reproduces the current CLEAN
page (cruft removed) byte-for-byte — enforced by the board renderer's idempotency
gate. Any larger diff on a dry-run means the seed changed, which is the point.
"""

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "tools", "board"))

import directors_extract as dx          # noqa: E402
import build_directors as bd            # noqa: E402
import commissioners_extract as cx      # noqa: E402
import build_commissioners as bc        # noqa: E402


def _clean_directors(html):
    return dx.regenerate(html, keep_order=[n for n in dx.NAMESPACE_ORDER
                                           if n not in dx.CRUFT_NAMESPACES])


def _clean_commissioners(html):
    clean, _ = cx.regenerate_clean(html)
    return clean


BOARDS = {
    "directors": {
        "seed": "site-data/directors.json",
        "pages": {
            "en": "site/vale.com/indonesia/board-of-directors.html",
            "id": "site/vale.com/in/indonesia/direksi.html",
        },
        "render": bd.regenerate,
        "clean": _clean_directors,
    },
    "commissioners": {
        "seed": "site-data/commissioners.json",
        "pages": {
            "en": "site/vale.com/indonesia/board-of-commisioners.html",
            "id": "site/vale.com/in/indonesia/dewan-komisaris.html",
        },
        "render": bc.regenerate,
        "clean": _clean_commissioners,
    },
}


def _assign_directors_namespaces(seed, pages):
    """Give every new director (no `ns`) a fresh 4-letter namespace BEFORE
    rendering, so the EN and ID pages place the person with the SAME namespace.
    Mutates the seed people in place."""
    en_html = open(os.path.join(HERE, pages["en"]), encoding="utf-8").read()
    used = {ns for ns, s, e in dx.find_units(en_html)} | {"dial", "cont", "edit"}
    used |= {p["ns"] for p in seed["people"] if p.get("ns")}
    for p in seed["people"]:
        if not p.get("ns"):
            p["ns"] = bd._fresh_ns(used)
            used.add(p["ns"])


def build_pages(cfg, seed, dry_run, board):
    if board == "directors":
        _assign_directors_namespaces(seed, cfg["pages"])

    results = []
    for lang, relpath in cfg["pages"].items():
        path = os.path.join(HERE, relpath)
        original = open(path, encoding="utf-8").read()
        regen = cfg["render"](original, seed, lang)

        clean = cfg["clean"](original)
        noop = (regen == clean)
        delta = len(regen) - len(original)
        results.append({
            "lang": lang, "path": relpath, "regen": regen,
            "noop_vs_clean": noop, "byte_delta": delta,
            "orig_len": len(original), "new_len": len(regen),
        })

    if not dry_run:
        for r in results:
            with open(os.path.join(HERE, r["path"]), "w", encoding="utf-8") as f:
                f.write(r["regen"])
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("board", choices=sorted(BOARDS))
    ap.add_argument("--seed", default=None)
    ap.add_argument("-n", "--dry-run", action="store_true")
    args = ap.parse_args()

    cfg = BOARDS[args.board]
    seed_path = os.path.join(HERE, args.seed or cfg["seed"])
    seed = json.load(open(seed_path, encoding="utf-8"))

    results = build_pages(cfg, seed, args.dry_run, args.board)

    print("board=%s  people=%d  seed=%s  %s"
          % (args.board, len(seed["people"]), os.path.relpath(seed_path, HERE),
             "(dry-run)" if args.dry_run else "(WROTE pages)"))
    for r in results:
        tag = ("no-op vs clean page" if r["noop_vs_clean"]
               else "CHANGED (Δ%+d bytes)" % r["byte_delta"])
        print("  %-3s %-45s  %s" % (r["lang"], r["path"], tag))
    if args.dry_run:
        print("\nDry-run only — no files written. Re-run without -n to write the "
              "pages, then deploy the changed blobs to dev.")


if __name__ == "__main__":
    main()
