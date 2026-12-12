"""Constant-trial-storage commitments to ordered corrections and search decisions."""
from hashlib import sha256

from qeclang.workflow.json_input import canonical_json


_BP = ("converged", "osd0", "not_converged", "fallback_limit", "inconsistent", "inconsistent_priors")
_SEARCH = ("found", "weight_limit", "budget_exhausted")
_KEYS = _BP + _SEARCH + ("iterations", "nodes", "peak_nodes", "replaced")
ARMS = ("source", "target")
SECTORS = ("x", "z")


class Trace:
    def __init__(self):
        self._digest = sha256(b"qeclang.memory_pair_trace.v1\n")
        self.trials = 0
        self.sectors = {arm: {s: dict.fromkeys(_KEYS, 0) for s in SECTORS} for arm in ARMS}

    def add(self, trial, source, target):
        if trial["trial_index"] != self.trials:
            raise ArithmeticError("unexpected physical trial index")
        row = {"trial": trial, "source": source, "target": target}
        self._digest.update((canonical_json(row)+"\n").encode("ascii"))
        for arm in ARMS:
            for sector in SECTORS:
                part = row[arm][sector]
                counts = self.sectors[arm][sector]
                counts[part["bp_status"]] += 1
                counts["iterations"] += part["iterations"]
                search = part["search"]
                if search is not None:
                    counts[search["status"]] += 1
                    counts["nodes"] += search["nodes"]
                    counts["peak_nodes"] = max(counts["peak_nodes"], search["nodes"])
                counts["replaced"] += int(part["replaced"])
        self.trials += 1

    def finish(self, request):
        if self.trials != request["trials"]:
            raise ArithmeticError("incomplete decoder trace")
        for arm, sectors in self.sectors.items():
            branch = request[arm]
            for counts in sectors.values():
                attempts = sum(counts[k] for k in _SEARCH)
                stalls = counts["osd0"] + counts["not_converged"] + counts["fallback_limit"]
                if (sum(counts[k] for k in _BP) != self.trials
                        or counts["iterations"] > self.trials * request["iterations"]
                        or attempts != (stalls if branch is not None else 0)
                        or counts["replaced"] > counts["found"]
                        or counts["peak_nodes"] > (branch["max_nodes"] if branch else 0)
                        or counts["nodes"] > attempts * counts["peak_nodes"]):
                    raise ArithmeticError("inconsistent decoder work counters")
        return self._digest.hexdigest()
