# QECLang

> [!NOTE]
> This project is incomplete and still under development. Most of the code was
> vibe-coded (written with heavy AI assistance) and still awaits thorough human
> review.

QECLang is a Python toolkit for quantum error correction research. Use it
to build a code from algebraic seeds, analyze its physical checks, save
verifiable distance bounds and compare decoders on the same errors.

**[Documentation](docs/README.md)** · [Getting started](docs/start/README.md) ·
[CLI reference](docs/start/cli.md) · [Python examples](docs/start/examples.md) ·
[Research results](docs/project/results.md)

## Try it

The binary core requires Python 3.11 or newer and has no third-party
runtime dependencies. From the repository root in a virtual environment, run

```sh
python -m pip install -e .
qeclang inspect --code steane
qeclang distance --code steane --max-weight 3
```

Steane encodes one logical qubit in seven physical qubits. The X and Z
results both report `exact`, with lower and upper bounds of three.
Try `--max-weight 1` to see what remains known when the search stops
early. The [first workflow](docs/start/first_workflow.md) checks a proof
of distance three from a saved run.

## How the pieces fit together

- **Represent a code.** [Based chain complexes](docs/foundations/research.md#based-chain-complexes-and-css-codes)
  retain the physical basis needed for CSS distance. [Other representations](docs/foundations/design.md)
  record stabilizer signs, gauge subsystems or a finite encoding.
- **Keep the structure.** [Lifted products and cyclic families](docs/constructions/README.md)
  expose symbolic rank and distance methods before binary expansion.
- **Check a claim.** [Analysis](docs/analysis/README.md) separates logical
  witnesses, weight exclusions and numerical evidence. [Workflows](docs/workflows/README.md)
  record the inputs, budgets and checks for each step.
- **Measure recovery.** [Decoding](docs/decoding/README.md) and
  [memory experiments](docs/experiments/memory/README.md) distinguish
  matching the syndrome from recovering the encoded state.

A finite check profile alone cannot establish that a family is qLDPC.
See [implemented scope and limitations](docs/project/README.md) for
backend costs, verification boundaries and open research questions.

## Two finite results

For binary scalar cyclic lifts of order 63 with five terms in each seed
and at least 28 logical qubits, the maximum distance is **ten**. The
[attaining code](examples/constructions/cyclic_126_30_10.json) has
parameters `[[126,30,10]]`. The [portable proof](docs/experiments/order_63/compact.md)
covers 125,102,880 ordered support pairs. At exactly 28 logical qubits
the maximum is eight. See the [research note](report/order_63.tex) and
[reproduction guide](docs/experiments/order_63/README.md).

For a [29-site simplex–repetition code](docs/decoding/simplex/README.md)
under independent Z flips with perfect syndromes, the
[logical decision calculation](docs/decoding/simplex/crossing.md#full-decision-envelope)
covers all 4,096 syndromes over the full probability interval, including
ties and impossible observations.

## Repository

[Library and CLI](src/qeclang/) · [Examples](examples/) · [Scripts](scripts/) ·
[Tests](tests/) · [Lean proofs](formal/README.md) · [LaTeX reports](report/README.md)

See [optional backends](docs/start/README.md#optional-packages) for
numerical analysis, recovery optimization, Stim and qLDPC interoperability.
The [development guide](docs/project/development.md) covers testing,
documentation and reproducible study records.
