"""D-117: the script that builds the bundled list hashes passwords as the app looks them up."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from hbudget.db import users

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('common_passwords', ROOT / 'scripts' / 'common_passwords.py')
assert spec and spec.loader
script = importlib.util.module_from_spec(spec)
spec.loader.exec_module(script)


def test_the_script_and_the_app_agree(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = tmp_path / 'list.txt'
    src.write_text('short\nAlphaBravoCharlie\nalphabravocharlie\nzulu-yankee-xray\n', encoding='utf-8')
    script.main(str(src))
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith('# ') and len(lines) == 3          # header, short one left out, case folded together
    assert set(lines[1:]) == {users._common_key('ALPHABRAVOCHARLIE'), users._common_key('zulu-yankee-xray')}
    assert all(len(k) == 14 and k.isalpha() for k in lines[1:])
