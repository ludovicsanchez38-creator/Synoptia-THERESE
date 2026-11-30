"""Les deux racines de collecte neutralisent un trousseau hérité."""

import subprocess
import sys
from pathlib import Path

import pytest

_VERIFICATION = """
import os
import runpy
import sys

import keyring
from keyring.backends.fail import Keyring as Neutralise
from keyring.backends.null import Keyring as Disponible

os.environ['PYTHON_KEYRING_BACKEND'] = 'keyring.backends.null.Keyring'
keyring.set_keyring(Disponible())
runpy.run_path(sys.argv[1])
assert isinstance(keyring.get_keyring(), Neutralise), 'Le backend déjà chargé reste disponible'
assert os.environ['PYTHON_KEYRING_BACKEND'] == 'keyring.backends.fail.Keyring', 'Le backend hérité reste disponible'
"""


@pytest.mark.parametrize("conftest", ["tests/conftest.py", "src/backend/tests/conftest.py"])
def test_le_harnais_neutralise_le_trousseau_avant_d_importer_l_application(conftest):
    depot = Path(__file__).resolve().parents[1]
    resultat = subprocess.run(
        [sys.executable, "-c", _VERIFICATION, conftest],
        cwd=depot,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert resultat.returncode == 0, resultat.stderr
