"""Emit a compact toric distance-five/six workflow; no analysis or files are produced."""
import argparse
import json

from qeclang.constructions import LiftedProduct
from qeclang.constructions.records import to_dict
from qeclang.symbolic import GroupAlgebraElement, GroupAlgebraMatrix
from qeclang.workflow import Program


def build_program(side: int) -> Program:
    """Build only the documented sides 5 and 6, with explicit bounded requests.

    A=1+x and B=1+y over C_side × C_side retain the native toric VV/CC order.
    Executing the emitted program requires separate caller resource limits.
    """
    if type(side) is not int or side not in (5, 6):
        raise ValueError("this example supports only integer side 5 or 6")
    orders = (side, side)
    def matrix(terms):
        value = GroupAlgebraElement.from_terms(orders, terms)
        return GroupAlgebraMatrix(((value,),), 1, orders)
    construction = LiftedProduct(matrix(((0, 0), (1, 0))), matrix(((0, 0), (0, 1))))
    nodes = [
        {"id": "seed", "op": "lift.literal", "inputs": [],
         "params": {"construction": to_dict(construction)}},
        {"id": "code", "op": "lift.css", "inputs": ["seed"], "params": {}},
    ]
    for sector in ("x", "z"):
        nodes.extend([
            {"id": sector + "_exclusion", "op": "css.exclude", "inputs": ["code"],
             "params": {"sector": sector, "through": side - 1, "max_steps": 10_000_000}},
            {"id": sector + "_report", "op": "css.distance", "inputs": ["code"],
             "params": {"sector": sector, "max_weight": 0, "max_candidates": 0}},
            {"id": sector + "_upper", "op": "css.witness",
             "inputs": ["code", sector + "_report"], "params": {}},
            {"id": sector + "_distance", "op": "css.combine_distance",
             "inputs": ["code", sector + "_exclusion", sector + "_upper"], "params": {}},
        ])
    nodes.append({"id": "distance", "op": "css.full_distance",
                  "inputs": ["code", "x_distance", "z_distance"], "params": {}})
    return Program.from_dict({"schema": "qeclang.program.v1", "nodes": nodes,
                              "outputs": ["x_distance", "z_distance", "distance"]})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("side", type=int, choices=(5, 6))
    args = parser.parse_args()
    print(json.dumps(build_program(args.side).to_dict(), sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
