# Comparing selection on four held-out mutation streams

[Documentation](../../README.md) / [Experiments](../README.md) / [Search](README.md)

The automatic portfolio selected a distance-nine code on one order-27 stream. The physical comparison selected distance eight there. Against the symbolic comparison the only strict gain occurred on a different stream, at order 25. Each policy tied the automatic result on the other three streams. These four observations establish specific changes in selection. They are too few to establish a general advantage.

## Fixed protocol

The driver at `5061f08` fixes two orders, two proposal seeds and three assessment policies before the held-out runs. Development used a separate order-seven smoke stream. Each study made 12 proposals with four distinct terms in each seed and a random restart every fifth trial. The first six proposals were committed before resuming to twelve. The first eight distinct representatives could receive fresh assessments. Each assessment had up to 120,000 producer steps and each study up to 400,000. The reader checked each trajectory and an independent enumerator compared its representatives with the complete affine minimum.

The three policies used the [same cyclic portfolio](../../constructions/cyclic/distance/portfolio.md). The physical policy began with the polynomial chart and disabled symbolic probes, small-weight layers and orbit search. The symbolic policy disabled binary expansion. The automatic policy enabled all stages. When available, regional search used two regions of at most 127 candidates each with physical seed 104729. Proposal seeds were independent of this seed.

After all 12 studies finished, the driver reassessed each distinct selected representative once with a new four-million-step ceiling, 16 regions, at most 511 candidates per region and physical seed 99991. All six distinct winners obtained exact independently checked distances. No reassessment influenced the mutation histories. The reassessment used the same verification infrastructure as selection. A second exclusion method checked the distance-nine example separately.

## Which codes were selected?

Each cell gives the selected representative's trial number, interval during selection and distance under reassessment. Trial numbers start at zero. Every winner encoded two logical qubits in one connected component.

| Cyclic order | Proposal seed | Automatic | Physical | Symbolic |
|---:|---:|---|---|---|
| 25 | 32452843 | 0 · [8,8] → 8 | 0 · [8,8] → 8 | 0 · [4,23] → 8 |
| 25 | 49979687 | 1 · [8,8] → 8 | 1 · [8,8] → 8 | 0 · [4,13] → 7 |
| 27 | 32452843 | 0 · [8,8] → 8 | 0 · [8,8] → 8 | 0 · [4,11] → 8 |
| 27 | 49979687 | 0 · [8,9] → 9 | 2 · [8,8] → 8 | 0 · [4,18] → 9 |

At order 25 with seed 49979687, the symbolic intervals on trials zero and one were `[4,13]` and `[4,14]`. Their scores tied, so the earlier parent stayed. Both other policies certified seven and eight respectively and selected trial one. Eight later proposals differed from the symbolic stream.

At order 27 with the same seed, the physical policy on trial zero completed exclusions through weights two, four and six. Its attempt through eight exhausted the allowance. The automatic policy had already excluded through three and subsequently finished depths five and seven before exhausting its allowance at eight. Both had a weight-nine witness. Thus the first parent had a lower endpoint of seven in one arm and eight in the other. Trial two had exact distance eight in both arms. It won only in the physical arm. Seven subsequent proposals differed. This example depends on the chosen depth increments and tie rule. A certified interval of `[8,9]` did not prove a strict improvement over eight at selection time.

## Work and verification

| Sum over four streams | Automatic | Physical | Symbolic |
|---|---:|---:|---:|
| Proposals | 48 | 48 | 48 |
| Distinct representatives summed within streams | 46 | 46 | 47 |
| Cache hits | 2 | 2 | 1 |
| Fresh assessments | 32 | 32 | 32 |
| Eligible scores | 25 | 23 | 32 |
| Exact scores | 16 | 14 | 0 |
| Producer steps | 1,599,995 | 1,599,993 | 168,046 |
| Charged storage bytes | 755,738 | 568,377 | 591,665 |
| Reader exclusion steps | 904,107 | 638,905 | 21,792 |
| Reader polynomial steps | 26,157 | 7,497 | 34,327 |

Symbolic assessment scored every eligible evaluation at roughly a tenth of the other policies' production work. Its intervals remained open in all cases. The fresh assessment cap prevented spending that saving on additional candidates. The reader counters are selected components of the verification cost. [Full scoring and accounting rules](portfolio_selection.md).

## A second check of the 54-qubit winner

For the [order-27 manifest](../../../examples/constructions/cyclic_27_weight_four.json), the A and B supports in native ordering are `{0,1,6,10}` and `{0,2,8,19}`. Both check ranks are 26. A physical Z logical occupies sites `{1,2,4,8,14,24,30,32,46}`. It has zero syndrome and overlaps the all-X operator on the second block in three sites. Every Z row has exactly four sites on that block, so the X operator is closed. Odd overlap proves nontriviality.

The portfolio verified the depth-eight Z exclusion with 19,609 visited supports and four distinct stabilizer leaves. As a separate check, the [half-support implementation](../../analysis/distance/half_support.md) considered 342,541 supports of weights zero through four per sector and verified 945 stabilizer memberships in each. It excluded through eight independently in X and Z without relying on the sector isometry or cyclic translation reduction. This establishes `[[54,2,9]]` for this presentation. No novelty determination was made.

## Reproduction

Use a fresh output directory for each campaign. The driver requires no saved studies.

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_portfolio_study.py --output-dir output/held-out > output/held-out.jsonl
PYTHONPATH=src python scripts/portfolio_study/check_order_27.py > output/order-27-half.json
qeclang cyclic-portfolio run examples/constructions/cyclic_27_weight_four.json \
  --max-steps 4000000 --seed 99991 > output/order-27.json
qeclang cyclic-portfolio inspect examples/constructions/cyclic_27_weight_four.json output/order-27.json
```

The frozen campaign passed all 144 trials, 96 fresh evaluations, 12 resumed trajectories, four comparisons and six reassessments on CPython 3.12.12. The output retains program identities, configurations, source hashes, trial histories, counter totals and fresh verification results. Full search receipts are in the generated SQLite databases.
