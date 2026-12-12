from importlib import import_module
import json
from pathlib import Path

import pytest


@pytest.fixture
def script(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[2] / "scripts"))
    return import_module("rate_optimum.compact_extract")


def _assessment(s, t, *, witness=None):
    chart = {"order": 21, "sectors": {"z": {"s": hex(s), "t": hex(t), "t_prime": "0x211", "s_prime": "0x19"}}}
    nodes = [{"op": "lift.import_cyclic_chart", "params": {"certificate": chart}}]
    if witness is not None:
        certificate = {"sector": "z", "operator": hex(witness)}
        nodes.append({"op": "css.import_witness", "params": {"certificate": {"certificate": certificate}}})
    return {"receipt": {"program": {"nodes": nodes}}}


@pytest.mark.parametrize("s,t,witness", [(0x30b, 0x4413, None), (0x800f, 0x2087, 0x1200c0101)])
def test_component_embedding_uses_local_block_width(script, s, t, witness):
    a, b = script._expand(s, 3), script._expand(t, 3)
    p, q = script._witness(a, b, _assessment(s, t, witness=witness))
    script._check(a | (b << 63), p | (q << 63))
    assert (p.bit_count() + q.bit_count()) == 6
    assert all(i % 3 == 0 for i in script.audit._sites(p | q))
    with pytest.raises(ValueError, match="chart"):
        script._witness(a, b, _assessment(s, t ^ 1))


def test_reconstructs_least_seed_key_and_skips_weight_ten_words(script, monkeypatch, tmp_path, capsys):
    s, t = script._expand(0x30b, 3), script._expand(0x4413, 3)
    p, q = script._expand(0x211, 3), script._expand(0x19, 3)
    images = list(script.common.images(s, t, p, q))
    least, operator = min(images)

    def residues(masks):
        assert masks == [0x208040240209, 0x2040010200081]
        return {key for key, _ in images}, {}

    monkeypatch.setattr(script.common, "residues", residues)
    groups = [{"bound": {"word": word}} for word in ("0x2040010200081", "0x1001201041249", "0x208040240209")]
    source = {"a": {"entries": [[[[i] for i in (0, 36, 39, 54, 60)]]]},
              "b": {"entries": [[[[i] for i in (0, 3, 12, 30, 42)]]]}}
    evidence = {"cover": {"groups": [{"construction": source}]}, "assessments": [_assessment(0x30b, 0x4413)]}
    data = {"screen": {"groups": groups}, "evidence": [evidence], "maximum": 999}
    path = tmp_path / "source.json"
    path.write_text(json.dumps(data))
    script.main([str(path)])
    wire = capsys.readouterr().out
    assert wire == json.dumps(json.loads(wire), sort_keys=True, separators=(",", ":")) + "\n"
    result = json.loads(wire)
    assert result["operators"] == [list(script.audit._sites(operator))]
    script._check(least, operator)
    with pytest.raises(ValueError, match="residual pairs"):
        script.extract({**data, "evidence": []})


def test_bad_words_and_duplicate_keys_are_rejected(script, tmp_path):
    with pytest.raises(ValueError, match="syndrome"):
        script._check(3 | (3 << 63), 1)
    with pytest.raises(ValueError, match="nonmembership"):
        script._check(3 | (3 << 63), 3 | (3 << 63))
    bad = tmp_path / "bad.json"
    bad.write_text('{"screen":{},"screen":{}}')
    with pytest.raises(SystemExit) as failure:
        script.main([str(bad)])
    assert failure.value.code == 2
