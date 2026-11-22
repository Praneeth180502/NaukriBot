import sys
from pathlib import Path

# Automatically inject venv/Lib/site-packages so imports succeed regardless of shell python
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

for _vdir in [_REPO_ROOT / "venv", _REPO_ROOT / ".venv"]:
    _win_sp = _vdir / "Lib" / "site-packages"
    if _win_sp.is_dir() and str(_win_sp) not in sys.path:
        sys.path.insert(0, str(_win_sp))
    for _psp in _vdir.glob("lib/python*/site-packages"):
        if _psp.is_dir() and str(_psp) not in sys.path:
            sys.path.insert(0, str(_psp))
