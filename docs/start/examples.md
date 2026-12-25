# Runnable examples by task

[Documentation](../README.md) / [Getting started](README.md)

[Install the core](README.md#install-the-core) and keep the virtual environment
active. Run commands from the repository root in a POSIX shell. Only the last
two sections need extra packages. The scripts require the checkout. For tests and linting, see
[development setup](../project/development.md).

Create a directory for generated files. Rerunning a command replaces its
output files, except for the SQLite study, which resumes.

```sh
mkdir -p output/examples
```

## Export a code and read it back

```sh
qeclang inspect --code steane
qeclang export --code steane output/examples/steane.json
qeclang inspect --input output/examples/steane.json
```

Both profiles should show seven physical qubits and one logical qubit.
Open the JSON file to see which qubits each X or Z check acts on.
The [coordinate conventions](../foundations/api.md) start at qubit zero.

## Compare distance methods

```sh
qeclang distance --code five --max-weight 3
qeclang distance --code steane --method portfolio --heuristic-seed 7
```

The five-qubit stabilizer code gives one Pauli distance, three. Steane
gives separate X and Z distances, both three. In the
[distance portfolio](../analysis/distance/portfolio.md), enumeration
supplies the lower bound and a verified logical witness supplies the upper bound.

## Build a hypergraph product in Python

Run this block in a Python session to combine two repetition checks.

```python
from qeclang.constructions import hypergraph_product, repetition_check
from qeclang.analysis import css_distance, css_logicals, css_profile

code = hypergraph_product(repetition_check(3), repetition_check(4))
assert (code.n, code.k) == (18, 1)
assert code.to_chain_complex().betti_numbers[1] == code.k
print(css_profile(code))
print(css_logicals(code))
print(css_distance(code, "x", max_weight=3, max_candidates=100_000))
```

The X search gives `weight_limit` with bounds `[4, 6]`. The first script
below also computes the Z distance, exactly three. Since the X distance
is at least four, the full CSS distance is three.

```sh
python examples/structured_codes.py
python examples/sparse_lifted.py
```

The first also gives a bicycle code with `n = 18`, `k = 4` and both
distances four. The second decodes a sparse lifted product with 248 sites,
124 X rows, 93 Z rows and 682 check nonzeros. A true `syndrome_matched`
means the correction reproduces the observed syndrome. Logical recovery
requires an additional check on the residual error.

## Generate a program or reuse a bound

```sh
python examples/toric_distance_program.py 5 > output/examples/toric.json
python examples/reuse_upper.py
```

The first command writes a program with outputs `x_distance`, `z_distance`
and `distance` in that order. Generation alone proves no distance. The
second checks an X upper bound of three with zero new search candidates.

## Estimate memory failure rates

```sh
qeclang simulate --code steane --probability 0.01 --trials 1000 --seed 7
qeclang simulate --code toric --size 5 --decoder bp-osd0 --probability 0.01 --trials 100 --seed 7
```

Each trial uses independent depolarizing noise, perfect syndrome measurements
and one correction cycle. Compare `decoder_failures` with `logical_failures`.
Read `confidence_interval` even if no failures occur. See
[decoding methods](../decoding/methods.md) for the assumptions behind each decoder.

## Carry a witness through a qubit permutation

```sh
qeclang run examples/programs/transport.json > output/examples/transport-run.json
qeclang run examples/programs/transport.json --replay output/examples/transport-run.json
qeclang run examples/programs/transport.json --inspect output/examples/transport-run.json
```

Replay should return `"matches": true`. Inspection of the
[transport program](../../examples/programs/transport.json) verifies an X
distance **upper bound** of three before and after relabeling. To check both
bounds, follow the [Steane proof tutorial](first_workflow.md).

## Analyze a family at several lift sizes

```sh
python examples/family_analysis.py --lifts 3 7 --manifest output/examples/family.json
qeclang family output/examples/family.json --lift 31 --backend abelian
```

The script saves one family manifest. Its two records share the manifest
fingerprint and give `(n,k)` of `(24,3)` and `(56,7)`.
At lift 31 the abelian backend finds `n = 248` and `k = 31`.
[Family analysis](../constructions/families.md) explains the backend limits.

## Sample candidates and audit a separate study

```sh
qeclang search --orders 3 3 --terms 3 --trials 10 --seed 7 > output/examples/search.jsonl
```

Each line describes one bicycle candidate with its checks, search limits and
distance results. Different trials may describe equivalent codes.

```sh
qeclang study output/examples/study.sqlite3 --trials 20 --strategy mutate --seed 7
qeclang study-audit output/examples/study.sqlite3 --trial 0 > output/examples/trial-0-audit.json
```

This [resumable study](../experiments/search/studies.md) generates its own
cyclic candidates. Increase `--trials` to extend the total with the same
configuration and runtime. In the [audit](../experiments/search/audit.md),
look under `comparison`. Trial zero has `k = 0`, so both sectors report
`no_logicals` and have no finite distance.

## Time construction and syndrome calculations

```sh
python scripts/benchmark.py --sizes 3 5 10 20 > output/examples/benchmark.jsonl
python scripts/benchmark_sparse.py --size 1000 --degree 3 --seed 7 > output/examples/sparse.jsonl
```

The first file separates toric construction time from profile calculation.
The second compares sparse and packed syndrome products, checks that they
agree and times belief propagation. Timings depend on the machine and load.

## Sample a noisy circuit with Stim

```sh
python -m pip install -e '.[circuits]'
python examples/circuit_memory.py
qeclang circuit-memory --code steane --basis z --rounds 3 --trials 100 --seed 7 \
  --two-qubit-error 0.001 --measurement-error 0.001 --fallback osd0 \
  --stim-output output/examples/memory.stim
```

The script runs X then Z with seed seven and 100 trials per basis. Check
the failure counts and intervals separately for the two models. The CLI
below the script runs a separate Z experiment. Inspect `memory.stim` for
the extraction schedule. The reported failure rate
applies to a known state measured in the Z basis after three rounds.
See [circuit assumptions](../experiments/memory/circuits.md) for fault locations.

## Optimize recovery under amplitude damping

```sh
python -m pip install -e '.[sdp]'
python examples/recovery_sdp.py --noise amplitude_damping
python examples/recovery_sdp.py --noise phase_flip --probabilities 0 0.1 --solver SCS
```

Both runs use the identity encoding. The SCS phase-flip run should give
primal and dual objectives near 1 and 0.9, respectively for the two inputs.
The first run uses three damping probabilities.
At probability 0.1 the estimated entanglement fidelity is about 0.9493.
Check the primal and dual objectives, their gap and the residuals together.
[Recovery optimization](../foundations/channels/recovery.md) explains the
numerical tolerances and when extracting a channel requires a repair policy.
