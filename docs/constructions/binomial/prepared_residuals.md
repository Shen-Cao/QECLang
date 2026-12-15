# Matched measurements of prepared residual classification

[Documentation](../../README.md) / [Constructions](../README.md) / [Binomial codes](README.md)

The one-shot classifier checks the construction's distance certificate and builds a coordinate section for every error/correction pair. The prepared producer and independent Euler reader can each do this once for an ordered series of jobs. The batch format also records an identity for each job and binds the complete expected workload. This experiment measures all three paths on identical inputs and checks the same syndromes, physical weights, classifications and component bits. [Source preparation and receipt format](residual_batches.md) · [One-shot physical validation](residuals.md).

## Fixed workloads

Each comparison uses the first 1, 16 or 256 jobs of the same fixed 256-job list.

| Workload | Geometry | Stabilizer / logical / detectable at 256 jobs |
|---|---|---:|
| Empty | 48-qubit `Z₄ × Z₆` rectangle | 256 / 0 / 0 |
| Decoder, `p=0.04` | Same rectangle, seed 104723 | 246 / 10 / 0 |
| Decoder, `p=0.10` | Same rectangle, seed 130363 | 197 / 59 / 0 |
| Translated skew | 30 qubits on `Z₃ × Z₅`, step directions (1,1) and (1,2) before origin wrapping | 96 / 128 / 32 |
| Hidden components | `12T` qubits on `Z₂ × Z₃ × Zₜ`, with `T=2¹⁰²³+1` disconnected components | 96 / 128 / 32 |

The two decoder workloads regenerate the physical errors from the earlier experiment, verify the frozen stream digests and decode each syndrome once. All three methods receive the resulting error and correction words unchanged. The skew workload exercises loops, Y overlaps, generator products and nonzero corrections. The large input uses axes on the first two group factors and cycles through the first, middle and last hidden component. Its expected outcomes follow from the chosen rectangular loops, stabilizer boundaries and cancellations. A native logical frame and a physical period-pairing oracle check the other workloads. Workload preparation, decoder execution and the external oracle are outside every timed interval.

For each workload size the driver takes three measurements per method, rotating the order of the methods so each runs first, second and third. Every measurement starts with fresh contexts. Each method includes both production and a fresh independent inspection. One-shot inspection additionally checks that each retained Pauli pair and certificate matches its declared input. Direct inspection receives the external raw job and the producer's compact mathematical facts. Batch inspection receives the complete externally supplied declaration as its verification target and checks ordinals, job digests and all scientific rows. Timers cover the calls on in-memory data, including hashing and accounting performed inside an API. Canonical JSON serialization for size measurement, file I/O and the benchmark's fact comparisons are outside the timers.

## Observed wall times

The frozen code and driver at commit `d9c6962` ran on CPython 3.12.12. Values below are the median of three complete production-plus-inspection measurements, including any preparation. Each cell gives **one-shot / direct prepared / batch**, in milliseconds. Prefixes at different sizes overlap. The timing repetitions reuse the same declared observations.

| Workload | 1 job (ms) | 16 jobs (ms) | 256 jobs (ms) |
|---|---:|---:|---:|
| Empty | 0.16 / 0.19 / 0.28 | 1.93 / 0.38 / 0.73 | 29.48 / 4.45 / 7.73 |
| Decoder, 0.04 | 0.23 / 0.23 / 0.34 | 2.50 / 0.59 / 1.12 | 31.11 / 5.42 / 10.77 |
| Decoder, 0.10 | 0.29 / 0.16 / 0.28 | 2.44 / 0.79 / 1.26 | 38.65 / 10.61 / 17.29 |
| Translated skew | 0.13 / 0.15 / 0.24 | 2.83 / 1.17 / 1.64 | 41.99 / 15.24 / 21.00 |
| Hidden components | 0.16 / 0.18 / 0.27 | 3.00 / 0.94 / 1.44 | 46.51 / 11.97 / 17.75 |

For the 256-job `p=0.10` workload, the complete ranges were 37.32–38.74 ms one-shot, 10.56–10.80 ms direct prepared, and 17.18–21.93 ms batch. Both prepared methods finished sooner than one-shot at all measured 16- and 256-job conditions. The batch also validates the full ordered manifest and constructs or checks a portable receipt. These measurements apply to the specified data, representations and independent verification paths.

The direct API exposes separate setup and per-job phases. The table uses medians for each phase at 256 jobs. The last two columns divide the measured marginal phase by 256. Separate phase medians can come from different repetitions, so their sum need not reproduce a median complete time.

| Workload | Producer setup (µs) | Reader setup (µs) | Classification per job (µs) | Inspection per job (µs) |
|---|---:|---:|---:|---:|
| Empty | 102.7 | 83.2 | 4.6 | 10.6 |
| Decoder, 0.04 | 92.5 | 85.2 | 9.1 | 11.7 |
| Decoder, 0.10 | 83.9 | 91.9 | 19.7 | 21.1 |
| Translated skew | 94.9 | 90.5 | 31.8 | 27.1 |
| Hidden components | 139.8 | 114.8 | 19.7 | 26.1 |

## Work and serialized sizes

At `p=0.10` each one-shot classification on the 48-qubit rectangle incurred 42 arithmetic groups for source preparation. The complete 256-job list charged 10,752 producer groups and 11,098 reader groups. Direct preparation and batching each charged 42 producer groups and 232 reader groups in total, including both preparation stages. They returned the same 197 successful recoveries and 59 logical failures. At `p=0.04` the corresponding one-shot totals were 10,752 and 8,412, compared with 42 and 90 after preparation. Source preparation removes repeated arithmetic. The sparse edge and vertex work for each actual residual remains in the per-job ledger.

The following byte counts use canonical ASCII JSON without a trailing newline. The input column is the construction manifest plus its original distance certificate plus the external workload. Each total adds the complete producer output to that common input. The one-shot and direct outputs are JSON arrays of all returned records. The batch output is a single receipt. These totals account for all supplied input even when a one-shot receipt repeats the raw Paulis or a batch repeats the shared certificate. Direct fact arrays need their context and supplied jobs for independent evaluation. The batch has explicit binding to the caller's declared order and inputs.

| 256-job workload | External workload alone | All common input | Input + one-shot records | Input + direct facts | Input + batch receipt |
|---|---:|---:|---:|---:|---:|
| Empty | 20,283 | 20,922 | 235,963 | 151,227 | 98,339 |
| Decoder, 0.04 | 35,169 | 35,808 | 266,139 | 166,517 | 113,638 |
| Decoder, 0.10 | 40,265 | 40,904 | 278,239 | 173,521 | 120,643 |
| Translated skew | 28,847 | 29,487 | 258,574 | 165,018 | 111,889 |
| Hidden components | 282,118 | 284,304 | 1,130,505 | 469,054 | 417,405 |

For the 256-job `p=0.10` stream the batch receipt itself occupied 79,739 bytes. At one job, common input plus batch occupied 2,133 bytes and common input plus the one-shot array occupied 1,771 bytes. The shared header has a measurable fixed cost. In the hidden-component workload, high site labels make the external workload itself the largest part of the batch exchange.

## Workload identity and bounded prefixes

Nine controls exercised the portable reader. Replacing an absent correction with an explicit identity, swapping distinct jobs with the same mathematical residual, and changing only a receipt's workload digest to match a substituted manifest all failed verification. Changing the weight in the third scientific row was rejected after the first two rows verified.

A one-case producer budget stopped at ordinal one. Strict inspection reported `incomplete` and prefix inspection verified exactly one job. A shared four-site-input budget admitted two jobs and stopped on the third. Changing the unprocessed suffix invalidated the case-limited receipt even under prefix inspection. An independently case-limited reader reported budget exhaustion on a complete receipt. Checked prefixes establish the scientific results only for the returned ordinals.

## Reproduction

```sh
mkdir -p output
PYTHONPATH=src python scripts/benchmark_prepared_residuals.py \
  --artifacts-dir output/prepared-jobs > output/prepared-measurements.jsonl
qeclang binomial-residual inspect-batch output/prepared-jobs/rectangle_p10/manifest.json \
  output/prepared-jobs/rectangle_p10/workload.json output/prepared-jobs/rectangle_p10/receipt.json
```

The optional artifacts directory must be fresh. Each full-size workload is saved beside its manifest, distance certificate, and complete batch receipt. The JSONL includes every method order, all raw stage timings, independent reader usage, canonical sizes, reference digests, negative controls and source provenance. The bundled four-job CLI example also demonstrates production from the external workload declaration. [Four-job example](residual_batches.md).
