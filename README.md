# Number Analysis

Phase 1 prepares a local, normalized draw dataset, checks it against a second
reference source, and includes a standalone diagnostic probe for HKJC's
GraphQL endpoint. The probe is not part of the data-generation or validation
flow.

## Data sources

- [`reference/data.js`](reference/data.js): `window.DRAWS_DATA` from
  [hklamsir/marksix](https://github.com/hklamsir/marksix). The seeder reads this
  committed input without modifying it.
- [`reference/marksix_query.graphql`](reference/marksix_query.graphql): exact
  persisted-query source from
  [hklamsir/marksix](https://github.com/hklamsir/marksix/blob/main/pipline/marksix_query.graphql).
  It is read-only and has Git text conversion disabled.
- [`reference/all.json`](reference/all.json): independent comparison data from
  [icelam/mark-six-data-visualization](https://github.com/icelam/mark-six-data-visualization).
  The validator reads this committed input without modifying it.

The generated dataset includes draws dated 2002-07-04 or later and is sorted
by date ascending. `data/meta.json` records its generation time, count, first
and last draw numbers, and source path.

## Generated draw schema

Each entry in `data/draws.json` contains:

| Field | Description |
| --- | --- |
| `draw_no` | Draw identifier, such as `25/134`. |
| `date` | Draw date in `YYYY-MM-DD` format. |
| `numbers` | The six main numbers, sorted as integers. |
| `special` | Special number as an integer. |
| `snowball` | `null`, or an object with `code`, `name_en`, and `name_zh`; unavailable names/codes are `null`. |
| `unit_bet` | Unit bet from the draw's pool. |
| `total_investment` | Total investment from the draw's pool. |
| `jackpot` | Jackpot from the draw's pool. |
| `prizes` | Seven entries, each with `tier`, `dividend`, and the source `winners` value preserved as `winning_unit_raw`. |

Snowball Chinese names are copied from `snowball_name` when present. The
seeder checks number validity and uniqueness, special-number separation,
unique draw IDs, and the presence of all seven prize tiers.

## Run

Use Python 3.12. The generation and validation scripts use only the standard
library; the diagnostic probe requires `requests`.

```powershell
python -m pip install -r requirements.txt
python scripts/seed.py
python scripts/validate.py
python scripts/probe_hkjc.py
python scripts/update.py
python scripts/build_site_data.py
```

The validator compares overlapping draw numbers, special numbers, dates,
investment totals, all tier dividends, and `winning_unit_raw / 10` against the
reference `pNu` values (tolerance `0.05`). It prints per-check match counts and
the `winning_unit_raw / pNu` ratio summary grouped by unit bet, and writes
mismatches plus draws present in only one source to
[`reports/validation.csv`](reports/validation.csv).

The shared client requires `reference/marksix_query.graphql`, which is not
generated or modified by the scripts. It reads the file as UTF-8 without
newline translation, strips only its outer whitespace, and verifies its
SHA-256 before sending any request:
`aec773939e5736ed92a648cbe70ce90823f81d2221760c7b463dbd09ca0b9ace`.
The diagnostic probe fetches the previous 30 days through today in Hong Kong
time, prints returned draws, and compares them with `data/draws.json`. The
`.gitattributes` rule disables Git text conversion for GraphQL files so query
bytes stay intact. The query source is read-only.

## Automatic updates

`scripts/update.py` fetches the inclusive 45-day range ending on today's Hong
Kong date. It accepts only draws with the observed final status `Result` and
all seven prize tiers, then upserts by draw number without deleting historical
draws. Pending or incomplete draws are logged and skipped. Draw and metadata
files are rewritten only when their serialized contents change; an unchanged
run exits successfully.

The `Update Mark Six draws` workflow runs daily at **15:00 UTC** and **16:30
UTC** (23:00 HKT and 00:30 HKT the following day) and can also be started with
`workflow_dispatch` from the repository's Actions tab. It commits changes
only under `data/`, using `data: update draws <last_draw>`.

To run an update manually, install `requirements.txt` and run
`python scripts/update.py`. Client failures (query hash mismatch, network
errors after up to three attempts with backoff, non-200 HTTP response, or
GraphQL errors) and invalid draw data fail the command and workflow. The action
logs the error; fix the underlying query/API/data issue and rerun it manually
if appropriate. Pending draws are not failures because they are skipped until
the result and all prize dividends are available.

## Static analysis page

`python scripts/build_site_data.py` validates the normalized draw data, checks
that tier 7 has one fixed dividend in both the HK$5 and HK$10 unit-bet eras,
then writes the compact `docs/data.min.json` browser dataset and
`reports/repeats.md`. The repeat report includes exact repeated combinations,
closest draw pairs, overlap counts, and tier 4–7 dividend counts by unit bet.

The static page in `docs/` uses only its bundled CSS, JavaScript, and
`data.min.json`; it makes no external data requests. To preview it locally,
run `python -m http.server 8000 --directory docs` and open
`http://localhost:8000/`. The page presents historical comparison and
combinatorial statistics only; it does not predict results or provide betting
advice. Expected-return estimates use HK$10-era average dividends for tiers
1–3 only across draws with both a nonzero dividend and a nonzero winning unit;
tiers 4–7 use their verified fixed dividends. The tier matching and expected
return checks for draw 26/127 are available at `/test.html`.

The scheduled/manual update workflow builds the browser dataset and repeat
report after updating `data/`, then commits changes under `data/`,
`docs/data.min.json`, and `reports/` together.
