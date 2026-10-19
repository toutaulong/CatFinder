# Smoke test — retrieval download reliability

This is the standard release gate for the retrieval pipeline. It answers one
question: *"does CatFinder reliably download open-access full text?"* — and it
measures that over a corpus that is actually machine-archivable.

## Why a dedicated corpus

Not every OA source can be fetched over plain HTTP. Live testing (2026-10) shows:

| Source | Downloadable? | Why |
|---|---|---|
| arXiv (`arxiv.org`) | ✅ yes | direct `pdf` URL + static abs page with `citation_pdf_url` |
| PMC / institutional repositories with static HTML | ✅ yes | static `citation_pdf_url` meta |
| DOAJ journals (MDPI, PLOS, BMC, …) | ✅ mostly | static landing with `citation_pdf_url` |
| Wiley (`onlinelibrary.wiley.com`) | ❌ no | Cloudflare managed challenge (`cf-mitigated: challenge`) |
| ChemRxiv (`chemrxiv.org`) | ❌ no | Cloudflare managed challenge |
| ACS (`pubs.acs.org`), AAAS (`science.org`), RSC | ❌ no | publisher bot walls |
| bioRxiv / medRxiv | ❌ no | Cloudflare managed challenge |
| Zenodo (new UI) | ❌ no | JS-rendered SPA — no static PDF link, and OpenAlex gives no `pdf_url` |

A "newest + OA-only" search for a broad keyword therefore surfaces a lot of
Cloudflare-protected preprints (ChemRxiv/Wiley) and JS-rendered Zenodo deposits,
which a static-HTTP archiver cannot download. That is a property of the corpus,
not a defect in the ladder. To make the gate meaningful, test against a corpus
that is downloadable and report the bot-wall cases separately.

## Recommended test config

In **New task**:

- **Keywords**: a field whose OA is arXiv/repository-backed — e.g. a single
  line per term, comma-separated. (Avoid chemistry keywords, which surface
  ChemRxiv/Wiley.)
- **Open-access only**: ✅
- **Exclude datasets (articles & preprints only)**: ✅ — this adds the
  OpenAlex `type:article|preprint` filter.
- **Discovery source order**: default
- **Retrieval source order**: default
- **Weight — age/metric/citations**: ignore (or leave defaults)
- **Delay (ms)**: 0
- **Limit (articles)**: 20

## Expected result

- `downloaded` ≥ 8/10 of the **non-bot-blocked** articles.
- Bot-wall cases are now reported separately (not as failures): the run summary
  and the monitor show `downloaded` / `failed` / `blocked`, and a bot-blocked
  article carries `download_status = blocked`, `fail_reason = challenge_page`.
- Diagnostics (`/diagnostics/text`) include a `bot_blocked=` count and per-attempt
  `outcome=challenge reason=cf_challenge` lines.

## Verified baseline

Direct ladder run against 10 real arXiv preprints (`PreprintsSource` → ladder,
live network): **9/10 downloaded** (1 404). This is the expected behaviour for a
downloadable corpus and is the number the gate should reproduce.
