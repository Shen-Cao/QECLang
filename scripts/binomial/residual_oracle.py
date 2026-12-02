"""Finite physical reference for HNF logical classes on binomial CSS tori."""
from itertools import product

from abelian_binomial_oracle import add
from product_logical_oracle import physical_group
from qeclang.analysis.frames import CSSLogicalFrame


def scale(step, n, orders):
    return tuple(n*x % m for x, m in zip(step, orders))


def literal_hnf(data):
    """Find the first two independent return periods directly in the group."""
    orders, p, q = data["orders"], data["p"], data["q"]
    zero = (0,)*len(orders)
    volume = len(data["group"])
    a = next(i for i in range(1, volume+1) if scale(p, i, orders) == zero)
    for c in range(1, volume+1):
        for b in range(a):
            if add(scale(p, b, orders), scale(q, c, orders), orders) == zero:
                return [[a, 0], [b, c]]
    raise ArithmeticError("physical group lacked a finite vertical return period")


def walk(data, sector, start, period):
    """Lift a positive HNF-basis path to edges in the original VV/CC ordering."""
    orders, p, q = data["orders"], data["p"], data["q"]
    vertex = start
    if sector == "x":
        vertex = add(start, data["face_shift"], orders, -1)
    word = 0
    for length, axis in zip(period, ("p", "q")):
        if length < 0:
            raise ValueError("finite pairing oracle expects nonnegative HNF steps")
        for _ in range(length):
            if sector == "z":
                site = (data["labels"][add(vertex, data["a"][1], orders)] if axis == "p"
                        else len(data["group"])+data["labels"][add(vertex, data["b"][0], orders, -1)])
            else:
                site = (len(data["group"])+data["labels"][add(vertex, data["a"][0], orders, -1)] if axis == "p"
                        else data["labels"][add(vertex, data["b"][1], orders)])
            word ^= 1 << site
            vertex = add(vertex, p if axis == "p" else q, orders)
    return word


def prepare(orders, a, b, code):
    data = physical_group(orders, a, b)
    if (data["hx"], data["hz"]) != (code.hx.rows, code.hz.rows):
        raise ArithmeticError("literal check rows disagree with the native physical presentation")
    data.update(a=sorted(a), b=sorted(b))
    basis = literal_hnf(data)
    frames = [{s: [walk(data, s, anchor, word) for word in basis] for s in ("x", "z")}
              for anchor in data["anchors"]]
    if 2*len(frames) != code.k:
        raise ArithmeticError("component basis is incomplete for the native dimension")
    for i, a_frame in enumerate(frames):
        for j, b_frame in enumerate(frames):
            for x, z in product(range(2), repeat=2):
                left, right = a_frame["x"][x], b_frame["z"][z]
                if (code.hz.matvec(left) or code.hx.matvec(right)
                        or (left & right).bit_count() % 2 != int(i == j and x != z)):
                    raise ArithmeticError("physical period representatives failed syndrome or full intersection Gram matrix")
    return {"basis": basis, "frames": frames, "data": data, "code": code,
            "native_frame": CSSLogicalFrame.from_packed(code)}


def sites(word):
    result = []
    while word:
        bit = word & -word
        result.append(bit.bit_length()-1)
        word ^= bit
    return result


def pauli(x, z):
    return {"schema": "qeclang.sparse_pauli.v1", "x": sites(x), "z": sites(z)}


def physical_facts(oracle, x, z, *, check_frame=False):
    code = oracle["code"]
    sx, sz = code.hx.matvec(z), code.hz.matvec(x)
    comps = None
    if sx or sz:
        category = "detectable"
    else:
        comps = []
        for index, frame in enumerate(oracle["frames"]):
            bits = {"x": [(x & w).bit_count() % 2 for w in reversed(frame["z"])],
                    "z": [(z & w).bit_count() % 2 for w in reversed(frame["x"])]}
            if any(bits["x"]) or any(bits["z"]):
                comps.append({"component": index, **bits})
        category = "stabilizer" if code.hx.contains(x) and code.hz.contains(z) else "logical"
        if (category == "stabilizer") != (not comps):
            raise ArithmeticError("native row-space and canonical physical pairing tests disagree")
    if check_frame and oracle["native_frame"].residual_is_trivial(x, z) != (category == "stabilizer"):
        raise ArithmeticError("complete native frame disagrees with independent residual classification")
    return {"basis": oracle["basis"], "classification": category, "syndrome": {"x_checks": sites(sx), "z_checks": sites(sz)},
            "weight": (x | z).bit_count(), "logical_components": comps}
