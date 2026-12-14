import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def _vault_language():
    """Most fixtures in this suite are a Portuguese vault (## Fontes, catálogo em português): run them in "pt".
    Tests of the English defaults call i18n.configure("en") themselves."""
    from lib import i18n
    i18n.configure("pt", "Ana")
    yield
    i18n.configure("en", "")
