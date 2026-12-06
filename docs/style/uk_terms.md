# UK-terminology style guide

Bluewatch is a UK emergency-services simulator. User-facing strings
(incident titles, call transcripts, radio templates, UI labels) use
UK English and UK dispatch terminology. The
`tests/test_uk_terminology_audit.py` audit greps `src/`, `data/`
and `docs/` for the entries below and fails on any hit outside the
allowlist.

## Vocabulary to prefer

| US-ism             | UK form                                 |
|--------------------|-----------------------------------------|
| `9-1-1` / `911`    | `999`                                   |
| `ambulance driver` | `paramedic` / `ambulance technician`    |
| `cop` / `cops`     | `officer` / `officers`                  |
| `fire truck`       | `fire appliance` / `pump` / `aerial`    |
| `gas station`      | `petrol station`                        |
| `highway cop`      | `traffic officer`                       |
| `night stick`      | `baton`                                 |
| `paramedics (adj)` | `paramedic` (singular)                  |
| `patrol car`       | `response car` / `patrol vehicle`       |
| `precinct`         | `station` / `division`                  |
| `sheriff`          | n/a — not used                          |
| `trunk` (of a car) | `boot`                                  |

## Disallowed tokens

The audit test fails on any occurrence of these exact tokens (case
insensitive, word-bounded). Code comments and docstrings count —
if a technical term must appear, mention it indirectly or add the
file to the allowlist in the audit test with a one-line reason.

- `9-1-1`
- `911` (standalone, not inside a four-digit number like `9911`)
- `ambulance driver`
- `fire truck`
- `gas station`
- `night stick`
- `cops`
- `nightstick`
- `precinct`

## Allowlisted paths

- Anything under `docs/style/` (this doc itself names the tokens).
- `tests/test_uk_terminology_audit.py` (names the tokens by
  design).

## Preferred spellings

British spellings everywhere outside a Python identifier:
`colour`, `centre`, `defence`, `manoeuvre`, `realise`, `organise`,
`analyse`, `metre`, `tonne`. Python identifiers follow upstream
library names (`color=` on Qt widgets stays).
