# Directors & Commissioners self-service update template — design

**Date:** 2026-11-18
**Requested by:** COMMs (Agustinus Feiry) — "buatkan request template untuk update halaman
direksi dan komisaris: menghapus & menambahkan orang + profilnya, termasuk mengatur urutannya."
**Trigger:** a live board change to reflect now (RUPSLB 18 Nov 2026 — Basrie Kamba in as
Director + Chief Sustainability/Corporate Affairs Officer eff 1 Dec 2026, Sahid Junaidi in
as Commissioner; Jasman Panjaitan out; Budiawansyah resigned as Director) **and** a reusable
tool for future changes.

## Guiding constraint (non-negotiable)

**No redesign.** The page design, layout, styling, cards, and modals stay exactly as they
are today. The tool only changes *who* is on each page, their profiles, and their order,
and it emits the page's **own existing per-person markup**, block-for-block. A regenerated
page differs from today's only in people / profile / order — never in layout or classes.

## Pages (4 — EN + ID twin per board)

| Board | EN page | ID page |
|-------|---------|---------|
| Direksi (Directors) | `site/vale.com/indonesia/board-of-directors.html` (en-US) | `site/vale.com/in/indonesia/direksi.html` (in-ID) |
| Dewan Komisaris (Commissioners) | `site/vale.com/indonesia/board-of-commisioners.html` (misspelled "commisioners", as live) | `site/vale.com/in/indonesia/dewan-komisaris.html` |

Mirror == live as of 2026-11-18 (byte sizes matched on fetch).

## Key structural finding — the two boards use DIFFERENT markup

- **Directors**: each person = `<h4 class="component-heading">`ROLE + `<h2 class="component-heading">`NAME
  + short-bio paragraph + square photo (two responsive `<img>` variants) + "read more"
  link (`id="link-to-modal-<ns>"`) → modal (`id="modal-<ns>"`, 4-letter ns). ~10 modal slots live.
- **Commissioners**: no `component-heading` tags for names; a different component (photos
  `/documents/44618/1029929/BoC_<Name>.png` & `/1830223/boc-<name>.png`, roles as plain text).

⟹ Two separate managers + two board-specific renderers, each mirroring its own page.

## Pages are messy (feature, not just cleanup)

Live Directors page still carries stale/duplicate blocks (Febriany Eddy — gone; an "Acting
President Director" variant; duplicate Heriyanto blocks; Budiawansyah — resigned). Full
regeneration from a clean seed removes this cruft.

## Decisions (brainstorm 2026-11-18)

1. **Full regeneration from a data file** (not surgical in-place ops). The in-place editor
   (`inject-page-content.py`) refuses add/remove/reorder by design (count + type-sequence
   guard), so regeneration is the only model that supports the request. Reuses the page's
   own block markup as template → no redesign.
2. Full profile (modal) = **restricted rich-text** (paragraphs + bold + bullet lists only),
   same inline-modal reader experience. Stored structured, not raw HTML, so the build
   controls exactly what markup reaches the page.
3. Photos = **in-form upload** (COMMs picks image in the manager; embedded in the export;
   build/deploy writes it to the board's blob folder and wires the card). Build normalizes
   size/format and rejects oversized files.
4. **Two separate managers**, one per board. "Follow the existing page" — the site keeps
   them as separate pages with different markup.
5. Bilingual = **one record per person** carrying both EN + ID fields (shared name + photo;
   per-language role / short bio / full profile). One submission regenerates BOTH the EN and
   ID page of that board → the two languages can't drift.

## Data model

One ordered JSON per board (`site-data/directors.json`, `site-data/commissioners.json`).
Array order = display order (reorder = reorder the array).

```jsonc
{
  "id": "bernardus-irmanto",            // stable slug → photo name + modal namespace
  "photo": "CEO_Bernardus+Irmanto.png", // filename in the board's blob folder
  "name": "Bernardus Irmanto",          // shared across languages
  "role_en": "President Director",
  "role_id": "Direktur Utama",
  "bio_short_en": "…",  "bio_short_id": "…",     // card blurb
  "profile_en": [ {para|bold|list …} ], "profile_id": [ … ]  // restricted rich-text → modal
}
```

Modal namespace and `/documents/44618/<folder>/<photo>` path are derived from `id` at build
time (matching existing conventions); COMMs never sees these internals.

## The three pieces

1. **Manager** (`make-directors-manager.py` / `make-commissioners-manager.py`): generates a
   self-contained `.html` COMMs double-clicks (like `vacancy-manager.html`). Loads the current
   `people.json`, shows editable cards: add / remove / drag-reorder / edit (name, role EN+ID,
   short bio EN+ID, restricted-rich-text profile EN+ID, photo). "Save changes" downloads an
   updated `people.json` with photos embedded. **Stateful** → after each deploy, re-copy the
   regenerated manager into OneDrive `_Templates/` (same discipline as the vacancy manager).
2. **Build** (`build-board.py`): validate `people.json`, write new photos to
   `site/vale.com/documents/44618/<folder>/`, regenerate the people section of both language
   pages from the board's own block template. Idempotent; page chrome untouched.
3. **Deploy** (GDI): drift-check → dev → Feiry approval → prod → commit the `people.json`
   data file (source of truth, like documents.json) → move request to Done-Deployed.

## Fidelity safety net — golden extraction + round-trip test

For each board: parse the live people section into records; build the block template from a
real person's full card+modal with variable parts slotted out (every class, wrapper, and
responsive-image variant kept as-is); then **regenerate from the extracted records and diff
against the original** — the only allowed differences are whitespace and the deliberately
dropped stale blocks. Anything else = template bug, fixed before shipping. This guarantees no
accidental redesign. Extracted roster for each board is shown to Feiry for confirmation before
it becomes the baseline.

## Scope guard (v1, YAGNI)

People / profile / order only. No new fields, no cross-board moves, no cropping UI, no
search/filter. First real run = apply the RUPSLB board change.

## Next steps

1. Extract current roster per board → confirm with Feiry.
2. Build block templates + round-trip tests.
3. Build managers + `build-board.py`.
4. First run: RUPSLB board change → dev → approval → prod.
