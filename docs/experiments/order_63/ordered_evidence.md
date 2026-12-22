# Check two ordered 126-qubit presentations

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

The E2 record connects a literal cyclic construction to its ordered checks,
complete logical frame and selected physical logical pairs. It covers exactly
the [weight-ten example](../../../examples/constructions/cyclic_126_30_10.json)
and [A2](../../../examples/constructions/generalized_bicycle_a2.json).
The two distances below apply to these presentations. The
[population proof](compact.md) addresses the separate optimization problem.

## Export and replay

Run from the checkout root with Python 3.11 or later. The
[driver](../../../scripts/order63_evidence.py) uses the checkout's source
and scripts directories. Both commands work with site packages disabled.

```sh
out=${out:-results/order63}
mkdir -p "$out"
for name in cyclic_126_30_10 generalized_bicycle_a2
do
    manifest="examples/constructions/$name.json"
    python -I -B -S scripts/order63_evidence.py export "$manifest" > "$out/$name.e2.json"
    python -I -B -S scripts/order63_evidence.py inspect "$manifest" "$out/$name.e2.json"
done
```

Save the exact output bytes of `export`. The inspection is separate JSON.
A successful replay has `status=checked`. Read `gap`, `sectors`, `interval`
and `distance` to see what was established. A malformed record or insufficient
budget exits nonzero with a diagnostic on stderr and no interval.

| Input | X/Z ranks | Logical pairs | Z upper weight | Excluded through in X and Z | Anchored halves, both sectors | Pauli interval |
|---|---|---:|---:|---:|---:|---|
| Weight-ten example | 48/48 | 30 | 10 | 9 | 1,287,002 | [10,10] |
| A2 | 49/49 | 28 | 8 | 7 | 31,254 | [8,8] |

For a cheaper check, give `export` the flag `--witness-only` and inspect
the new record with `--max-halves 0`. A null exclusion leaves [1,10] or
[1,8], with an explicit gap and null distance. Removing a layer from a
requested replay invalidates the record. Interruption gives no proof.

## Physical identity

Each seed lists **row offsets** in GF(2) over the order-63 cycle.
A2's first-column conversion has already been applied to A. Use both
lists literally, including A2's A = {0,41,47,49,62} and B = {0,3,13,20,42}.
The manifests have distinct terms. In binary support arithmetic a repeated
contribution cancels in pairs. Changing the listed terms changes the input.

For row site r in 0 through 62, the X blocks are r+A and r−B, and the Z
blocks are r+B and r−A. Reduce each site modulo 63 **before** adding the
block offset. Column j is bit j. VV occupies 0 through 62 and CC occupies
63 through 125. The record lists each column's block and site, each row's
sector and site, and increasing supports in physical row order. The
[reader](../../../scripts/rate_optimum/e2_reader.py) reconstructs every row
from the pinned source independently of lifted-product lowering. A row
permutation, a second inversion of A, or a block exchange fails even if
some code parameters agree.

Every original sector has 63 weight-ten checks, 630 incidences and degree
five at every site. The record also gives the nonzero rows of reduced
row-echelon form, using the lowest column first. The reader checks reduced
pivots, equal ranks and the rank of the combined rows, which proves both
span inclusions. Both presentations must commute across sectors.

| Reduced checks | Rows | Row weight range | Maximum column degree | Incidences |
|---|---:|---:|---:|---:|
| Weight-ten X | 48 | 26–48 | 31 | 1,892 |
| Weight-ten Z | 48 | 36–46 | 33 | 1,964 |
| A2 X | 49 | 28–46 | 31 | 1,874 |
| A2 Z | 49 | 26–48 | 33 | 1,904 |

The full histograms in `profiles` use pairs of value and multiplicity.
The reduced bases preserve the logical dimension and increase the check
weights and incidence counts. They change the measured generators and
syndrome coordinates. Do not substitute them into a schedule or circuit
bound to the original ordered rows.

## Logical and distance evidence

The embedded [logical frame](../../../src/qeclang/analysis/frame_io.py)
binds to the original checks. The reader checks exact rank factorizations,
independently eliminates the physical rows, computes k = 126 − rank X − rank Z
and requires k representatives per sector. Each representative must commute
with the opposite checks and the X/Z pairing matrix must be the identity.

The selected pairs are separate from the frame. The
[weight-ten Z witness](optimum.md) occupies {0,5,11,32,33,34,88,93,101,108}
and pairs with X mask `0x18b6518557419`. A2 uses {2,3,16,18,24,30,51,94}
and `0x27bf2e964fa63`. Exchanging blocks and negating the site in each block
gives the X witness and its partner. Each pair is checked directly for
closure, physical support and odd overlap. A closed partner rules out a
stabilizer. This gives upper bounds only.

To reproduce the A2 pair separately with the installed core, replay the
first fixed region of the [portfolio experiment](../../constructions/cyclic/distance/portfolio_validation.md).

```sh
out=${out:-results/order63}
mkdir -p "$out"
a2=examples/constructions/generalized_bicycle_a2.json
python -m qeclang cyclic-portfolio run "$a2" --regions 1 --seed 104729 \
    --max-region-candidates 511 --max-through 7 --max-steps 300000 > "$out/a2-receipt.json"
python -m qeclang cyclic-portfolio inspect "$a2" "$out/a2-receipt.json"
```

E2 replay needs neither that receipt nor its reported distance. It runs
the [equal-half check](../../../scripts/rate_optimum/check_126.py) in each
sector. Odd syndrome columns exclude odd closed weights. A closed support of
weight 2r splits into two r-subsets of equal syndrome. After checking cyclic
translation, the verifier enumerates every half touching site zero of either
block, retaining all tied normalizations of periodic syndromes. Equal
syndromes must give the same class modulo stabilizers. Zero syndromes are
checked directly. Each layer visits C(126,r) − C(124,r) anchored halves.
A mixed nontrivial Pauli contains a nontrivial pure component on a subset
of its support, so both exclusions apply to the full distance.

## Record and limits

The [producer](../../../scripts/rate_optimum/e2_record.py) writes
`qeclang.order63.e2.v1`, a standalone data record. Its only outer fields
are `schema`, `body` and `sha256`. The digest covers the canonical object
containing `schema` and `body`. Canonical bytes use sorted keys, compact
separators, ASCII escapes and no trailing newline. The source digest
covers the parsed construction in the same encoding. The separately
supplied manifest must match one of the two pinned digests and the
embedded description. Digests identify data and provide no authentication.

The body includes the construction, reference, coordinate map, original
and reduced supports, profiles, dimensions, frame, selected pairs and
optional replay requirements. The reader checks the required work against
the fixed case before traversing any layer. No cached distance or inspection
is accepted. The existing workflow and construction formats are unchanged.

Inputs are capped at 4,096 manifest bytes and 131,072 record bytes. The
record admits at most 24,000 JSON items and depth 16. The frame limits are
axis 126, 50,000 packed bits, 8,000 incidences and 1,000,000 work units per
verification stage. The default and maximum `--max-halves` is 1,287,002
across both sectors. These bounds count logical work and payload, excluding
interpreter overhead and wall time.
