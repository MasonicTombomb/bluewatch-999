# Contributing to Bluewatch 999

Thanks for your interest — small, well-scoped contributions are very welcome.
Bluewatch 999 is a solo-maintained project, so please read the few notes below
before you start on anything bigger than a bug fix.

## Before you open a PR

- Open (or find) an issue first for anything beyond a small fix. It saves
  wasted work if the direction isn't right for the roadmap.
- Keep the change focused. One PR per concern.
- Use one of the [issue templates](.github/ISSUE_TEMPLATE/) rather than a
  blank issue so we have the context we need.

## Development setup

```bash
git clone https://github.com/MasonicTombomb/bluewatch-999.git
cd bluewatch-999
uv sync
```

Run the quality gates before pushing:

```bash
uv run ruff check
uv run mypy src
uv run pytest
```

## Style

- Python 3.12+, type-hinted, formatted by `ruff`.
- Follow existing patterns (event bus, service protocols under `core/`,
  module folders under `modules/`). See the roadmap for the architecture.
- Prefer editing existing files over adding new ones.
- Comments only where the *why* is non-obvious.

## Data / YAML contributions

Vehicles, stations, call scripts and other game content live under `data/`.
Add new entries by following the existing schema — tests under `tests/`
validate most of these catalogues, so run `pytest` to catch mistakes.

## Licensing of contributions

Bluewatch 999 is released under the
[PolyForm Noncommercial License 1.0.0](LICENSE). By opening a pull request
you agree that:

1. Your contribution is offered to the project under the same PolyForm
   Noncommercial 1.0.0 terms, **and**
2. Copyright in the merged work remains with the project owner, who may
   re-license the combined codebase (including your contribution) under
   separate commercial terms.

If that doesn't work for you, please don't open a PR — raise an issue to
discuss instead.

## Reporting bugs and requesting features

Use the GitHub issue templates — "Bug report", "Feature request", or
"Other / question / discussion". For security issues, see
[`SECURITY.md`](SECURITY.md).
