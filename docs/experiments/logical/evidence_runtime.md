# Maintaining the logical evidence readers

[Documentation](../../README.md) / [Experiments](../README.md) / [Logical interfaces](README.md)

The four logical experiments share the mechanics of moving evidence across
a process boundary. Each reader still decides what the bytes mean and which
claims it can verify. Use the commands and published pins in the individual
guides below from a source checkout.

## Taking delivery

Keep the expected candidate SHA-256 separately from the file being checked.
It binds the entire file, including its inner seal. The seal covers the
canonical object containing only `schema` and `body`. Anyone editing that object
can recompute the seal. Neither digest identifies the author.

1. `export` produces the candidate. The ports driver constructs a record.
   The other three drivers check and copy a fixed example.
2. `check` reads one bounded snapshot, verifies the supplied pin and local
   rules, then emits the complete new inspection.
3. `inspect` takes two snapshots in candidate then inspection order. It
   repeats the computation and compares every byte of the inspection.
   Only a match yields a receipt with the two file hashes.

Require exit code zero **before** using stdout. A refusal before delivery
leaves stdout empty. A failed write can leave a prefix, even a parseable
one. Discard it. The drivers report a short JSON diagnostic on writable
stderr. External termination may leave no diagnostic at all.

## Ownership and import boundaries

| Owner | Responsibility |
| --- | --- |
| [Evidence primitives](../../../scripts/evidence_runtime.py) | Standard library only. Static rejection labels, field sets, bounded snapshots, limit and pin syntax, byte binding, inner seal checks, receipts and complete writes. |
| [Checkout binding](../../../scripts/evidence_wire.py) | Connects the primitives to [workflow JSON](../../../src/qeclang/workflow/json_input.py). Handles canonical ASCII bytes, typed equality, envelope construction, argument errors and offline error mapping. |
| Drivers | Paths, grammar, choice of delivery timeout policy and optional producer access. Only the ports export has a live backend option. |
| Protocol readers | Input and output limits, admission order, work accounting, source and frame commitments, and every mathematical check. |

Use the top-level module names `evidence_runtime` and `evidence_wire` on the
checkout scripts path. Loading the same source under a second package name
can split exception identity. Legacy [static memory](../../../scripts/static_memory.py)
and its [contract](../../../scripts/static_checks/contract.py) re-export the
shared helpers for their callers. Logical readers have no import path through
these platform scripts. Their offline commands run with `python -I -B -S`.

The decoder checks bounds and canonical bytes before application rules.
A snapshot reads up to the byte limit plus one to detect overflow.
A canonical finite float can still fail a field requiring an integer.
For example, `-0` fails canonical round trip while `-0.0` retains its spelling.

## Differences to preserve

| Guide and reader | Order after the snapshots | Replay obligation |
| --- | --- | --- |
| [Ports](ports.md) · [reader](../../../scripts/port_checks/reader.py) | Parse submitted inspection JSON first if present. Bind candidate bytes before checking the envelope. Validate the fixed code and tables before charging gate visits. | Verify signed actions, feedback and composition. |
| [Joint Z](measurement.md) · [reader](../../../scripts/measurement_checks/reader.py) | Same early inspection parse and candidate binding. Reserve work after body keys. | Verify ports again, then the merge relation and both branch calculations. |
| [Magic supply](magic_supply.md) · [reader](../../../scripts/magic_checks/reader.py) | Admit the inspection envelope first. Admit the candidate envelope before binding its bytes. Check work, claims keys, parameters and local shapes. | Replay joint Z and its parent, injection and the nominal ledger. |
| [Joint X](four_site_measurement.md) · [reader](../../../scripts/four_site_checks/reader.py) | Prepare the candidate first, envelope before pin binding. Check the inspection's candidate, code and frame hashes before replay. | Rebuild the code and frame and check both physical calculations. |

The last two readers require a string schema before comparing versions
and check the newly issued inspection under output limits. The first two
treat even a non-string candidate version as unsupported. A well-shaped
wrong candidate hash in a resealed inspection stops joint X before replay.
The other three detect that discrepancy at the final byte comparison.

A timeout during computation is `timeout/interrupted`. During stdout delivery
the first two drivers report `output_io/delivery` for a timeout. The last
two retain `timeout/interrupted`. Ordinary write errors use `output_io/delivery`
in all four. Ports keeps its own backend exceptions and argument exit code 2.

Run `python -m pytest tests/test_evidence_runtime.py` for the shared
[counterexamples](../../../tests/test_evidence_runtime.py). Also run the
individual protocol tests when changing a helper. Successful example bytes
alone cannot detect a reordered refusal or a skipped replay.
