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
python scripts/seed.py
python scripts/validate.py
python -m pip install -r requirements.txt
python scripts/probe_hkjc.py
```

The validator compares overlapping draw numbers, special numbers, dates,
investment totals, all tier dividends, and `winning_unit_raw / 10` against the
reference `pNu` values (tolerance `0.05`). It prints per-check match counts and
the `winning_unit_raw / pNu` ratio summary grouped by unit bet, and writes
mismatches plus draws present in only one source to
[`reports/validation.csv`](reports/validation.csv).

The probe requires `reference/marksix_query.graphql`, which is not generated
or modified by the scripts. It reads the file as UTF-8 without newline
translation, strips only its outer whitespace, and prints its SHA-256. It
sends no request unless that digest is
`aec773939e5736ed92a648cbe70ce90823f81d2221760c7b463dbd09ca0b9ace`.
When the digest matches, it submits the persisted-query request for the
previous 30 days through today in Hong Kong time, prints the HTTP status and
raw response, and compares returned draws with `data/draws.json`. The
`.gitattributes` rule disables Git text conversion for GraphQL files so query
bytes stay intact. The query source is read-only.
