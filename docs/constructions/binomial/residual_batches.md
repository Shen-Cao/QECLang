# Reusing a checked binomial source across residuals

[Documentation](../../README.md) / [Constructions](../README.md) / [Binomial codes](README.md)

A batch fixes one construction, one distance certificate and one ordered list of error/correction pairs. The producer checks the certificate and prepares the coordinate section once. The independent reader prepares its own physical graph analysis once. Each classifies the supplied shots with fresh per-shot state. The compact receipt stores the source evidence once.

```sh
mkdir -p output
qeclang binomial-distance certify examples/constructions/binomial_rectangle.json \
  --format certificate > output/rectangle-distance.json
qeclang binomial-residual batch examples/constructions/binomial_rectangle.json \
  output/rectangle-distance.json examples/paulis/rectangle_workload.json > output/rectangle-batch.json
qeclang binomial-residual inspect-batch examples/constructions/binomial_rectangle.json \
  examples/paulis/rectangle_workload.json output/rectangle-batch.json
```

The example yields four classifications in order. The identity is a stabilizer, the Z loop is logical, the same loop followed by its correction is a stabilizer, and a single Y is detectable. Their physical weights are 0, 4, 0 and 1. [Workload](../../../examples/paulis/rectangle_workload.json) · [Syndrome and winding conventions](residuals.md).

## Work and prefix semantics

- `--max-declared-jobs` and `--max-declared-sites` bound admission of the entire caller-supplied workload, including an unprocessed suffix. The site count sums all X and Z entries of every error and correction. A Y contributes one entry in each sector.
- `--max-cases` bounds the attempted jobs. Arithmetic, processed input sites and coordinate work have shared ceilings supplied by `--max-steps`, `--max-input-sites` and `--max-coordinate-steps`. The header reports preparation work and aggregate work. Each completed row reports its own expenditure.
- A complete batch covers every declared ordinal exactly once. A stopped batch contains its completed prefix and a marker for the first uncompleted job. Work consumed by a refused job contributes to the total. An empty workload can complete with a zero case allowance.
- `inspect-batch` checks the receipt against the expected workload supplied by the caller. `--allow-prefix` accepts a verified, explicitly stopped prefix. The reader reports its own work and the number of cases it verified. The marker describes a historical stop. The scientific verdict concerns the checked prefix of the specified workload.

For example, passing `--max-cases 2` to the production command completes the first two jobs and returns exit code 2. Inspection under `--allow-prefix` can verify those two jobs. Changing any input in the declared suffix changes the workload identity. The caller can also set fresh inspection caps.

## Workload identity

The schema `qeclang.binomial_residual_workload.v1` has one `jobs` array. Each entry contains a sparse Pauli `error` and a `correction` that is either a sparse Pauli or JSON null. Entries are admitted as immutable snapshots. A missing correction and an explicitly supplied identity correction have different encodings. Two decompositions that yield the same residual can also have different identities.

The job digest is SHA-256 over the following concatenation.

1. The ASCII string `qeclang.binomial_residual_job.v1`, one zero byte, and the 32 binary bytes of the construction fingerprint.
2. The zero-based ordinal as an unsigned eight-byte big-endian integer, followed by a single correction-presence byte (0 or 1).
3. The error, followed by the correction when present. Each Pauli contributes its X then Z support. Each support starts with an unsigned eight-byte big-endian length followed by its sorted site indices. Every site uses the same unsigned big-endian width, the smallest positive number of bytes that can encode the largest site index of this construction.

The workload digest is SHA-256 over the ASCII workload schema, one zero byte, the binary construction fingerprint, the eight-byte big-endian job count and the ordered 32-byte job digests. The verifier recomputes these identities from the external workload and checks each scientific outcome. A sender who supplies both a receipt and a different manifest is declaring a different experiment. The caller supplies or pins the intended manifest.

## Repeated calls in Python

```python
from qeclang.analysis.binomial_residual import prepare_binomial_residual

prepared = prepare_binomial_residual(lift, certificate)
if prepared.status == "prepared":
    identity = {"schema": "qeclang.sparse_pauli.v1", "x": [], "z": []}
    result = prepared.context.classify(identity)
    assert result["classification"] == "stabilizer"
```

The in-memory context holds the verified source and coordinate section. Each direct call reports compact facts under its own per-shot allowance. Use `run_residual_batch` for shared ceilings and a portable ordered receipt. The one-shot command remains available for a single self-contained record. [Matched batch experiment](prepared_residuals.md).
