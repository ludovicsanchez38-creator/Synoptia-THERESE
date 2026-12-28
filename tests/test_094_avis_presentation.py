"""Le bilan de la présentation reste vérifiable, de la carte au reçu."""

from pathlib import Path

import pytest
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.commun import Bilan, NonRetouchable
from app.services.retouche.geste import recu, retoucher
from pptx import Presentation
from pptx.util import Inches

from tests.test_093_sur_une_page_dit_autrement import _joint

AVIS = "Vérifie la mise en page de la copie."
CONTENU = "## Équipe\n- Accueil\n- Animation\n- Rangement\n---\n## Inscriptions\nÀ la mairie"


async def _presentation(db_session, tmp_path, monkeypatch, message):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = tmp_path / "Missions.pptx"
    p = Presentation()
    for titre, texte in (("Équipe", "• Accueil\n• Animation"), ("Inscriptions", "À la mairie")):
        d = p.slides.add_slide(p.slide_layouts[6])
        d.shapes.add_textbox(Inches(1), Inches(1), Inches(8), Inches(1)).text = titre
        d.shapes.add_textbox(Inches(1), Inches(2), Inches(8), Inches(4)).text = texte
    p.save(str(chemin))
    await _joint(db_session, chemin, message)
    return chemin


@pytest.mark.parametrize("message", [
    "Ajoute une mission à l’équipe, le rangement.",
    "Rajoute le rangement sous Animation.",
    "Il manque une ligne pour le rangement sur la première diapo.",
    "On s’occupera aussi du rangement, complète la liste des missions.",
])
async def test_pas_de_promesse_sur_la_disposition(db_session, tmp_path, monkeypatch, message):
    chemin = await _presentation(db_session, tmp_path, monkeypatch, message)
    a = {"format": "pptx", "content": CONTENU}
    note = await poser_la_retouche(a, db_session, "fil", message)
    pose = a[CLE_RETOUCHE]
    copie = tmp_path / "copie.pptx"
    bilan = retoucher("pptx", chemin, pose["contenu"], copie, message=message)
    assert "Rangement" in " ".join(f.text for f in Presentation(str(copie)).slides[0].shapes if f.has_text_frame)
    assert bilan.en_clair() in note
    assert AVIS in a["_retouche_ecran"]["avis"]
    for texte in (note, recu(chemin.name, bilan)):
        assert "est gardée" not in texte and "pas bougé" not in texte
        assert AVIS in texte


async def test_la_note_reprend_les_reserves_de_la_carte(db_session, tmp_path, monkeypatch):
    message = "Rajoute le rangement."
    await _presentation(db_session, tmp_path, monkeypatch, message)
    reserve = "La troisième ligne est plus courte."
    monkeypatch.setattr("app.services.retouche.geste._essayer", lambda *args: Bilan(ajoutes=["Rangement"], gardes=["Local annexe"], avis=[reserve]))
    a = {"format": "pptx", "content": CONTENU}
    note = await poser_la_retouche(a, db_session, "fil", message)
    assert reserve in note and reserve in a["_retouche_ecran"]["avis"]
    assert AVIS in note
    assert "Local annexe" in note


async def test_si_la_disposition_echoue_le_gabarit_est_annonce(db_session, tmp_path, monkeypatch):
    message = "Rajoute le rangement."
    await _presentation(db_session, tmp_path, monkeypatch, message)

    def echec(*args):
        raise NonRetouchable("Deux cadres se recouvrent", part=1.0)

    monkeypatch.setattr("app.services.retouche.geste._essayer", echec)
    a = {"format": "pptx", "content": CONTENU}
    note = await poser_la_retouche(a, db_session, "fil", message)
    assert CLE_RETOUCHE not in a
    assert "mise en page de THÉRÈSE" in a["_aspect_inchange"] and a["_aspect_inchange"] in note


def test_la_reserve_accompagne_aussi_les_changements_de_couleur():
    from app.services.retouche.couleurs import Recoloration
    from app.services.retouche.recoloriage import DemandeDeCouleur, recu_des_couleurs

    bilan = Bilan(avis=["Vérifie le titre."])
    demande = DemandeDeCouleur(("0000FF",), "bleu")
    texte = recu_des_couleurs("Missions.pptx", demande, Recoloration(images=True), bilan, "pptx")
    assert AVIS in texte and "Vérifie le titre." in texte and "logos" in texte
    assert "pas bougé" not in texte
    assert AVIS in recu("Missions.PPTX", Bilan(), "ses couleurs d’avant")
    assert AVIS not in recu("Missions.docx", bilan, "ses couleurs d’avant")
