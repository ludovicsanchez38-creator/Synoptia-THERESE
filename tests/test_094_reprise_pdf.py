"""Le gabarit d'un PDF ne sait pas conserver les images du fichier joint."""
from unittest.mock import AsyncMock

import pytest
from app.services.retouche import geste
from app.services.skills.base import SkillParams
from app.services.skills.demande_de_document import note_sur_l_aspect
from app.services.skills.pdf_generator import PdfSkill


@pytest.mark.parametrize(("titre", "demande", "neuve"), [
    ("Stage de dessin", "Même programme pour le mercredi", "mercredi"),
    ("Tarif de la pension", "Corrige le jour sur le PDF", "vendredi"),
    ("Entretien du piano", "Déplace la visite sur ma fiche", "dimanche"),
])
@pytest.mark.parametrize("apres", [False, True])
async def test_image_perdue_dite_avant_accord(db_session, tmp_path, monkeypatch, titre, demande, neuve, apres):
    original = tmp_path / "atelier.pdf"
    ancien = "Rendez-vous jeudi matin dans le grand local en face du marché."
    contenu = ancien.replace("jeudi", neuve)
    original.write_bytes(PdfSkill(tmp_path)._construire(SkillParams(title=titre, content=ancien)))
    avant = original.read_bytes()
    sources = [geste._Source(original, original.name)]
    if apres:
        sources.insert(0, geste._Source(original, "copie.pdf", True, True, ancien))
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=sources))
    a = {"format": "pdf", "content": contenu, "reprise": "corriger", "a_savoir": "Relire la date."}
    await geste.poser_la_demande_du_fil(a, [demande], db_session, "fil")
    note = await geste.poser_la_retouche(a, db_session, "fil", demande)
    assert "logo" in a["a_savoir"] and original.name in a["a_savoir"] and "Relire la date" in a["a_savoir"]
    assert "logo" in note and "logo" in a["_aspect_inchange"]
    assert original.read_bytes() == avant and a["content"] == contenu


@pytest.mark.parametrize("demande", ["Tout en bleu", "Écris plus gros", "Mets les titres en vert"])
def test_couleur_ou_taille_dite_sur_la_carte_pdf(demande):
    a = {"format": "pdf", "content": "Calendrier des visites", "a_savoir": "Relire."}
    note_sur_l_aspect(a, demande)
    assert "mise en page standard" in a["a_savoir"] and "Relire." in a["a_savoir"]


async def test_autre_demande_sans_rapport(db_session, tmp_path, monkeypatch):
    piece = tmp_path / "autre.pdf"
    piece.write_bytes(PdfSkill(tmp_path)._construire(SkillParams(title="Grille des lots", content="Café doux à emporter")))
    monkeypatch.setattr(geste, "fichiers_du_fil", AsyncMock(return_value=[geste._Source(piece, piece.name)]))
    a = {"format": "pdf", "content": "Nous organisons un stage à la ferme."}
    assert not await geste.poser_la_retouche(a, db_session, "fil", "Écris une invitation.")
    assert "a_savoir" not in a
