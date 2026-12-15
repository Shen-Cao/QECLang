# Paired decoding on the 72-qubit bicycle code

[Documentation](../../README.md) / [Experiments](../README.md) / [Memory](README.md)

Does changing the measured generators change block recovery at fixed physical error probability? The experiment uses the 72-qubit bivariate bicycle code with 12 logical qubits and distance six. Each trial sends one physical Pauli error to both decoders and checks their residuals in a common logical frame. The source uses the 36 X and 36 Z checks in the original paper's order. [BB72 construction and distance checks](../../analysis/distance/published_bicycle.md) · [Bravyi et al., Table 3](https://arxiv.org/html/2308.07915v2#S4.T3).

## Fixed comparison

In each sector, the target replaces row `2i` by row `2i XOR (2i+1)` for each adjacent pair and keeps row `2i+1`. Applying the same row addition twice restores the original matrix. Physical sites retain their order. The benchmark emits the fingerprint of each ordered presentation, the physical permutation and all four row maps. The paired simulator verifies both directions before decoding. The two presentations define the same stabilizer and logical quotient.

At each site independently, a trial samples identity with probability `1-p`, or X, Y or Z with probability `p/3` each. Both arms have perfect syndromes. Both run parallel normalized min-sum in independent CSS sectors with binary priors `2p/3`, scale 0.8, damping zero and LLR clip 50. Each sector gets at most 30 iterations followed, on nonconvergence, by order-zero ordered-statistics decoding. The fallback prioritizes absolute posterior reliability and breaks ties by physical index. [QECLang decoder conventions](../../decoding/methods.md) · [Roffe et al., BP with ordered-statistics postprocessing](https://doi.org/10.1103/PhysRevResearch.2.043423).

The primary comparison fixes the sample size and seed before sampling. Each probability has its own pseudorandom stream.

| Physical probability | Paired trials | Seed |
|---:|---:|---:|
| 0.01 | 1,000 | 104729 |
| 0.03 | 1,000 | 130363 |
| 0.05 | 1,000 | 155921 |

The smoke run uses eight pairs per probability with seeds 200003, 200009 and 200017, respectively. Its counts stay separate. The identity control uses two independent instances of the same decoder on identical checks at `p=0.05`, seed 196613, with 64 pairs in primary mode and eight in smoke mode. All six off-diagonal cells of its recovery-category table must be empty.

Four one-shot controls use all-I input at `p=0` and a fixed X correction from the target. Zero and an X stabilizer must succeed. A zero-syndrome X logical with odd overlap against a recorded zero-syndrome Z logical must give a logical failure. A single-site X with a nonzero syndrome must give a decoder failure, even when the target reports that it found a correction. The JSONL protocol gives the exact control words. These four predictions follow from the syndrome and stabilizer equations.

## Reading a run

For two small positive CSS presentations supplied as `qeclang.code.v1`
files, the following commands first find a metric relation, then run both
decoders on the same 1,000 errors. A known relation from `qeclang orbit
--emit-relation` can also serve as input. The paired run verifies its
orientation, generator equations and actual syndrome transformations.

```sh
mkdir -p output
qeclang catalog compare source.json target.json --emit-relation > output/relation.json
qeclang decode-pair source.json target.json output/relation.json \
  --probability 0.05 --trials 1000 --seed 155921 --iterations 30
```

The measured package and driver are available together at `17bf569`. The
BB72 benchmark constructs its own fixed presentations and maps.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_paired_decoding.py --smoke > output/paired-bb72-smoke.jsonl
PYTHONPATH=src python scripts/benchmark_paired_decoding.py > output/paired-bb72.jsonl
PYTHONPATH=src python scripts/benchmark_paired_decoding.py --osd-bits 2592 > output/paired-bb72-budget.jsonl
```

Each condition reports a 3-by-3 table of paired recovery categories. A decoder failure means no accepted syndrome-matching correction. A logical failure means that the decoder matched the syndrome and left a nontrivial logical residual. Either counts as a block failure. The primary effect is target failure probability minus source failure probability, estimated by `(n01 - n10)/N`. Here `n01` counts failures unique to the changed generators and `n10` counts failures unique to the original.

Each marginal failure rate has an approximate 95% Wilson interval. For the paired effect, the simulator bounds the two discordant cell probabilities simultaneously using four one-sided binomial Chernoff bounds with tail probability `0.05/4` each. Subtracting the two intervals gives a conservative 95% interval for the difference. This accounts for dependence between the arms on a given trial and assumes independent trials at a fixed probability. Coverage applies separately at each of the three probabilities. [Hoeffding, Theorem 1](https://doi.org/10.1080/01621459.1963.10500830).

The driver records per-arm decoder construction and call time, sector iteration totals, sector termination counts, and elapsed time for each condition. Calls include repeated syndromes. Each sector admits at most 72 variables, 36 checks, 512 incidences and a 2,628-bit augmented OSD matrix. Full decoder configurations, the shared error-stream digest, source and driver hashes, and Python version support replay. Each completed condition is flushed immediately. A complete run ends with a summary. A condition error or source change makes the campaign exit unsuccessfully. Each table describes a single block with ideal measurements and one chosen decoder policy. Circuit measurement noise, correlated decoding, asymptotic thresholds and other generator choices need separate experiments.

## Observed recovery

At `p=0.05`, the generator change altered recovery on 81 of 1,000 shared errors. The changed presentation failed on 48 errors that the original corrected and corrected 33 that the original missed. It used 10,988 BP sector iterations compared with 6,319 for the original. Across this cohort the observed block failure difference was +1.5 percentage points. The confidence interval includes effects of either sign.

Each row contains 1,000 pairs. The two marginal columns give percentages with 95% Wilson intervals. The final column gives the paired difference in percentage points with its conservative pointwise 95% interval. Bounds round outward to two decimal places.

| Physical probability | Both succeed | Changed only fails | Original only fails | Both fail | Original failure % | Changed failure % | Difference (pp) |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0.01 | 998 | 0 | 0 | 2 | 0.2 [0.05, 0.73] | 0.2 [0.05, 0.73] | 0.0 [−0.44, 0.44] |
| 0.03 | 961 | 19 | 8 | 12 | 2.0 [1.29, 3.07] | 3.1 [2.19, 4.37] | +1.1 [−1.06, 3.25] |
| 0.05 | 839 | 48 | 33 | 80 | 11.3 [9.48, 13.42] | 12.8 [10.87, 15.02] | +1.5 [−2.20, 5.18] |

Every failure in the primary comparison was a syndrome-consistent logical failure. The identity control had 59 joint successes, five joint logical failures and zero discordant pairs. All four fixed-correction controls matched their expected category. The sign of the population failure-rate difference remains unresolved at each probability under the stated interval.

At `p=0.03`, the first discordant trial has zero-based index 56 and physical error `X₂ Y₂₀ Y₄₄`. The original decoder recovered this error exactly. The changed decoder left an X residual with packed word `0x20104048002040010c` and zero Z residual. The X residual commutes with the Z checks. A Z operator on sites 0, 1, 2, 5, 19 and 21 commutes with the X checks and intersects the residual only at site 2. Their odd overlap proves that the residual is outside the X stabilizer row space. The following expressions check the witness directly in the original physical coordinates.

```python
from qeclang.catalog.published_bb import build_published_bb

code = build_published_bb("bb_72").lower()
residual = 0x20104048002040010C
dual_z = sum(1 << site for site in (0, 1, 2, 5, 19, 21))
assert code.hz.matvec(residual) == code.hx.matvec(dual_z) == 0
assert residual & dual_z == 1 << 2
```

Each Tanner graph grew from 216 to 288 edges per sector. Maximum check weight and maximum qubit degree across both sectors grew from six to ten. The table gives total BP iterations across 2,000 sector decodes per arm and the number of sectors requiring OSD0. All invoked solves completed with the 2,628-bit budget.

| Physical probability | Original iterations | Changed iterations | Original OSD0 | Changed OSD0 |
|---:|---:|---:|---:|---:|
| 0.01 | 905 | 1,238 | 2 | 0 |
| 0.03 | 2,780 | 5,333 | 17 | 31 |
| 0.05 | 6,319 | 10,988 | 71 | 130 |

## OSD budget control

The first run allowed 2,592 bits, the size of the 36-by-72 coefficient matrix. The augmented solve needs another column for the syndrome, bringing its size to 2,628 bits. Consequently every requested fallback in that run returned `fallback_limit`. The primary run above uses the augmented dimension, with the original probabilities, seeds and trial counts. The 2,592-bit run can be reproduced using `--osd-bits 2592`. Both budgets use identical physical error streams, so the two runs provide one cohort for each probability.

| Physical probability | Original decoder failures | Original logical failures | Changed decoder failures | Changed logical failures |
|---:|---:|---:|---:|---:|
| 0.01 | 2 | 1 | 0 | 2 |
| 0.03 | 17 | 9 | 30 | 6 |
| 0.05 | 65 | 57 | 118 | 34 |

The budget-control columns count blocks. When both sectors of a block reach the fallback limit, the block counts once. At `p=0.05`, admitting the augmented solve lowered the observed block failure count from 122 to 113 on the original checks and from 152 to 128 on the changed checks.

The two full runs used the package source at commit `bb555a0` on CPython 3.12.12. The JSONL summaries confirmed stable source and driver hashes throughout. Replaying the three primary streams and testing each accepted residual directly against the two packed stabilizer row spaces reproduced the stream digests and all 27 recovery-category counts.
