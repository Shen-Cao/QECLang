# Certifying a distance distribution by affine coverage

[Documentation](../../README.md) / [Constructions](../README.md) / [Divisor domains](README.md)

The [single-member proof](optimum.md) for the A2 domain gives a maximum interval of `[8,22]`. The following calculation closes that gap. It verifies that the maximum is **eight** and that 150 of the 900 ordered seed pairs attain it. It needs 12 distance assessments.

## Build, reuse and check a cover

```sh
mkdir -p output
spec=examples/domains/a2_divisor.json
qeclang cyclic-domain cover "$spec" > output/cover.json
qeclang cyclic-domain inspect-cover "$spec" output/cover.json
qeclang cyclic-domain evaluate-cover "$spec" --cover output/cover.json > output/population.json
qeclang cyclic-domain inspect-coverage "$spec" output/population.json
```

Omitting `--cover` constructs a new cover. A supplied cover always undergoes independent verification before assessment. For a smaller experiment, limit the mapped positions with `--max-members`, distinct retained anchors with `--max-groups`, or assessed anchors with `--max-evaluations`. Partial mapping and an open maximum normally return exit code two. Both inspectors return zero on successful verification, including verified partial results.

The Python interfaces are `cover_cyclic_domain` and `check_cyclic_cover` in `qeclang.constructions.cyclic_cover`, followed by `evaluate_domain_coverage` and `check_domain_coverage` in `qeclang.experiments.domain_coverage`.

## What is covered?

Each [indexed pair](indexing.md) has two native supports A and B. An [affine map](../../analysis/catalog/cyclic_affine.md) transforms them to `u A + a` and `u B + b` modulo L with one common unit u. The normalizer finds a common presentation for grouping. Its preferred presentation need not satisfy the chosen divisor. The producer retains the **first actual indexed member** of each group and gives a direct action from that anchor to every other member.

A group records the native construction and a list of `[index, u, a, b]` rows. The first map is the identity. The reader verifies that u is invertible, reconstructs the image supports, checks the two syndrome patterns against the declared divisor and recovers their lexicographic ranks independently. It caches ranks only for identical supports. Every index in the declared prefix must occur exactly once. A complete cover must reach the verified pair population. The reader need not trust the producer's canonicalization algorithm. It also accepts a partition that splits an equivalence class into smaller verified groups.

The [physical identity](../../../report/sections/cyclic_quotient/coverage.tex) maps every check row and qubit by permutation. It transports logical dimension and distance. The cover makes no claim of distinctness under more general physical equivalences.

## Reading a coverage result

- `covered` counts positions with a verified affine image. `complete` refers to these maps only.
- `evaluated_groups` counts groups with a verified representative assessment. The histogram weights each exact value by its number of mapped positions.
- `exact_members`, `bounded_members`, `zero_members` and `unassessed_members` partition the population. Zero-dimensional members contribute no distance.
- `best_index` names a representative with the largest verified lower endpoint. With complete assessments, the maximum upper endpoint across positive-dimensional groups gives the global upper. A verified [common word](distance.md) can also cap every group's distance.
- With any unassessed members, the global upper must account for them. The fallback is the common ceiling, or the physical width when no common word was admitted. A matching ceiling can settle the maximum even while the histogram is incomplete.
- `optimal` requires a positive-dimensional member and matching global bounds. `bounded` retains an open interval. With no certified positive member, distinguish a verified `empty` population, a fully verified `no_logicals` result and an `incomplete` assessment.

The default cover admits up to 4,096 members and 256 groups. The index and action scans have separate budgets. Independent support ranks share `--max-rank-steps`. The portfolio schedule permits 64 representative evaluations, two million production steps each and ten million total. Its embedded verifier has cumulative workflow allowances across the retained assessments. If a late assessment cannot be retained, the earlier proofs still count. A fresh reader with insufficient verification limits withholds the aggregate claim.

This procedure can still visit every position. It is most useful for domains whose enumerated images are affordable and whose distinct representatives are substantially fewer than their members. [Validation and costs](coverage_validation.md)
