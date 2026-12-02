"""Component index from the maximal minors of the finite-abelian presentation."""
from .binomial_lattice import gcd_pair


def component_index(source, work):
    """Compute [G:<P,Q>] on an admitted source, independently of its kernel basis.

    The columns of [diag(m_i) | P | Q] generate a full-rank sublattice of
    Z^r. Its index is the gcd of its maximal minors. A minor replaces zero,
    one or two diagonal columns. Signs are immaterial for the gcd.

    Each visited replacement costs one group before its arithmetic, including
    zero minors. Euclidean divisions incur additional charges. Division by
    the omitted diagonal orders precedes multiplication, so every minor has
    magnitude at most twice the admitted group volume for signed differences
    |P_i|, |Q_i| < m_i. Only the running gcd is retained.
    """
    orders, p, q, volume = source.orders, source.p, source.q, source.volume
    divisor = volume  # The minor with all diagonal columns.
    for i, order in enumerate(orders):
        for step in (p[i], q[i]):
            if divisor == 1:
                return 1
            work.charge()
            minor = (volume // order) * step
            divisor = gcd_pair(divisor, abs(minor), work)
    for i, order in enumerate(orders):
        for j in range(i):
            if divisor == 1:
                return 1
            work.charge()
            cross = p[i]*q[j] - p[j]*q[i]
            minor = (volume // order // orders[j]) * cross
            divisor = gcd_pair(divisor, abs(minor), work)
    return divisor
