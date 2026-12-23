"""0.93 (Plateau, passe 9) : « le carton passe à 62 €, touche pas au reste » : « représentée par » devenait « représenté par » dans le contrat."""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.commun import permis
from app.services.retouche.coquilles import rendre_les_mots_du_fichier
from app.services.retouche.geste import retoucher
from docx import Document

CONTRAT = ("Entre le Domaine des Tilleuls, représenté par Anne Vidal, et la Cave du Pont, représentée par Paul Bertin.\n"
           "Le carton de rosé est facturé 58,00 € HT, livraison comprise.")
ECORCHE = CONTRAT.replace("Pont, représentée", "Pont, représenté").replace("58,00", "62,00")


def _contrat(tmp_path: Path) -> Path:
    d = Document()
    for ligne in CONTRAT.split("\n"):
        d.add_paragraph(ligne)
    chemin = tmp_path / "contrat.docx"
    d.save(chemin)
    return chemin


def test_le_reste_du_contrat_ne_change_pas_d_une_lettre(tmp_path):
    copie = tmp_path / "copie.docx"
    bilan = retoucher("docx", _contrat(tmp_path), ECORCHE, copie, message="le carton de rosé passe a 62 euro touche pa o reste")
    assert "Cave du Pont, représentée par" in extract_text(copie) and "62,00 €" in extract_text(copie)
    assert len(bilan.modifies) == 1, "le reçu ne compte que le prix"


@pytest.mark.parametrize(("message", "comprise"), [
    ("mets « représenté » au masculin et le carton à 62 €", None), ("corrige les fautes et passe le carton à 62 €", None), ("korige lé fote, carton 62 €", {"reprise": "reecrire"})])
def test_un_mot_demande_change(message, comprise):
    assert rendre_les_mots_du_fichier(CONTRAT, ECORCHE, permis(message, (), comprise)) == ECORCHE


def test_la_faute_est_la_demande_elle_meme():
    seule = CONTRAT.replace("Pont, représentée", "Pont, représenté")
    assert rendre_les_mots_du_fichier(CONTRAT, seule, permis("il y a une faute dans la première ligne")) == seule


def test_un_autre_mot_au_meme_endroit_n_est_pas_une_coquille():
    neuf = CONTRAT.replace("livraison comprise", "livraison en sus").replace("58,00", "62,00").replace("Paul Bertin", "Paule Martin")
    assert rendre_les_mots_du_fichier(CONTRAT, neuf, permis("carton à 62 €, livraison en sus, et c'est Paule Martin qui signe")) == neuf
