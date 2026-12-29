"""Le reçu arrive trop tard pour signaler le repli sur le gabarit."""
from unittest.mock import AsyncMock

import pytest
from app.services.retouche import geste
from app.services.retouche.commun import NonRetouchable
from docx import Document


@pytest.mark.parametrize("titre", ["Contrat de garde", "Fiche de pressage", "Liste de prêt"])
async def test_pertes_annoncees_sur_la_carte(db_session, tmp_path, monkeypatch, titre):
    p = tmp_path / "modele.docx"
    doc = Document()
    doc.add_heading(titre, 1)
    doc.add_paragraph("Remise du matériel le lundi de chaque semaine")
    doc.save(p)
    avant = p.read_bytes()
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=[geste._Source(p, p.name)]))

    def ambigu(*args):
        raise NonRetouchable("Deux valeurs pour le même champ", 1.0)

    monkeypatch.setattr(geste, "_essayer", ambigu)
    a = {"format": "docx", "content": "Remise du matériel le mardi de chaque semaine", "a_savoir": "Relire la date."}
    await geste.poser_la_retouche(a, db_session, "fil", "Change le jour")
    assert geste.CLE_RETOUCHE not in a and p.read_bytes() == avant
    assert all(mot in a["a_savoir"] for mot in ("Relire la date.", p.name, "mise en page", "champs", "images"))
