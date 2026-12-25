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

The binary core needs Python 3.11+ and no third-party runtime packages.
Install with `python -m pip install .` in a clean environment for the library
and CLI. Keep a checkout for the example inputs, repository scripts and proofs.
Dependency
minimums describe compatibility, not a bit-for-bit numerical environment. For
published experiments, archive an environment lock, source revision, input
manifest and solver versions together with generated data.

Tests compare exact algebra against exhaustive small spaces, check known code
parameters, verify Pauli signs and invalid presentations, replay logical
witnesses, and compare bounded search with independent finite oracles. Numerical
Knill–Laflamme, channel, MILP and recovery SDP tests remain explicitly numerical. New backends should
pass the same invariant checks before timing comparisons are meaningful.

## Continuous checks

The [test workflow](../../.github/workflows/tests.yml) runs pytest and Ruff on
Python 3.11, 3.12 and 3.13 with the development, SDP and circuits extras.
On 3.12 it requires SCS and CLARABEL, all 15 recovery cases and the nine
[release examples](../start/examples.md), plus the simplex and delivery
regressions. A separate job exercises a wheel with no optional packages.

The [formal job](../../.github/workflows/formal.yml) builds the Lean package
and audits the fixtures and dependencies. Only its five-file test step sets
`QECLANG_TEST_LEAN=1`. Check all 60 cases, including 13 live Lean cases.
See the [proof guide](../../formal/README.md) for the toolchain.

## External comparisons

Use distinct clean environments for the [older adapter](../analysis/catalog/qldpc_adapter.md)
and the [locked comparison](../analysis/catalog/qldpc_050.md). The
[interoperability workflow](../../.github/workflows/interop.yml) checks the
interpreter, installed distributions and actual imports before testing.
For the older job, install as in the adapter guide. From the same shell run

```sh
"$V/bin/python" -m pytest -c pyproject.toml -ra \
  tests/test_qldpc_adapter.py tests/test_qldpc_comparison.py tests/test_published_bb_benchmark.py \
  tests/test_qldpc_050.py::test_offline_stages tests/test_qldpc_050.py::test_refusal_and_conflicts
```

Require all 47 IDs in that environment and all 152 in the locked job.
Both must pass the same 12 exchange cases. Required sets use reviewed
SHA-256 digests of sorted UTF-8 node IDs, one LF per ID. Compare collection
with complete passing setup, call and teardown events and check JUnit.
A skip, expected failure or unexpected pass cannot satisfy a required ID.
Review the full ID difference before replacing any digest.

## Local release checks

- From a clean copy run `python -m pip wheel --no-deps -w dist .`.
  Install the single wheel in a fresh environment with `--no-index --no-deps`.
  Separately install an editable checkout in another environment. From
  outside the checkout check `python -I` imports, distribution version,
  console script location, `pip check`, CLI help and the
  [Steane examples](../../README.md#try-it). Verify the wheel loads from its
  own site-packages and the editable install from the intended source tree.
  Use absolute input paths for [workflow replay and inspection](../start/first_workflow.md).
- Run the development checks above. Review documentation links, run changed
  short commands with fresh outputs and verify the pins in the
  [logical guides](../experiments/logical/README.md). Compare the full
  required ID lists, environment versions and logs in each dedicated job.
- Outside dedicated jobs expect skips for missing optional packages and
  disabled Lean calls. The locked comparison alone lacks the SDP stack.
  Ordinary CI lacks the original memory samples. For a release, holders
  of the verified [memory archive](../experiments/memory/statistical_evidence.md)
  set `QECLANG_MEMORY_ARCHIVE` to its absolute directory and require
  `test_real_archive_resealed` and `test_real_decision_conflicts` in
  `tests/test_memory_statistics.py`. Check the registration and all four
  stage pins independently. Missing records leave this check open.
- Recount historical results with the [source notes](results.md#reproduction-records).
  Record the revision, wheel hash, interpreter, dependencies, inputs, exit
  codes, warnings and individual skips. Keep generated data outside Git.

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
