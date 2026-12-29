"""Le total d'une copie Word se relit dans les cellules effectivement écrites."""
from unittest.mock import AsyncMock

import pytest
from app.services.retouche import geste
from app.services.skills.additions import additions_fausses
from docx import Document

CAS = [
    ("Reliure", "Monte le prix des gardes", 0),
    ("Maroquinerie", "Refais le calcul du cuir", 1),
    ("Encadrement", "La baguette est à 65 €", 3),
]


def _rangs(rang, montant, total):
    lignes = [["Premier lot", f"{montant} €"], ["Second lot", "45 €"], ["Finition", "10 €"]]
    lignes.insert(rang, ["Total général", f"{total} €"])
    return [["Article", "Montant"], *lignes]


@pytest.mark.parametrize(("metier", "message", "rang"), CAS)
@pytest.mark.parametrize("total", [100, 120])
async def test_total_au_dessus_ou_entre_les_lignes(db_session, tmp_path, monkeypatch, metier, message, rang, total):
    doc = Document()
    doc.add_heading(metier, 1)
    tableau = doc.add_table(5, 2)
    for ligne, valeurs in zip(tableau.rows, _rangs(rang, 45, 100), strict=True):
        for case, valeur in zip(ligne.cells, valeurs, strict=True):
            case.text = valeur
    chemin = tmp_path / "offre.docx"
    doc.save(chemin)
    avant = chemin.read_bytes()
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=[geste._Source(chemin, chemin.name)]))
    lignes = _rangs(rang, 65, total)
    contenu = f"# {metier}\n\n" + "\n".join(f"| {a} | {b} |" for a, b in [lignes[0], ["---", "---"], *lignes[1:]])
    arguments = {"format": "docx", "content": contenu, "reprise": "corriger"}
    await geste.poser_la_demande_du_fil(arguments, [message], db_session, "fil")
    await geste.poser_la_retouche(arguments, db_session, "fil", message, "Ce qui fait 120 €.")
    assert chemin.read_bytes() == avant
    carte = arguments[geste.CLE_ECRAN]
    if total == 120:
        assert not carte.get("avis") and geste.CLE_A_REVOIR not in arguments
        assert not additions_fausses(contenu)
    else:
        assert "120" in " ".join(carte["avis"]) and "100" in " ".join(carte["avis"])
        assert "120" in arguments[geste.CLE_A_REVOIR]
        assert "120" in additions_fausses(contenu)[0]


def test_un_sous_total_ne_prend_pas_les_lignes_suivantes():
    assert not additions_fausses("| Lot | Montant |\n|---|---|\n| A | 15 € |\n| Sous-total | 15 € |\n| B | 25 € |")
