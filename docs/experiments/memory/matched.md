# Matched physical errors across CSS codes

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

For fixed native policies, [`memory-pair`](receipts.md) also supplies a
compact, replayable receipt that commits to every sector decision.

How often does one code recover a physical error that defeats another?
When the block lengths agree, two codes can share a stream of site errors
even when their stabilizers, syndromes, check counts and logical
dimensions differ. The estimand here is the **difference in block failure
probabilities**, target minus source, under a specified decoder and
perfect syndrome measurements.

```sh
qeclang decode-matched examples/constructions/generalized_bicycle_a2.json \
  examples/constructions/cyclic_126_30_10.json --probability 0.05 \
  --trials 100 --seed 7 --iterations 30
```

Each input can be a positive CSS record or a scalar cyclic lift with a
single cyclic factor. The CLI checks packed shape, sparse incidence and
frame costs and verifies the ordered expansion of each lift. See
`qeclang decode-matched --help` for admission controls. For a comparison
that must transport errors through a proven equivalence, use
[`decode-pair`](paired.md).

## Recovery semantics

Each trial gives both decoders the same X and Z error masks. A Y error
sets both components on its site. The two observed syndrome pairs are
computed independently, each in its own ordered check basis. The native
policy is [normalized min-sum BP with order-zero fallback](../../decoding/methods.md)
using component probabilities 2p/3. Both arms are called on every trial,
including repeated syndromes.

* A missing, malformed or syndrome-inconsistent correction counts as
  `decoder_failure`. This includes hitting the native OSD matrix cap.
* For accepted corrections the residual equals error XOR correction.
  Nonzero pairing with any opposite-sector logical in that code's
  complete validated frame counts as `logical_failure`.
* Otherwise the residual is a stabilizer and the outcome is `success`.

Both failure categories count against the block. A decoder exception
aborts the comparison. The result reports the two dimensions, exact
presentation fingerprints, policies, stream digest, full 3-by-3 table,
paired statistics and the first trial where exactly one block succeeds.
The effect estimate is the number of target-only failures minus the
number of source-only failures, divided by trials. Marginal intervals
use Wilson scores. The [paired interval](paired.md) uses four
one-sided binomial Chernoff bounds on the discordant cells. It assumes
independent trials with fixed settings and a fixed sample size.

The pairing depends on physical site order. Permuting just one code can
change discordance counts and the precision of this comparison. The
result estimates failure of the whole block, without normalizing by
the number of encoded qubits.

## Check a transcript

```python
from qeclang.codes import CSSCode
from qeclang.algebra import BinaryMatrix
from qeclang.constructions import steane
from qeclang.decoding.matched import simulate_matched_css_memory
from qeclang.decoding.matched_audit import audit_matched_trials

source = steane()
empty = BinaryMatrix((), source.n)
target = CSSCode(empty, empty)
settings = dict(probability=0.04, trials=50, seed=17)
rows = []
result = simulate_matched_css_memory(source, target, observe=rows.append, **settings)
checked = audit_matched_trials(source, target, iter(rows), **settings)
for key in ("outcomes", "stream_sha256", "first_discordance"):
    assert checked[key] == result[key]
```

The optional observer receives a detached record with a zero-based
`trial_index`, the physical `error` and each arm's local `syndrome`,
`validated_correction`, `residual` and `outcome`. Words use canonical
lowercase hex. A reported decoder failure has null correction and residual.
For larger runs stream these records to disk.

The independent reader regenerates the seeded physical errors, checks
both syndromes and all accepted corrections, and uses packed row
elimination to classify residuals. It requires exactly the declared number
of trials. It cannot establish which decoder produced the records or why
a correction was absent. The [126-qubit study](../order_63/decoding.md)
also supports re-executing the decoder and comparing both decisions and
sector terminations on every comparison trial.

`MatchedDecodingLimits` applies shape and incidence limits per sector,
frame storage and validation work per code, and a shared cap on site
draws. These quantities exclude Python object overhead, caller-provided
decoders, observer storage and input loading. Custom decoders should be
deterministic and memoryless and must target the exact presentation.
