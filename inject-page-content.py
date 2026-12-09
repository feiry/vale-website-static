#!/usr/bin/env python3
"""inject-page-content.py — build a page from an edited content file + a source page.

Takes the content file produced by extract-page-content.py (edited by COMMs) and a
COPY of the source page, and splices the edited values back into the editable
elements — by document-order position — leaving all chrome/footer/nav byte-identical.

Usage:
    python3 inject-page-content.py <filled-content.md> <source-page.html> -o <new-page.html>

Safety: before touching anything, it re-scans the source page and verifies the
editable count + type sequence (and, when possible, the whole-file sha) match the
content file's fingerprint. If the source drifted since extraction, it ABORTS —
position-index injection is only safe when the editable skeleton is unchanged.

Removal (visual-editor JSON only): `"remove": [k, ...]` deletes removable block k
(an FAQ/accordion item + one adjacent spacer, see pagecontent_common.scan_removables).
Guarded by the editor's `removables_sha`; edits to editables inside a removed block
are dropped.

Banner twins: replacing a hero `img-desktop` image also replaces its `img-mobile` twin
(and vice versa) unless the twin got its own new file.

Image replacement: for `image[i].new: somefile.jpg`, the new src is set to
/documents/44618/<new-page-slug>/somefile.jpg and the on-disk copy target is printed
for the operator to place (same "print, don't auto-copy" contract as intake-to-news).
"""

import os
import re
import sys

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
from pagecontent_common import (  # noqa: E402
    scan_editables, type_sequence_sha, file_sha, PageStructureError,
    image_twins, scan_removables, removables_sha,
)

_VAL_OPEN = "«VAL»"
_VAL_CLOSE = "«/VAL»"


class InjectError(Exception):
    pass


def parse_content_file(text):
    """Return (header dict, {index: {field: value}})."""
    m = re.match(r"^﻿?---\s*\n(.*?)\n---\s*\n(.*)$", text, re.DOTALL)
    if not m:
        raise InjectError("content file missing `--- header ---` block")
    hdr_block, body = m.group(1), m.group(2)
    header = {}
    for line in hdr_block.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, v = line.split(":", 1)
        header[k.strip()] = v.strip()

    values = {}  # idx -> dict of field->value

    # Split body into blocks by the "### " headers; parse key: value lines within.
    # Values may be wrapped in <<< >>> and span multiple lines.
    # Work line-by-line with sentinel-aware accumulation.
    lines = body.splitlines()
    i = 0
    keyline = re.compile(
        r'^(?P<kind>text|richtext|html|link|image)\[(?P<idx>\d+)\](?:\.(?P<field>\w+))?:\s?(?P<rest>.*)$'
    )
    while i < len(lines):
        m = keyline.match(lines[i])
        if not m:
            i += 1
            continue
        idx = int(m.group("idx"))
        kind = m.group("kind")
        field = m.group("field")  # src/alt/new/text/href for image&link; None for text/richtext/html
        rest = m.group("rest")

        # collect a possibly multi-line sentinel value
        val = rest
        if _VAL_OPEN in rest and _VAL_CLOSE not in rest:
            buf = [rest[rest.index(_VAL_OPEN) + len(_VAL_OPEN):]]
            i += 1
            while i < len(lines) and _VAL_CLOSE not in lines[i]:
                buf.append(lines[i]); i += 1
            if i < len(lines):
                tail = lines[i]
                buf.append(tail[:tail.index(_VAL_CLOSE)])
            val = "\n".join(buf)
        elif _VAL_OPEN in rest and _VAL_CLOSE in rest:
            val = rest[rest.index(_VAL_OPEN) + len(_VAL_OPEN):rest.rindex(_VAL_CLOSE)]
        else:
            # plain value (image src/alt/new/href) — strip trailing inline comment
            val = re.sub(r'\s{2,}#.*$', '', rest).strip()

        # canonical field name
        if kind in ("text", "richtext", "html"):
            field = "inner"
        values.setdefault(idx, {})[field] = val
        i += 1
    return header, values


def parse_editor_json(text):
    """Load the JSON produced by make-page-editor.py's Save button.
    Shape: {"_meta": {...fingerprint...}, "values": {"<idx>": {"type","inner"|"new"}}}
    Returns (header, values) matching parse_content_file's contract."""
    import json
    data = json.loads(text)
    meta = data.get("_meta", {})
    header = {
        "editable_count": str(meta.get("count", -1)),
        "type_sequence_sha": meta.get("type_sequence_sha", ""),
        "source_page_sha": meta.get("source_page_sha", ""),
        "removables_sha": meta.get("removables_sha", ""),
    }
    header["remove"] = [int(k) for k in data.get("remove", [])]
    values = {}
    for k, v in data.get("values", {}).items():
        idx = int(k)
        d = {}
        if v.get("type") == "image":
            if v.get("new"):
                d["new"] = v["new"]
            if "alt" in v:
                d["alt"] = v["alt"]
        elif v.get("type") == "link":
            # a link edit may carry new visible text (inner), a new URL (href), or both
            if "inner" in v:
                d["inner"] = v["inner"]
            if "href" in v:
                d["href"] = v["href"]
        else:
            if "inner" in v:
                d["inner"] = v["inner"]
        if d:
            values[idx] = d
    return header, values


def inject(content_path, source_path, out_path, image_folder=None, is_json=False):
    with open(content_path, encoding="utf-8") as fh:
        raw = fh.read()
    header, values = (parse_editor_json(raw) if is_json else parse_content_file(raw))
    with open(source_path, encoding="utf-8") as fh:
        html = fh.read()

    editables = scan_editables(html)

    # ---- drift guard --------------------------------------------------------
    exp_count = int(header.get("editable_count", -1))
    if exp_count != len(editables):
        raise InjectError(
            f"editable count mismatch: content file expects {exp_count}, "
            f"source page has {len(editables)} — the page changed since extraction. Re-extract.")
    if header.get("type_sequence_sha") != type_sequence_sha(editables):
        raise InjectError(
            "type-sequence mismatch: the source page's editable structure changed "
            "since extraction. Re-extract from the current page.")
    src_sha_now = file_sha(html)
    if header.get("source_page_sha") and header["source_page_sha"] != src_sha_now:
        print("  note: source page bytes differ from extraction time, but the editable "
              "skeleton matches — proceeding.", file=sys.stderr)

    # ---- removals -----------------------------------------------------------
    remove = sorted(set(header.get("remove") or []))
    removed_editables = set()
    removals = []
    if remove:
        removables = scan_removables(html, editables)
        if not header.get("removables_sha"):
            raise InjectError(
                "this content file asks to remove items but has no removables fingerprint "
                "(made by an older editor). Regenerate the editor and redo the removal.")
        if header["removables_sha"] != removables_sha(removables):
            raise InjectError(
                "removable-block mismatch: the page's FAQ/accordion items changed since the "
                "editor was made. Regenerate the editor.")
        bad = [k for k in remove if not 0 <= k < len(removables)]
        if bad:
            raise InjectError(f"remove index out of range: {bad} (page has {len(removables)} removable items)")
        for k in remove:
            removals.append(removables[k]["span"])
            removed_editables.update(removables[k]["editables"])

    # ---- banner twins: one replaced hero image replaces its twin too ---------
    for i, j in image_twins(html, editables).items():
        if values.get(i, {}).get("new") and not values.get(j, {}).get("new"):
            values.setdefault(j, {})["new"] = values[i]["new"]

    # slug for image destinations (from the OUTPUT filename)
    slug = os.path.splitext(os.path.basename(out_path))[0]
    image_registry = {}  # attached filename -> on-disk dest

    # ---- build edits, then apply right-to-left ------------------------------
    edits = []  # (start, end, replacement)
    for idx, e in enumerate(editables):
        v = values.get(idx)
        if not v or idx in removed_editables:
            continue
        etype = e["type"]
        if etype == "image":
            new = (v.get("new") or "").strip()
            if new:
                dest_rel = f"/documents/44618/{slug}/{new}"
                if e["src"]:
                    edits.append((e["src"][0], e["src"][1], dest_rel))
                image_registry[new] = os.path.join(
                    "site", "vale.com", "documents", "44618", slug, new)
            if e["alt"] is not None and "alt" in v:
                edits.append((e["alt"][0], e["alt"][1], v["alt"]))
        elif etype == "link":
            # inner text may arrive as `text` (markdown content file) or `inner`
            # (visual-editor JSON); accept either.
            link_inner = v.get("text", v.get("inner"))
            if link_inner is not None and e["inner"]:
                edits.append((e["inner"][0], e["inner"][1], link_inner))
            if "href" in v and e["href"]:
                edits.append((e["href"][0], e["href"][1], v["href"]))
        else:  # text / rich-text / html
            if "inner" in v and e["inner"]:
                edits.append((e["inner"][0], e["inner"][1], v["inner"]))

    # merge overlapping removal spans (removing the last item AND the one before it
    # would otherwise delete their shared spacer twice)
    merged = []
    for rs, re_ in sorted(removals):
        if merged and rs < merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], re_)
        else:
            merged.append([rs, re_])
    edits.extend((rs, re_, "") for rs, re_ in merged)
    edits.sort(key=lambda x: x[0], reverse=True)
    for s, en, rep in edits:
        html = html[:s] + rep + html[en:]

    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(html)

    return image_registry, len(edits)


def main():
    argv = sys.argv[1:]
    out = None
    if "-o" in argv:
        i = argv.index("-o"); out = argv[i + 1]; del argv[i:i + 2]
    args = [a for a in argv if not a.startswith("-")]
    if len(args) != 2 or not out:
        print("usage: python3 inject-page-content.py <content.md> <source.html> -o <new.html>",
              file=sys.stderr)
        sys.exit(2)
    content_path, source_path = args
    # A .json input (or --editor-json) is the visual-editor's Save output.
    is_json = content_path.lower().endswith(".json") or "--editor-json" in sys.argv
    try:
        reg, n = inject(content_path, source_path, out, is_json=is_json)
    except (InjectError, PageStructureError) as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    print(f"✓ injected {n} edits -> {out}")
    if reg:
        print("  place these images on disk before deploy:")
        for fn, dest in reg.items():
            print(f"    <content-folder>/{fn}  ->  {dest}")


if __name__ == "__main__":
    main()
