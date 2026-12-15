# Certifying the lightest binary correction

[Documentation](../../README.md) / [Decoding](../README.md) / [Minimum corrections](README.md)

Given a binary matrix H, a measured syndrome s and a candidate e, a
successful certificate proves **He = s and wt(e) ≤ wt(f) for every f
with Hf = s**. This is a global statement about the entire binary
syndrome class. It is independent of how the candidate was found.
Several minima may exist. Logical recovery, joint Pauli weight and
code distance are separate questions.

## Reproduce a 126-site minimum

For the X component use Hz and the syndrome sz. For the Z component
use Hx and sx. The following X example comes from
[trial 8 at 7% noise](../../experiments/order_63/coverage_decoding.md#a-changed-recovery).
Producing its prices uses the optional numeric dependencies. Checking
the saved prices uses only exact integer operations.

```sh
python -m pip install -e '.[numeric]'
mkdir -p output
code=examples/constructions/cyclic_126_30_10.json
s=0x2b221c3f04cc08e1
e=0x24000400000000200000101004440000
qeclang minimum-correction certify "$code" --component x --syndrome "$s" \
  --correction "$e" > output/x-minimum.json
qeclang minimum-correction check "$code" output/x-minimum.json --component x --syndrome "$s"
```

The check reports `minimum_weight = 9` for the submitted X correction.
Use `--lean-project formal` with a trusted local project to verify the
literal theorem, or inspect its source with `--emit-lean-source`.

```sh
qeclang minimum-correction check "$code" output/x-minimum.json \
  --component x --syndrome "$s" --lean-project formal
qeclang minimum-correction check "$code" output/x-minimum.json \
  --component x --syndrome "$s" --emit-lean-source > output/Minimum.lean
```

The CLI accepts positive CSS records and scalar cyclic manifests. The
[Python checker](../../../src/qeclang/decoding/minimum_certificate.py) takes
an arbitrary packed binary matrix. It binds the record to the exact
ordered matrix, external syndrome and internally recomputed weight.

## Proof

Give each violated row a nonnegative integer price. Give satisfied
rows price zero. Let P be their total, B the largest load on any
column, with B at least one, and w the submitted correction weight.
Every feasible word hits each violated row an odd number of times.
Every selected column covers at most B units of price, so every feasible
weight is at least P/B.

If a supplied subset of rows sums to the all-ones vector over GF(2),
the parity of the weight is fixed by the syndrome. Indeed, for
coefficients y with Hᵀy = 1, every feasible f satisfies
wt(f) mod 2 = yᵀs. This allows the verifier to exclude the next lower
weight even when the price bound alone cannot.

| Premise | Sufficient strict inequality |
|---|---|
| Only column capacities | wB < P + B |
| Verified all-ones row combination | wB < P + 2B |

The [proposer](../../../src/qeclang/decoding/minimum_prices.py) first tries
uniform prices and then reciprocal coverage prices. At each step it
tries direct verification before requiring the parity witness. It can
use the XOR of all rows or solve the transposed system for a subset.
If necessary it asks SciPy's dual simplex solver for nonnegative prices
maximizing their sum under unit column capacities. It rounds scaled
binary64 values to integers. Every verified result uses a freshly
computed **integer** B. Numerical optimality and feasibility tolerances
are outside the proof.

The optional LP limits count the input matrix, objective and right-hand
side together. Set `--max-entries 0` or `--max-iterations 0` to disable
it. Exhausting these allowances, missing SciPy, numerical refusal or an
insufficient bound can yield `inconclusive`. This status leaves
minimality open. The verifier separately caps shape and packed
payload. Neither cap measures peak process memory.

## Worked certificates

Use the same code and commands above, replacing the component, syndrome
and correction as needed. Both Z examples succeed without the LP.

| Component | Syndrome | Candidate mask | Weight | Price total P | Capacity B |
|---|---|---|---:|---:|---:|
| X | `0x2b221c3f04cc08e1` | `0x24000400000000200000101004440000` | 9 | 7,458,762 | 1,000,001 |
| Z | `0x25947d1070b02c66` | `0x120400000000200080101000400000` | 8 | 26 | 4 |
| Z | `0x12047144800a0ae8` | `0x500480000000000000000c000000000` | 6 | 266 | 60 |

Each displayed assignment uses the sum of all 63 checks. For instance
the X price bound excludes weights through seven, and fixed odd parity
excludes eight. Equivalent LP optima may produce different integer
prices. The last Z correction also has an
[independent exact enumeration](../branch.md) that proves its
uniqueness and a joint Pauli result for that trial.

All three examples passed Python and Lean verification. One run with
the pinned Lean toolchain and a built project gave the following
measurements. JSON sizes include a final newline. Verification times
include CLI startup and the project build check.

| Weight | Certificate bytes | Lean source bytes | Python check (s) | With Lean (s) |
|---:|---:|---:|---:|---:|
| 9 | 685 | 147,133 | 0.15 | 14.78 |
| 8 | 555 | 147,005 | 0.16 | 15.42 |
| 6 | 575 | 147,034 | 0.16 | 14.45 |

## A genuine gap

With four columns, check masks 1, 11 and 12, and syndrome 1, the
first equation forces site zero. The second then requires another
site. Mask 3 realizes the syndrome with weight two. The only violated
row is the first, so P ≤ B for every allowed price assignment.
The last three columns sum to zero, preventing an all-ones row
combination. The price method is inconclusive even though bounded
search proves this minimum.

[Verified XOR equations](redundant.md) close this example using
one additional check. Enable the second attempt with `--pair-rows 1`.

```python
from qeclang.algebra import BinaryMatrix
from qeclang.decoding import BranchDecoder
from qeclang.decoding.minimum_prices import propose_minimum_correction

matrix = BinaryMatrix((1, 11, 12), 4)
answer = BranchDecoder(matrix, max_weight=4).decode(1)
assert answer.weight == 2 and answer.error == 3
assert propose_minimum_correction(matrix, 1, answer.error) is None
```

## Formal boundary

The [parity theorem](../../../formal/QECLang/SyndromeParity.lean) and
[minimum checker](../../../formal/QECLang/MinimumCorrection.lean) prove the
implication at any finite bit width. The [bridge](../../../src/qeclang/interop/minimum.py)
emits the candidate, target, prices, optional row indices and **every**
original check, including zero-price and redundant rows. Lean checks
attainment, the physical Hamming weight and universal minimality by
kernel reduction and the soundness theorem. No numerical solver,
branch traversal or external optimizer proof is required by Lean.
Mapping the typed literals to a particular physical presentation
relies on the Python translation. The kernel proof concerns the exact
binary system that was emitted.
