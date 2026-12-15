# Development

[Documentation](../README.md) / [Project](README.md)

## Local checks

Run the development checks in a virtual environment from the repository root.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev,sdp,circuits]'
python -m pytest
python -m ruff check .
git diff --check
```

The core is dependency-free; NumPy/SciPy, CVXPY/SCS, and Stim are optional backends.
The separate external-comparison CI job installs the pinned `qldpc` extra on
Python 3.12 and checks binary CSS interchange against the upstream library.
CI runs the complete development checks on Python 3.11, 3.12 and 3.13. Dependency
minimums describe compatibility, not a bit-for-bit numerical environment. For
published experiments, archive an environment lock, source revision, input
manifest and solver versions together with generated data.

Tests compare exact algebra against exhaustive small spaces, check known code
parameters, verify Pauli signs and invalid presentations, replay logical
witnesses, and compare bounded search with independent finite oracles. Numerical
Knill–Laflamme, channel, MILP and recovery SDP tests remain explicitly numerical. New backends should
pass the same invariant checks before timing comparisons are meaningful.

## Maintain the documentation

[Documentation](../README.md) is a tree of Markdown guides. A reader
should be able to enter through any page and find the related methods,
examples and validation records.

- Put a new guide under the closest topic. Add a short task description
  and a relative link in its directory's `README.md`. New directories
  have their own `README.md` linked from the parent.
- Include a link back to the section below the page title. Keep the path
  to the documentation home visible on nested pages.
- Resolve links relative to the page. Run examples from the repository
  root unless a guide specifies another directory. Give the commands
  that create any untracked inputs.
- Keep results with their assumptions and reproduction commands. Link
  completed work from the [results guide](results.md) and keep open
  questions on the [roadmap](roadmap.md).
- When moving a page, update its incoming links, its own relative links
  and any paths in the report sources.

Run the documentation checks without a site generator or network access.

```sh
python -m pytest -q tests/test_documentation.py
```

These tests check inline local Markdown links, heading fragments and
navigation in both directions. Check external references and run changed
examples separately.

## Report

The report sources are split across `report/sections/` and use public references
in `report/bibliography.bib`. Build in an ignored directory using a TeX distribution
with pdfLaTeX and BibTeX. The [report instructions](../../report/README.md)
include commands for both the design report and the order-63 note.
Keep generated PDFs, auxiliary files and downloaded papers out of Git.

## Changes and experiments

Keep algebra, code definitions, constructions, algorithms, and experiment
orchestration in separate modules. Maintain explicit coordinate conventions.
Do not change matrix bases silently where physical weights matter. Validate
shape, field, commutation and phase obligations at representation boundaries.
Keep exact bounds, numerical solver evidence, and conjectures distinct in APIs
and documents.

Use conventional commit subjects such as `feat(algebra): ...`, `test(distance):
...`, and `docs(research): ...`. Explain implementation tradeoffs in commit
messages. Commit reproducible inputs and scripts; put generated data in
`results/`, build artifacts in `build/`, and optional downloaded references in
`references/`. Check `.gitignore` and staged changes before committing. Public
DOI/arXiv links, not paths into a local cache, belong in tracked citations.
