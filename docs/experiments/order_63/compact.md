# A portable check of the order-63 maximum

[Documentation](../../README.md) / [Experiments](../README.md) / [Order 63](README.md)

For binary scalar cyclic seeds of order 63 with five terms each and
at least 28 logical qubits, the maximum distance is ten. A single orbit
of 142,884 ordered support pairs attains it. Every pair outside this orbit
has distance at most eight. The [construction and family definition](optimum.md)
fix the signs, the ordering of the two blocks and the physical metric.

## Rebuild from a checkout

Run these commands at the repository root with Python 3.11 or newer.
Only standard-library modules are used. No data download or QECLang
installation is required.

```sh
mkdir -p output
python -I -S scripts/rate_optimum/compact_generate.py > output/order63.json
python -I -S scripts/rate_optimum/compact_check.py output/order63.json
```

Check for exit status zero, `status = verified`, `maximum = 10`,
`attaining_pairs = 142884` and `unchecked_anchored_pairs = 0`.
To move a checked copy between machines, the packager writes a **new**
ZIP application containing the reader sources, license and canonical data.

```sh
python -I -S scripts/package_order63.py output/order63.json output/order63.pyz
python -I -S output/order63.pyz
```

A ZIP application executes Python code. Run only a trusted copy. To check
third-party data use the local reader on the JSON file. It admits at most
65,536 bytes of UTF-8, rejects duplicate keys and requires the exact
`qeclang.order63_compact.v1` schema. The two payload fields are
`common` (1–16 increasing nonzero 63-bit hex masks) and `operators`
(at most 512 rows of 1–8 strictly increasing site indices in 0–125).
Each mask has weight at most eight. Missing, surplus and invalid supports
fail verification.

## How the reader accounts for every pair

Work in the binary quotient by `x^63 + 1`. Write S and T for the
syndrome masks with supports −A and B, and g for their joint gcd with
the modulus. Each sector has rank 63 − deg(g), so k = 2 deg(g).
For a Z word (p,q), closure means Sp = Tq. Every boundary has both
projections divisible by g. A nonzero remainder in either projection of
a closed word therefore suffices for a logical witness.

1. Enumerate all 557,845 five-term masks containing zero. Group by
   individual gcd and join classes with deg(g) ≥ 14. This regenerates
   **788,000** eligible anchored pairs.
2. Try the submitted common words under all unit substitutions. When
   gw = 0 and g does not divide w, (w,0) is a logical for the entire
   joint gcd class. The two masks `0x208040240209` and `0x2040010200081`
   cover **689,075** pairs.
3. Regenerate the **900** anchored images of the displayed construction
   under common unit substitutions and independent translations. Check
   all 113,400 ordered generator equations under the physical
   permutations. The [individual checker](../../../scripts/rate_optimum/check_126.py)
   establishes both sector distances by excluding weights through nine
   and exhibiting weight-ten logicals.
4. Take the least remaining integer `S | (T << 63)`. Interpret the next
   support as a Z logical for that pair. Move the word by compensating
   translations and unit substitutions, checking weight, closure and
   nonmembership at every distinct anchored image. Remove those images
   and repeat. The **98,025** remaining pairs partition into 239 orbits.

| Anchored images per orbit | 150 | 225 | 300 | 450 | 900 |
|---|---:|---:|---:|---:|---:|
| Residual orbits | 16 | 3 | 156 | 21 | 43 |

Each ordered pair admits 25 choices of anchoring shifts. Each anchored
pair has 63² inverse choices. Thus the total is 788,000 × 63² / 25 =
125,102,880, of which 900 × 63² / 25 = 142,884 attain ten. Uniqueness
refers to this action and this family. The verifier uses exact integer
arithmetic and shares polynomial routines with the [independent upper
check](optimum_validation.md). It is separate from the QECLang search
pipeline. No end-to-end proof assistant verification is implied.

## Compare two sources of witnesses

The [generator](../../../scripts/rate_optimum/compact_generate.py) searches
for short supports from scratch, using a budget of 1,024 visits per
template. Exhausting the budget stops generation without a certificate.
The [extractor](../../../scripts/rate_optimum/compact_extract.py) instead
recovers supports from a [full optimum run](optimum.md#reproduce-the-family-maximum).
The checker relies on neither producer's search history. Use a fresh
directory for the comparison. Omit `--optimum` to run only generation.

```sh
mkdir -p output
python -I -S scripts/benchmark_compact.py --output-dir output/compact \
  --optimum output/rate-optimum/optimum.json > output/compact.jsonl
```

One run of `18b8afe` with Python 3.12.12 used the 8,320,936-byte full
proof from `e70b416`. Each time is elapsed seconds for one fresh isolated
process, including startup. Packaging includes another full verification.

| Source | JSON bytes | ZIP bytes | Produce | Check JSON | Package | Check ZIP |
|---|---:|---:|---:|---:|---:|---:|
| Generate | 4,574 | 38,522 | 3.22 | 7.99 | 7.70 | 7.77 |
| Extract | 4,554 | 38,502 | 2.75 | 8.38 | 7.63 | 7.54 |

The two lists contain different logical representatives. All four
verification results agree after removing the archive's data digest.
The SHA-256 digests of the JSON files, including the final newline, are
`95830d4fb952f95815e9445831674f2c2098fbe82f804ac32c5fd82fb726d08e`
for generation and
`0012fb8fe17594e82c222ecc81329b4a201b4018b57fa63aaffd486b934a3da0`
for extraction. The compact lists support the fixed maximum and orbit
claim. Keep the full evidence to audit individual search decisions,
per-dimension intervals or the exact maximum at k = 28.
