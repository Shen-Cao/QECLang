"""Fixed, externally reconstructible inputs for the prepared residual benchmark."""
from hashlib import sha256
from random import Random

from binomial import residual_oracle as physical
from binomial.residual_protocol import subject
from benchmark_abelian_binomials import construction
from qeclang.analysis.binomial_distance import certify_binomial_distance
from qeclang.decoding import CSSBPDecoder

SIZES = (1, 16, 256)
RECTANGLE_DIGESTS = (
    "b75e0d4dbede4dc2457189835affad6972033e1a979ce2b6fe14a336ed6a46df",
    "8223650fb70509a25f1afa252e94602c031eb55d357646cc89db4c0533f2e8ae",
)
T = 2**1023 + 1
WORKLOAD_SCHEMA = "qeclang.binomial_residual_workload.v1"


def finite_job(ref, x, z, correction=None):
    cx, cz = correction or (0, 0)
    job = {"error": physical.pauli(x, z), "correction": None if correction is None else physical.pauli(cx, cz)}
    return job, physical.physical_facts(ref, x ^ cx, z ^ cz, check_frame=True)


def bundle(name, lift, proof, pairs, **metadata):
    jobs, expected = zip(*pairs)
    return {"name": name, "lift": lift, "proof": proof, "jobs": list(jobs), "expected": list(expected),
            "metadata": metadata}


def rectangle(data, p, seed, expected_digest):
    code = data["oracle"]["code"]
    decoder = CSSBPDecoder(code, 2*p/3, 2*p/3, max_iterations=20, min_sum_scale=.8, damping=0., llr_clip=50.,
                           fallback="osd0", max_osd_bits=24*49, max_variables=48, max_checks=24, max_edges=96)
    rng, digest, pairs = Random(seed), sha256(), []
    for _ in range(256):
        x = z = 0
        for site in range(code.n):
            if rng.random() < p:
                label = rng.randrange(1, 4)
                x |= (label & 1) << site
                z |= (label >> 1) << site
        digest.update(x.to_bytes(6, "little") + z.to_bytes(6, "little"))
        sx, sz = code.hx.matvec(z), code.hz.matvec(x)
        decoded = decoder.decode(sx, sz)
        if not decoded.success or (code.hx.matvec(decoded.z.error), code.hz.matvec(decoded.x.error)) != (sx, sz):
            raise ValueError("fixed rectangle workload lacked a validated syndrome correction")
        pairs.append(finite_job(data["oracle"], x, z, (decoded.x.error, decoded.z.error)))
    if digest.hexdigest() != expected_digest:
        raise ValueError("rectangle physical errors differ from the frozen M18 cohort")
    return bundle(f"rectangle_p{int(p*100):02}", data["lift"], data["proof"], pairs, physical_p=p, seed=seed,
                  stream_sha256=digest.hexdigest(), qubits=48, components=1)


def skew():
    orders = (3, 5)
    data = subject(orders, (1, 1), (1, 2), True)
    ref = data["oracle"]
    code, g, basis = ref["code"], ref["data"], ref["basis"]
    pairs = []
    for i in range(256):
        j = (i//8) % 15
        zx = physical.walk(g, "z", g["group"][j], basis[0])
        xq = physical.walk(g, "x", g["group"][j], basis[1])
        y = 1 << j
        cases = ((0, 0, None), (y, y, None), (0, zx, None), (xq, 0, None), (xq, zx, None),
                 (y, y, (y, y)), (y, y ^ zx, (y, y)), (code.hx.rows[j], code.hz.rows[j], None))
        pairs.append(finite_job(ref, *cases[i % 8]))
    return bundle("translated_skew", data["lift"], data["proof"], pairs, orders=orders, basis=basis,
                  qubits=code.n, components=1)


def hidden():
    orders = (2, 3, T)
    lift = construction(orders, ((0, 0, 0), (1, 0, 0)), ((0, 0, 0), (0, 1, 0)))
    proof = certify_binomial_distance(lift)["certificate"]
    pairs = []

    def wire(x=(), z=()):
        return {"schema": "qeclang.sparse_pauli.v1", "x": sorted(x), "z": sorted(z)}

    def component(c, x=False, z=False):
        return {"component": c, "x": [0, int(x)], "z": [int(z), 0]}

    for i in range(256):
        cosets = (0, T//2, T-1)
        c, d = cosets[(i//8) % 3], cosets[(i//8+1) % 3]
        xloop = [(3+j)*T+c for j in range(3)]
        zloop = [c, 3*T+c]
        second = [d, 3*T+d]
        empty = {"x_checks": [], "z_checks": []}
        single = {"x_checks": [], "z_checks": [c, 2*T+c]}
        cases = ((wire(), None, 0, empty, []),
                 (wire([c]), None, 1, single, None),
                 (wire(z=zloop), None, 2, empty, [component(c, z=True)]),
                 (wire(x=xloop), None, 3, empty, [component(c, x=True)]),
                 (wire(xloop, zloop), None, 4, empty, [component(c, x=True, z=True)]),
                 (wire(xloop, zloop), wire(xloop, zloop), 0, empty, []),
                 (wire(z=zloop+second), None, 4, empty, [component(t, z=True) for t in sorted((c, d))]),
                 (wire([c, 3*T+c, 6*T+c, 8*T+c]), None, 4, empty, []))
        error, correction, w, syndrome, classes = cases[i % 8]
        category = "detectable" if classes is None else "logical" if classes else "stabilizer"
        expected = {"weight": w, "syndrome": syndrome, "basis": [[2, 0], [0, 3]],
                    "classification": category, "logical_components": classes}
        pairs.append(({"error": error, "correction": correction}, expected))
    return bundle("hidden_components", lift, proof, pairs, orders=orders, qubits=12*T, components=T)


def all_workloads():
    data = subject((4, 6), (1, 0), (0, 1), False)
    yield bundle("rectangle_empty", data["lift"], data["proof"],
                 [finite_job(data["oracle"], 0, 0) for _ in range(256)], qubits=48, components=1)
    yield rectangle(data, .04, 104723, RECTANGLE_DIGESTS[0])
    yield rectangle(data, .10, 130363, RECTANGLE_DIGESTS[1])
    yield skew()
    yield hidden()
