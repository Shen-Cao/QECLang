# Get started with QECLang

[Documentation](../README.md)

How few physical qubits can a logical error affect while escaping every
check? Calculate this minimum, the **distance**, for the built-in Steane
code. Then limit the search to see what you can still prove.

## Install the core

Use Python 3.11 or newer. Run these commands in a POSIX shell from the
repository root, the directory containing [pyproject.toml](../../pyproject.toml).

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
```

The core has no third-party runtime dependencies. The editable install adds
the `qeclang` command to the virtual environment. In a new shell, return to
the repository root and run `. .venv/bin/activate` again.

## Inspect the code

```sh
qeclang inspect --code steane
```

Look for `"n": 7` and `"k": 1` in the JSON. Seven physical qubits encode one
logical qubit. Steane is a CSS code, so it has separate sets of X and Z
checks. Each set has rank three, leaving `7 - 3 - 3 = 1` logical qubit.

## Find the distance

The weight of an operator counts the qubits where it acts nontrivially.
Search for a logical error of weight at most three.

```sh
qeclang distance --code steane --max-weight 3
```

The `x` and `z` sections give the same result here.

| Field | Value | How to read it |
| --- | --- | --- |
| `witness` | `97` | The bit mask `1100001` selects qubits 0, 5 and 6, counting from the right. Its weight is three. |
| `searched_through` | `2` | The search ruled out all lighter logical operators. |
| `lower_bound`, `upper_bound` | `3`, `3` | The bounds meet, so `status` is `exact`. |

The witness already supplies the upper bound. That is why the search
stops after checking the seven single qubits and 21 pairs in each sector.
The CSS distance is the smaller of the two sector distances. You have
recovered the Steane parameters **`[[7,1,3]]`** in `[[n,k,d]]` order.

## Try a smaller search

```sh
qeclang distance --code steane --max-weight 1
```

Now each sector reports `weight_limit` and bounds `[2, 3]`. The same witness
is available from the initial algebraic calculation. The search left the
pairs unchecked, so this run alone leaves distance two possible.

## Optional packages

Install only the extras needed by the example. For instance,
`python -m pip install -e '.[numeric]'` adds NumPy and SciPy.

| Extra | Use |
| --- | --- |
| `numeric` | Dense semantics and SciPy/HiGHS optimization |
| `sdp` | Fixed-encoding recovery with CVXPY and SCS |
| `circuits` | Stim circuit and detector simulations |
| `qldpc` | Interchange with the pinned external qLDPC package |
| `dev` | Tests, Ruff and the numerical dependencies |

## Next steps

- Find a command in the [CLI reference](cli.md).
- [Save and check a distance proof](first_workflow.md) for the same code.
- [Run examples by task](examples.md), from constructing a code in Python
  to simulating a noisy memory circuit.
- Explore [code representations](../foundations/design.md) and
  [Python API conventions](../foundations/api.md).
- Try other [distance methods](../analysis/README.md) or
  [decode errors](../decoding/README.md).
- See [development setup](../project/development.md) for optional backends and tests.
