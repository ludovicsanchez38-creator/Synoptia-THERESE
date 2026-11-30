"""Le validateur Office réserve les attributs et imports aux API publiques."""

import pytest
from app.services.skills.code_executor import validate_code


@pytest.mark.parametrize("code", [
    "texte = fiche._brouillon",
    "fiche._brouillon = 'à relire'",
    "del fiche._brouillon",
    "texte = f'Brouillon : {fiche._brouillon}'",
])
def test_refuse_un_attribut_prive_sans_executer_le_code(code):
    valide, raison = validate_code(code)

    assert not valide
    assert "attribut privé" in raison.lower()


@pytest.mark.parametrize("code", [
    "from paquet import _brouillon",
    "from paquet._brouillon import nouvelle_fiche",
    "import paquet._brouillon as fiche",
])
def test_refuse_un_nom_prive_dans_un_import(code):
    valide, raison = validate_code(code)

    assert not valide
    assert "import privé" in raison.lower()


def test_conserve_les_api_publiques_et_le_texte_dans_le_document():
    assert validate_code(
        "from collections import Counter as _Compteur\n"
        "cellule.value = 'Le texte mentionne fiche._brouillon'\n"
        "cellule.comment = Comment(texte, 'THÉRÈSE')\n"
        "# La chaîne cellule._brouillon peut être citée en commentaire\n"
    ) == (True, "")
