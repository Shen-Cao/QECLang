from itertools import product

from qeclang.analysis.binomial_residual.section import prepare_section


def test_all_vertex_sections_agree_with_literal_cosets():
    class Counter:
        def charge(self):
            pass
    orders = (2,4,3)
    points = list(product(*(range(m) for m in orders)))
    for p,q in ((points[4],points[21]),(points[7],points[16]),(points[11],points[11])):
        section = prepare_section(orders,p,q,Counter())
        group = {tuple((i*a+j*b) % m for a,b,m in zip(p,q,orders))
                 for i,j in product(range(len(points)),repeat=2)}
        anchors = [min(tuple((t_i+h_i)%m for t_i,h_i,m in zip(t,h,orders)) for h in group) for t in points]
        representatives = sorted(set(anchors))
        for t,anchor in zip(points,anchors):
            index,(x,y) = section.locate(t)
            assert representatives[index] == anchor
            assert t == tuple((a+x*pi+y*qi)%m for a,pi,qi,m in zip(anchor,p,q,orders))
            assert 0 <= x < section.basis[0][0] and 0 <= y < section.basis[1][1]
