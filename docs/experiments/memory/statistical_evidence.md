# Check block failure rates from individual trials

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

How often did a decoder deliver a valid, logically correct answer?
This study fixes one policy for perfect syndromes and a different policy
for three rounds of circuit extraction. A refusal costs a failure in both.
The unit is a whole block. The [order-63 presentations](../order_63/ordered_evidence.md)
have 30 logical qubits on the target and 28 on A2. Neither experiment
reserves a common subset of 28, estimates a threshold or tests other codes
drawn from the same family.

## Run from the checkout

The [driver](../../../scripts/memory_statistics.py) takes its conditions
from a [fixed design](../../../scripts/memory_study/design.json). The
canonical design has SHA-256
`8cfc4bfeb4a3957f487d1e69f8a23c01e16251d6cb660a6a05312fc23b9c8929`.
Generation checks the versions of CPython 3.12.12, NumPy 2.5.5, SciPy
1.18.1, Numba 0.68.1 and Stim 1.16.0 used here. These packages are
available together in the [comparison environment](../../../constraints/qldpc-0.5.0.txt).
The experiment does not use qldpc. Use a fresh output directory.

```sh
set -e
out=results/memory-study
mkdir -p "$out"
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export NUMBA_CACHE_DIR="$PWD/$out/cache"
driver=scripts/memory_statistics.py
python -I -B -S "$driver" register > "$out/design.json"
h=$(python -I -B "$driver" produce history "$out")
python -I -B -S "$driver" inspect history "$out" --digest "$h" > "$out/history.json"
```

Check the historical rows against [BB72](paired.md) and
[A2 versus target](../order_63/decoding.md) before proceeding.
Stop on disagreement. Each later stage checks its predecessors.
Keep the printed digests outside the archive. Do not compute the
expected digest from the evidence being inspected.

```sh
f=$(python -I -B "$driver" produce holdout "$out" --digest "$h")
p=$(python -I -B "$driver" produce pilot "$out" --digest "$f")
python -I -B -S "$driver" inspect pilot "$out" --digest "$p" > "$out/pilot.json"
```

The pilot is complete in its own right. For the separate confirmation,
first check the controls and estimate cost from `pilot/timing.jsonl`.
Use the larger of the two Z, 0.001 pilot decode times divided by 128.
Multiply by 20,000 and a safety factor of 1.5. Proceed only at or below
7,200 seconds. A technical interruption ends the run. Preserve partial
files for diagnosis and exclude them from inference.

The local cost check requires a complete LF-terminated log in design
order, from `prepared` through twelve `complete` events to `archived`.
Elapsed time must increase. All times must be positive finite numbers,
excluding booleans. Each condition needs its duration plus sampling,
decoding and archiving times. Only noisy conditions include the reference
BP time. This admits a run locally without authenticating its clock.

```sh
c=$(timeout 7200 python -I -B "$driver" produce confirm "$out" --digest "$p")
printf '%s\n' "$h" "$f" "$p" "$c"
python -I -B -S "$driver" inspect confirm "$out" --digest "$c" > "$out/checked.json"
```

Always check the exit code. Discard partial stdout on failure. A rerun
may have different bytes, especially across Stim builds, SIMD targets or
sampling batch sizes. Reviewing saved shots and generating new ones are
separate operations.

## Endpoints and uncertainty

Each completed batch requires requested = completed = D + R + I + L + S.
In order these mean deliberate discard, decoder refusal, invalid output,
valid logical failure and success. There is no postselection or per-shot
timeout. The primary failure rate is `1 − S/N`. Read D/N, R/N and I/N in
`rates`. The conditional rate `L/(L+S)` is null with no valid outputs.
`weights` counts valid shots by number of erroneous logical positions.
Divide each `errors_by_bit` entry by L+S for the corresponding frame
position. Logical bits within a shot share one observation.

Intervals assume fixed sample sizes and independent, identically
distributed shots within a condition. Historical rows use the original
Wilson and paired four-tail Chernoff calculations. Fresh single-arm
Wilson intervals are descriptive at 95%. For a family of m new contrasts,
form two two-sided Clopper–Pearson intervals at confidence
`1 − 0.05/(2m)` each. Subtract opposite endpoints. In paired trials
use counts of failures unique to each arm over all pairs. In independent
shots use the two arm failure counts over their respective totals. The
union bound gives at least 95% simultaneous coverage within that family.

The practical margin is 0.005. For right minus left, an interval wholly
below −0.005 favors the right arm and one wholly above 0.005 favors the
left arm. Only an interval wholly inside the margin supports practical
equivalence for that endpoint. Other comparisons remain unresolved.
Pilot differences are exploratory regardless of interval.

## Shared physical errors

For each physical site `random.Random(seed)` draws `random() < p` and,
on success, `randrange(1, 4)` for X, Z or Y. Both arms receive the same
physical Pauli. Each decoder sees only its own perfect syndromes.
BB72 changes even rows by adding the following odd row in both sectors
and keeps the original frame. The two 126-site codes retain all original
checks in manifest order and use their own frames. Both sectors use
normalized min-sum with prior 2p/3, scale 0.8, damping zero, clip 50 and
30 iterations, then OSD0 on nonconvergence. The augmented matrix limits
are 2,628 and 8,001 bits respectively.

The seven historical tables reproduced the linked counts and rounded
intervals, with zero refusals. At p = 0.05 each 64-pair identity run
agreed on every decision. The published A2 and target controls use
2097641 and 2097659. Separate controls also use the BB72 seed 196613
on each code. Zero and stabilizer corrections succeeded, a logical
correction failed logically and a wrong syndrome gave I.

For every fresh seed take the first eight SHA-256 bytes of the ASCII
string `master|key` as an unsigned big-endian integer. Use master 12200
for capacity, including four fresh identity controls. For circuit batches
append `|batch` with the zero-based decimal batch index. The literal keys,
seed table and budgets are in the design. There is no pooling across
historical, held-out, pilot or confirmation streams.

The table gives held-out joint counts in the order both succeed, right
alone fails, left alone fails, both fail. Each failure here was logical.
The difference is right minus left. BB72 compares changed to original
rows (m = 3). The other family compares target to A2 (m = 4).

| Pair | p | N | Joint counts | Difference |
| --- | ---: | ---: | --- | ---: |
| BB72 | 0.01 | 1,000 | 999, 0, 1, 0 | −0.001 |
| BB72 | 0.03 | 1,000 | 965, 14, 3, 18 | +0.011 |
| BB72 | 0.05 | 1,000 | 841, 57, 24, 78 | +0.033 |
| Order 63 | 0.01 | 2,000 | 2000, 0, 0, 0 | 0 |
| Order 63 | 0.03 | 2,000 | 1974, 5, 14, 7 | −0.0045 |
| Order 63 | 0.05 | 2,000 | 1699, 91, 59, 151 | +0.016 |
| Order 63 | 0.07 | 2,000 | 1179, 140, 134, 547 | +0.003 |

Only order 63 at p = 0.01 met the equivalence criterion, with interval
approximately [−0.00288, 0.00288]. All other differences were unresolved.
In particular BB72's stabilizer space survived the row change while its
decoder decisions differed on individual errors.

## Independent circuit shots

Use the [sequential known-state circuit](sequential_evidence.md) for
three rounds. Each of the five channels has total probability p per
location, including the full set of 15 nonidentity two-qubit branches at
a CX. Idle noise and leakage are omitted. The 0.001 case binds the original
E4 packet. For 0.0001 only the five rates change. Recompile the strict
DEM, retain all hyperedges and recheck branch probabilities and responses
before reusing the event indices. All four strict conversion flags stay
false. The only sample source is the actual Stim circuit detector sampler.
The DEM supplies the decoder graph and priors.

The decoder sees 441 detectors and the model, with no access to observable
truth. It uses the same min-sum settings with DEM column probabilities
and no fallback. Limits are one million variables, one million checks and
ten million edges. A serial Numba loop specializes the existing BP updates
to these positive-LLR graphs without pins or singleton checks. It preserves
edge order and uses compensated binary64 sums without fast math. For the
first nonzero detector sample on each pilot graph, the full final word,
status and iteration must agree with the original BP implementation.

Four noiseless controls (master 12203) gave 32 zero detector and observable
records each. Synthetic controls exercise a hidden flip, an inconsistent
detector and a correction injected for a single physical response.
The pilot (12201) uses 128 shots per cell, m = 4. The parallel schedule
has no implementation or evidence here. Its eight cells are missing.

| Basis | Per-location p | Target refusals | A2 refusals |
| --- | ---: | ---: | ---: |
| X | 0.0001 | 16 | 14 |
| X | 0.001 | 101 | 108 |
| Z | 0.0001 | 22 | 17 |
| Z | 0.001 | 99 | 100 |

Confirmation (12202) fixes Z readout at p = 0.001, m = 1. Each arm uses
five repetitions of 2,000 shots, each with 15 calls of 128 and one of
80, using distinct seeds. The comparison is target minus A2. It measures
the observable block in this basis only.

| Arm | Shots | Refused | Succeeded | Service failure (95% Wilson) |
| --- | ---: | ---: | ---: | --- |
| Target | 10,000 | 7,563 | 2,437 | 75.63% [74.77%, 76.47%] |
| A2 | 10,000 | 7,529 | 2,471 | 75.29% [74.43%, 76.13%] |

**The difference remains unresolved** at +0.34 percentage points with
conservative interval [−1.60, +2.28] percentage points. All recorded
circuit failures in both stages were nonconvergences. No logical error
was observed among valid answers. This conditional observation excludes
about three quarters of the confirmation shots. A more reliable service
would have to address those refusals.

The final index digest for this run was
`8528994149d0b8be541bb389d4fbfff2a7e3c3a95db626a673b8f3ed6f9c7cde`.
Generated archives are separate from the checkout.

## Offline evidence boundary

The separate `qeclang.memory.trials.v1` index commits to the design,
previous index, requests, per-batch accounting, raw file hashes and
statistics. Canonical ASCII JSON uses sorted keys, compact separators and
finite numbers. Each zero-based trial is one such object plus LF. Limits
are 262,144 bytes per index, 32,768 bytes per trial and 2,000 trials per
file. Only the frozen grid is admitted. The reader rejects extra fields,
duplicate keys, reordered rows, missing batches and changed commitments.

For capacity the reader regenerates physical errors, checks the ordered
matrices and frame, and compares syndrome and logical tests with direct
GF(2) row reduction. For circuits it derives the linear dependencies of
the detector and observable definitions from the checked measurement
indices. Relative flips obey the same homogeneous parity equations.
In either basis the target has 15 independent relations and A2 has 14.
The strict event map must have the same column space. Every real shot,
including a refusal, must satisfy all these relations. The deliberately
inconsistent detector control has its own expected verdict outside the
shot counts.

The reader evaluates `Hf` and `Lf` on the reported decision word. A failed
final iterate at 30 steps with unmatched syndrome counts as R and has no
prediction. Truth and accepted prediction determine the logical error.

Across the entire chain, repeated visible inputs to a deterministic
decoder must agree on the decision word, iteration count and status,
and for circuits also the prediction. Capacity comparisons use the
ordered code, sector, prior, settings and just that sector's syndrome.
Fixed corrections are separate controls. Circuit comparisons use the
model including column probabilities, settings and detector string.
Different hidden truths can give different outcomes for the same decision.
The reader stores at most 111,472 pairs of SHA-256 digests for inputs
and decisions, rejecting overflow. It rebuilds counts and intervals,
inverting binomial tails directly. Statistical comparisons allow absolute
error 2e−10.

The reader needs only the checkout, the archive and a trusted final digest.
These consistency checks cannot prove which program generated a sample,
that the decoder ran, or that reported times and randomness are genuine.
A party able to replace both the archive and the trusted commitment could
substitute a different internally consistent experiment.

To run the additional resealing and repeated-input tests on the recorded
streams, point `QECLANG_MEMORY_ARCHIVE` at the original study directory
containing the four stages. The tests edit only private copies and depend
on the specific recorded trial indices.

```sh
QECLANG_MEMORY_ARCHIVE="$out" python -m pytest -q tests/test_memory_statistics.py
```
