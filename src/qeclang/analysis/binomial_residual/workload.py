"""Bounded admission and source-bound identities for ordered residual workloads."""
from dataclasses import dataclass, field, replace
from hashlib import sha256

from qeclang.algebra.polynomial import WorkLimitExceeded
from .producer import BinomialResidualLimits, PAULI_SCHEMA


WORKLOAD_SCHEMA = "qeclang.binomial_residual_workload.v1"
BATCH_SCHEMA = "qeclang.binomial_residual_batch.v1"
USAGE_KEYS = ("steps", "input_sites", "residual_sites", "coordinate_steps", "located_vertices")


@dataclass(frozen=True, slots=True)
class ResidualBatchLimits:
    """Bound full workload admission separately from processing its prefix."""
    max_declared_jobs: int = 4096
    max_declared_sites: int = 1_000_000
    max_cases: int = 4096
    analysis: BinomialResidualLimits = field(default_factory=BinomialResidualLimits)

    def __post_init__(self):
        for key in ("max_declared_jobs", "max_declared_sites", "max_cases"):
            value = getattr(self, key)
            if type(value) is not int or not 0 <= value < 2**63:
                raise ValueError(f"{key} must be a nonnegative bounded integer")
        if not isinstance(self.analysis, BinomialResidualLimits):
            raise TypeError("analysis must be BinomialResidualLimits")


def zero_usage():
    return dict.fromkeys(USAGE_KEYS, 0)


def add_usage(total, delta):
    if type(delta) is not dict or delta.keys() != total.keys() or any(
            type(value) is not int or value < 0 for value in delta.values()):
        raise ValueError("invalid residual work counters")
    for key in USAGE_KEYS:
        total[key] += delta[key]


def remaining(limits, used):
    return replace(limits.analysis, max_steps=limits.analysis.max_steps-used["steps"],
                   max_input_sites=limits.analysis.max_input_sites-used["input_sites"],
                   max_coordinate_steps=limits.analysis.max_coordinate_steps-used["coordinate_steps"])


@dataclass(frozen=True, slots=True)
class _Word:
    x: tuple[int, ...]
    z: tuple[int, ...]

    def data(self):
        return {"schema": PAULI_SCHEMA, "x": list(self.x), "z": list(self.z)}


@dataclass(frozen=True, slots=True)
class ResidualJob:
    error: _Word
    correction: _Word | None
    digest: str

    def inputs(self):
        return self.error.data(), None if self.correction is None else self.correction.data()


@dataclass(frozen=True, slots=True)
class ResidualWorkload:
    jobs: tuple[ResidualJob, ...]
    digest: str
    declared_sites: int


def _admit_word(raw, n, bits, room):
    if (type(raw) is not dict or len(raw) != 3 or raw.get("schema") != PAULI_SCHEMA
            or type(raw.get("x")) is not list or type(raw.get("z")) is not list):
        raise ValueError("expected a sparse Pauli with X and Z support arrays")
    x, z = raw["x"], raw["z"]
    nx, nz = len(x), len(z)
    count = nx + nz
    if count > room:
        raise WorkLimitExceeded("complete workload exceeds max_declared_sites")
    # Validate the same immutable snapshot used to hash and subsequently process each job.
    word = _Word(tuple(x[:nx]), tuple(z[:nz]))
    if len(word.x) != nx or len(word.z) != nz or len(x) != nx or len(z) != nz:
        raise ValueError("sparse Pauli length changed during admission")
    for sites in (word.x, word.z):
        previous = -1
        for site in sites:
            if type(site) is not int:
                raise ValueError("expected an integer site index")
            if site.bit_length() > bits:
                raise WorkLimitExceeded("job site index exceeds max_integer_bits")
            if not previous < site < n:
                raise ValueError("job sites must be sorted, distinct and in range")
            previous = site
    return word, count


def _job_digest(source, ordinal, width, error, correction):
    # Lengths and site labels use unsigned big-endian encoding. The source
    # fixes width, and the tag distinguishes an absent correction from identity.
    result = sha256(b"qeclang.binomial_residual_job.v1\x00" + source + ordinal.to_bytes(8, "big"))
    result.update(bytes([correction is not None]))
    for word in (error, correction):
        if word is None:
            continue
        for support in (word.x, word.z):
            result.update(len(support).to_bytes(8, "big"))
            for site in support:
                result.update(site.to_bytes(width, "big"))
    return result.digest()


def admit_workload(workload, *, source, n, limits):
    """Freeze the entire declared list before processing or verifying any prefix."""
    if not isinstance(limits, ResidualBatchLimits):
        raise TypeError("expected ResidualBatchLimits")
    if (type(source) is not str or len(source) != 64 or
            any(ch not in "0123456789abcdef" for ch in source) or type(n) is not int or n < 1):
        raise ValueError("invalid workload source or blocklength")
    if (type(workload) is not dict or len(workload) != 2 or workload.get("schema") != WORKLOAD_SCHEMA
            or type(workload.get("jobs")) is not list):
        raise ValueError("expected a versioned, ordered residual workload")
    count = len(workload["jobs"])
    if count > limits.max_declared_jobs:
        raise WorkLimitExceeded("complete workload exceeds max_declared_jobs")
    raw_jobs = tuple(workload["jobs"][:count])
    if len(raw_jobs) != count or len(workload["jobs"]) != count:
        raise ValueError("workload length changed during admission")
    if n.bit_length() > limits.analysis.max_integer_bits:
        raise WorkLimitExceeded("workload source width exceeds max_integer_bits")
    width = max(1, ((n-1).bit_length()+7)//8)
    source_bytes = bytes.fromhex(source)
    cohort = sha256(WORKLOAD_SCHEMA.encode("ascii") + b"\x00" + source_bytes + count.to_bytes(8, "big"))
    jobs = []
    total = 0
    for ordinal, raw in enumerate(raw_jobs):
        if type(raw) is not dict or len(raw) != 2 or "error" not in raw or "correction" not in raw:
            raise ValueError("each job requires an error and an explicit correction or null")
        error, size = _admit_word(raw["error"], n, limits.analysis.max_integer_bits, limits.max_declared_sites-total)
        total += size
        correction = None
        if raw["correction"] is not None:
            correction, size = _admit_word(raw["correction"], n, limits.analysis.max_integer_bits,
                                           limits.max_declared_sites-total)
            total += size
        job_hash = _job_digest(source_bytes, ordinal, width, error, correction)
        cohort.update(job_hash)
        jobs.append(ResidualJob(error, correction, job_hash.hex()))
    return ResidualWorkload(tuple(jobs), cohort.hexdigest(), total)
