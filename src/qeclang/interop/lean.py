"""Compile generated Boolean-literal proofs against a caller-selected Lean project."""
from pathlib import Path
import subprocess
import tempfile


def check_literal_source(source, *, project, filename, timeout, runner=subprocess.run):
    """Check the project and one temporary source file under per-command timeouts."""
    if filename not in ('Witness.lean', 'Exclusion.lean', 'Coverage.lean', 'Minimum.lean'):
        raise ValueError('unknown literal proof filename')
    options = dict(cwd=project, check=True, timeout=timeout, capture_output=True, text=True)
    runner(['lake', 'build', 'QECLang'], **options)
    with tempfile.TemporaryDirectory(prefix='qeclang-lean-') as directory:
        target = Path(directory) / filename
        target.write_text(source, encoding='utf-8')
        runner(['lake', 'env', 'lean', str(target)], **options)
