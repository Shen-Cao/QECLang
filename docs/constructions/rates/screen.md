# Screening a rate requirement for a distance target

[Documentation](../../README.md) / [Constructions](../README.md) / [Rate constraints](README.md)

The [dimension census](census.md) lists overlapping divisor domains. A single invertible substitution on both seed polynomials can sometimes carry an entire domain to another. The screen verifies these bijections, computes a common distance ceiling on one representative of each group, and counts the pairs still open for a requested target.

## Run and inspect

```sh
mkdir -p output
spec=examples/rates/order_63.json
qeclang cyclic-rate screen "$spec" --target 9 > output/rate-screen.json
qeclang cyclic-rate inspect-screen "$spec" output/rate-screen.json --target 9
qeclang cyclic-rate representative "$spec" output/rate-screen.json 3 > output/representative.json
qeclang cyclic-domain count output/representative.json
```

Use `--census FILE` on `screen` to supply a previously checked population. The command rechecks the file before using it. A supplied target on `inspect-screen` must match the recorded one. The representative command uses the zero-based **group position** in the screen. A group may contain multiple domain positions in the original census. Use `--unanchored` to export the corresponding domain with no site-zero restriction.

The result always refers to members with at least `min_k` logical qubits and **positive** logical dimension. The target means distance at least the specified integer. A common upper strictly below that target rules out the group. An upper equal to the target leaves it open. The global verdict is `empty` when no positive-dimensional pair qualifies, `ruled_out` when none can reach the target, and `unresolved` otherwise. A remaining position need not achieve the target.

## Order 63 and five terms in each seed

The [order-63 specification](../../../examples/rates/order_63.json) requires at least 28 logical qubits. This admits 788,000 anchored and 125,102,880 unrestricted ordered pairs. The 38 minimal domains reduce to the following nine groups.

| Group | Representative | Domains | Anchored pairs in one domain | Common upper | Target 9 |
|---:|---|---:|---:|---:|---|
| 0 | `0x4081` | 1 | 680,625 | 6 | Ruled out |
| 1 | `0x455f` | 6 | 3,600 | 18 | Open |
| 2 | `0x4aa9` | 3 | 225 | 22 | Open |
| 3 | `0x4af3` | 6 | 900 | 22 | Open |
| 4 | `0x8009` | 2 | 24,025 | 10 | Open |
| 5 | `0x9683` | 6 | 2,025 | 12 | Open |
| 6 | `0x9adf` | 6 | 900 | 14 | Open |
| 7 | `0xa375` | 6 | 1,225 | 14 | Open |
| 8 | `0x41049` | 2 | 4,225 | 8 | Ruled out |

The screen leaves at most 98,925 anchored positions and 15,705,333 unrestricted ones. The [A2 domain](../domains/coverage_validation.md) with divisor `0x7c39` is the image of group 3's representative under multiplication of exponents by five, with inverse 38 modulo 63. The separate affine coverage result for A2 therefore also constrains that group. The table reports only the initial common-word calculation.

The [full rate optimum](../../experiments/order_63/optimum.md) combines the screen with seven additional domain proofs. It establishes a maximum of ten.

## Why the reduction is valid

A map row `[i,u,v]` identifies domain i and a pair of mutually inverse residues modulo L. The reader substitutes x^u into the representative divisor and checks divisibility by the target divisor. The reverse test uses x^v. These two inclusions establish a bijection of the polynomial ideals, including with repeated factors. The substitution also permutes the qubits and checks without changing Hamming weight. Its action fixes the origin. Independent translations then extend any anchored distance bound to all presentations of the corresponding domain. [Derivation](../../../report/sections/cyclic_quotient/screen.tex).

Each exact eligible gcd class takes the minimum of the ceilings on all its covering domains. At order 24 and target nine this excludes the whole `0x9` domain, including its overlap with `0xf`. Exactly 190,176 of the 372,505 anchored pairs remain open, or 6,846,336 without the anchor.

## Budgets and validation

`RateScreenLimits` separates the census and JSON policies, unit substitutions, conditional bounds and class accounting. The producer shares the remaining common-word allowance across groups. A missing word leaves the physical width as the conservative upper. Incomplete action discovery or class accounting cannot issue a partial population claim. The independent reader verifies the supplied actions and [annihilator words](../domains/distance.md) without rediscovering units or enumerating classical codewords. Use `--max-action-steps`, `--max-bound-steps`, `--max-bound-candidates` on production and `--max-class-steps` to control these stages. The Python functions are `screen_cyclic_rate` and `check_rate_screen` in `qeclang.experiments.rate_screen`.

The order-63 producer used 21,838 substitution steps, 85,874 bound steps including 84,914 Gray candidates, and 5,137 class steps. Independent inspection used 2,888 substitution steps, 920 bound steps and 5,137 class steps. The separate census costs appear in the [dimension study](validation.md).

```sh
PYTHONPATH=src python scripts/benchmark_rate_screen.py > output/rate-screen.jsonl
```

The frozen campaign at `d8c1653` passed 90 small weight specifications, both focal cases and seven controls. Direct enumeration through order five checked 1,364 physical pairs. Of 347 positive-dimensional pairs, 282 survived the screen for distance three and 150 actually attained the target. No qualifying pair was removed. Across the 40 focal divisor domains, 120 sampled maps reproduced the indexed member and checked the physical logical and its transported partner. These samples test the implementation separately from the algebraic proof of each whole-domain map.
