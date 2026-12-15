# Save and check a Steane distance proof

[Documentation](../README.md) / [Getting started](README.md)

The [Steane program](../../examples/programs/exact_steane.json) establishes
distance three without enumerating candidate errors. Run it once, then
reproduce the run and independently check the saved evidence.

## Save the run

With the core installed and your virtual environment active, run these
commands from the repository root.

```sh
mkdir -p output
qeclang run examples/programs/exact_steane.json > output/steane-run.json
```

The program lists operations called nodes. The run record stores the steps
in `trace` and their results in `artifacts`. Each entry in `outputs` gives
the digest of a requested result. Follow the digest for the full distance.

```sh
python - <<'PY'
import json
from pathlib import Path

run = json.loads(Path("output/steane-run.json").read_text())
digest = run["outputs"]["distance"]
result = run["artifacts"][digest]["payload"]
print(run["status"], run["ledger"]["used"]["candidates"])
print(result["status"], result["lower_bound"], result["upper_bound"])
PY
```

Expect `completed 0` and `exact 3 3`. The first line describes execution.
The second gives the distance claim you will check below.

## Reproduce the run with strict replay

```sh
qeclang run examples/programs/exact_steane.json --replay output/steane-run.json
```

Look for `"matches": true`. Replay executes the program again and compares
the whole record, including the trace and budget use. Keep the same package
source, Python implementation and version, and execution options. A match
establishes reproducibility. Even a run that stopped at a limit can match.

## Check the saved evidence

Inspection checks the saved evidence against the program under the reader's
own limits. It can check this example without repeating the distance search.

```sh
qeclang run examples/programs/exact_steane.json --inspect output/steane-run.json > output/steane-check.json
python - <<'PY'
import json
from pathlib import Path

check = json.loads(Path("output/steane-check.json").read_text())
print(check["status"], len(check["claims"]))
print(check["reported_distance_nodes"])
for claim in check["claims"]:
    if "value" in claim:
        print(claim["node"], claim["status"], claim["value"])
PY
```

You should see seven checked claims, including three exact distances.

```text
checked 7
['x_report', 'z_report']
x_distance exact 3
z_distance exact 3
distance exact 3
```

The raw search reports appear separately in `reported_distance_nodes`.
With a zero candidate budget each search still constructs a logical operator
algebraically, giving the interval `[1, 3]`. The inspector derives the exact
result from the following evidence.

| Nodes | What the inspector establishes |
| --- | --- |
| `x_exclusion`, `z_exclusion` | The checks rule out nontrivial logicals of weights one and two in each sector. |
| `x_upper`, `z_upper` | Each sector has a weight-three operator that passes the checks and acts nontrivially on the logical qubit. |
| `x_distance`, `z_distance` | Combining the lower and upper bounds gives three in each sector. |
| `distance` | Taking the smaller sector distance gives three for this code. |

You can see the exclusion directly in the program's `hx` and `hz` rows.
Each qubit appears in a distinct, nonempty set of rows. An X error on one
qubit triggers at least one Z check. X errors on two different qubits
cannot cancel all the checks because their sets differ. Swapping X and Z
gives the same lower bound in the other sector.

For other programs, read `claims` for the specific results that inspection
established and `unverified` for what remains outside its scope. See
[workflows and evidence](../workflows/README.md) for limits, partial runs
and reuse of saved results.
