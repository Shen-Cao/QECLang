# Bounded audit of published bivariate bicycle codes

[Documentation](../../README.md) / [Analysis](../README.md) / [Distance](README.md)

The versioned recipes reproduce [Table 3 of Bravyi et al., arXiv:2308.07915v2](https://arxiv.org/html/2308.07915v2#S4.T3), published in [Nature 627 (2024)](https://doi.org/10.1038/s41586-024-07107-7). Literature parameters remain reports until independently checked. Here \(n\) counts code/data qubits; ancillary hardware, circuit distance, thresholds, and decoder performance are not being audited.

| ID | Reported \([[n,k,d]]\) | \((\ell,m)\) | Paper A | Paper B |
|---|---|---|---|---|
| `bb_72` | \([[72,12,6]]\) | (6,6) | \(x^3+y+y^2\) | \(y^3+x+x^2\) |
| `bb_90` | \([[90,8,10]]\) | (15,3) | \(x^9+y+y^2\) | \(1+x^2+x^7\) |
| `bb_108` | \([[108,8,10]]\) | (9,6) | \(x^3+y+y^2\) | \(y^3+x+x^2\) |
| `bb_144` | \([[144,12,12]]\) | (12,6) | \(x^3+y+y^2\) | \(y^3+x+x^2\) |
| `bb_288` | \([[288,12,18]]\) | (12,12) | \(x^3+y^2+y^7\) | \(y^3+x+x^2\) |
| `bb_360` | \([[360,12,\leq24]]\) | (30,6) | \(x^9+y+y^2\) | \(y^3+x^{25}+x^{26}\) |
| `bb_756` | \([[756,16,\leq34]]\) | (21,18) | \(x^3+y^{10}+y^{17}\) | \(y^5+x^3+x^{19}\) |

The last two source entries are **upper bounds**, not reported exact distances. `published_bb_cases()` and `bb_case()` in `qeclang.catalog.published_bb` retain that distinction and the source version. Reading the metadata performs no analysis.

## Convention and evidence path

The paper uses \(x=S_\ell\otimes I_m\), \(y=I_\ell\otimes S_m\), with \(H_X=[A\mid B]\) and \(H_Z=[B^T\mid A^T]\). Site \((i,j)\) has index \(im+j\), with the left block before the right block and the same row order in both sectors. Native scalar lifted products use \([a\mid b^*]\), so `build_published_bb` supplies \(a=A,b=B^*\). A separate direct modulo-coordinate checker verifies the resulting ordered rows against the paper convention.

`audit_published_bb` searches generic X logicals restricted to the left physical block and Z logicals restricted to the right block. It enumerates the regional kernel and tests membership against the **full** same-sector stabilizer span, including products of checks crossing the region boundary. A found operator and separating dual supply a portable global upper certificate. Neither the publication's \(d\) nor a family-specific expected distance controls the search.

A completed regional minimum is an exhaustive computational result **within that region**, not a global lower bound. Global lower evidence comes separately from [half-support exclusion](half_support.md) on the entire code. The workflow checks both upper witnesses, exclusions, and bound combinations. Rank certificates independently establish \(n,k\); they do not certify distance.

## Reproduce the fixed campaign

The driver audits 72, 90, and 144 qubits with depth-five global exclusions. A 288-qubit control keeps regional searching but sets global exclusion-production work to zero. A 360-qubit control is refused by the physical-axis cap before expansion. The other table rows are metadata only in this campaign.

```sh
python -m venv .venv
.venv/bin/python -m pip install -e . 'qldpc==0.4.1'
mkdir -p output/published-bb-cache/numba output/published-bb-cache/mpl
export XDG_CACHE_HOME="$PWD/output/published-bb-cache"
export NUMBA_CACHE_DIR="$XDG_CACHE_HOME/numba"
export MPLCONFIGDIR="$XDG_CACHE_HOME/mpl"
.venv/bin/python scripts/benchmark_published_bb.py > output/published-bb.jsonl
```

The native API is `qeclang.experiments.published_bb.audit_published_bb(identifier, *, limits=..., region_limits=...)`. For a single native audit, use `qeclang catalog bb audit bb_72`. The script can use a separate environment through `--foreign-python`; no external package is required by the native audit itself.

Each regional search permits at most 4,095 started candidates, 5,000,000 work units, region size 144, and an 8,000,000-bit payload proxy. Native assessment caps the physical axis at 288, packed matrices at 2,000,000 bits, and rank/exclusion payloads at 8,000,000 bits. No fallback full logical-basis preparation is allowed. Global exclusion production has a shared 20,000,000-step allowance; execution and independent inspection have separate 50,000,000 and 25,000,000 verification allowances. Full policies are retained in each record.

## Observed native bounds

The combined campaign is recoverable from commit `230ccb3`. All source and driver hashes remained stable during the run. Both sectors gave the following results, and the Pauli interval is their checked minimum:

| Code | Checked X/Z ranks | Checked k | Regional kernel dimension | Candidates classified per sector | Regional result | Checked global interval |
|---|---:|---:|---:|---:|---|---|
| 72 | 30 / 30 | 12 | 12 | 4,095 | Completed minimum 6 | **[6,6]** |
| 90 | 41 / 41 | 8 | 6 | 63 | Completed minimum 10 | [6,10] |
| 144 | 66 / 66 | 12 | 12 | 4,095 | Completed minimum 12 | [6,12] |
| 288, zero-exclusion control | 138 / 138 | 12 | 24 | 4,095 | Incomplete; checked upper 18 | [1,18] |

The 72-qubit distance report is independently confirmed. The values 10 and 12 remain within newly checked global intervals; their completed regional searches do **not** confirm those global minima. The 288-qubit search exhausted its candidate cap long before \(2^{24}-1\) regional combinations, so `regional_minimum` remains null. Its two weight-18 certificates still establish global upper bounds. All candidate counts describe regional-kernel traversal, not exhaustive search over physical errors on the full code.

Global exclusion production used 1,376,096, 2,684,018, and 10,974,008 proxy steps for the three ordinary cases. The 288-qubit control used zero. The 360-qubit admission control retained its historical \(d\leq24\) metadata but emitted no checked dimension or distance claim. There were no observed contradictions or worker failures; every refusal/incomplete status remains in the JSONL.

## Independent qldpc construction and rank comparison

Separate workers used pinned `qldpc==0.4.1` and received **only** cyclic orders and polynomial exponent lists. They constructed `BBCode({x:ell,y:m}, A, B, field=2)` independently of the native matrices. The variable order was explicitly checked as `(x,y)`. Raw GF(2) `row_space()` calculations supplied X/Z ranks; family parameter or distance caches were not used.

For 72, 90, 144, and 288 qubits, the foreign raw checks were identical to the native checks in their original row/physical order, and all ranks and dimensions agreed. Identity site and row maps passed native XOR checks. A predeclared simultaneous coordinate-inversion alternative was available but was not needed. Parameter agreement alone would not have accepted a differing raw presentation.

Foreign distance methods were disabled before instance construction, and no distance metadata or infeasible foreign distance search was queried. Each worker had a 60-second timeout covering imports, construction, and rank computation, with bounded input axes and returned data. Foreign/JIT workspace and import allocation are outside the native payload proxies. Differential agreement is not a formal proof of either implementation.

The foreign environment recorded NumPy 2.4.6, galois 0.4.11, numba 0.65.1, and SymPy 1.14.0. Native package, driver, qldpc constructor-source, and galois array-source hashes are retained with the raw observations. Elapsed times are diagnostic only; no speed comparison is claimed. All generated records and caches remain ignored by Git.

These results audit known finite code presentations under declared budgets. They do not establish new codes, the unclosed published distance equalities, circuit-level fault tolerance, or asymptotic performance.
