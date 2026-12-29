from pathlib import Path
from runpy import run_path

import pytest


def test_lean_audit_binds_each_result_to_its_declared_theorem():
    root = Path(__file__).parents[1]
    check = run_path(str(root / 'scripts/check_formal.py'))['audit_dependencies']
    declarations = (root / 'formal/Audit.lean').read_text() + '\n#print axioms QECLang.extraFixture\n'
    names = [line.split()[-1] for line in declarations.splitlines() if line.startswith('#print axioms ')]
    lines = [f"'{name}' depends on axioms: [propext]" for name in names[:-1]]
    lines.append(f"'{names[-1]}' does not depend on any axioms")
    check(declarations, '\n'.join(lines))
    for changed in (lines[1:], lines + lines[:1], [line.replace('propext', 'Classical.choice') for line in lines],
                    [line.replace(names[-1], 'QECLang.unrelated') for line in lines]):
        with pytest.raises(ValueError):
            check(declarations, '\n'.join(changed))

    # The remaining declarations and reports still match if both omit the rank theorem.
    required = 'QECLang.BinaryRank.rank_certificate'
    index = names.index(required)
    without_rank = declarations.replace(f'#print axioms {required}\n', '')
    with pytest.raises(ValueError, match='missing or duplicate required theorem'):
        check(without_rank, '\n'.join(lines[:index] + lines[index + 1:]))
