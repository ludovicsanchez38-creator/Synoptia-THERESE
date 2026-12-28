"""Une case d'un autre client ne se dédouble pas si son contenu est laissé en pointillé."""

from pathlib import Path

import pytest
from app.models.entities import Contact
from app.services.retouche import CLE_RETOUCHE, poser_la_retouche
from app.services.retouche.geste import retoucher
from docx import Document

from tests.test_093_sur_une_page_dit_autrement import _joint

SOURCE = [
    ("Client", "Manufacture du parc"),
    ("Adresse", "8 passage du Sud, 40000 Mont-de-Marsan"),
    ("Prestataire", "Atelier de la digue"),
    ("Facture", "FACT-2026-111"),
]
DEMANDE = "Reprends la fiche pour la Maison des Érables, garde le prestataire."
NOUVELLE = "7 rue des Fougères, 49000 Angers"


def _bon(tmp_path):
    doc = Document()
    doc.add_heading("Bon de visite", 1)
    tableau = doc.add_table(rows=len(SOURCE), cols=2)
    for ligne, contenu in zip(tableau.rows, SOURCE, strict=True):
        for case, texte in zip(ligne.cells, contenu, strict=True):
            case.text = texte
    chemin = tmp_path / "bon.docx"
    doc.save(chemin)
    return chemin


def _texte(blanc):
    return f"""# Bon de visite

| Client | Maison des Érables |
| --- | --- |
| Adresse | {blanc} |
| Prestataire | Atelier de la digue |
| Facture | ........ |"""


def _lire(sortie):
    lignes = Document(sortie).tables[0].rows
    assert len(lignes) == len(SOURCE)
    assert [r.cells[0].text for r in lignes] == [titre for titre, _ in SOURCE]
    valeurs = [r.cells[1].text for r in lignes]
    assert valeurs[0] == "Maison des Érables" and valeurs[2] == SOURCE[2][1]
    assert SOURCE[1][1] not in valeurs and SOURCE[3][1] not in valeurs
    return valeurs[1]


@pytest.mark.parametrize("blanc", ["..........", "…", ". . . . .", "à compléter"])
def test_le_libelle_identifie_la_ligne_meme_si_la_valeur_est_un_signe(tmp_path, blanc):
    sortie = tmp_path / "copie.docx"
    b = retoucher("docx", _bon(tmp_path), _texte(blanc), sortie, message=DEMANDE, comprise={"reprise": "corriger"})
    assert not b.ajoutes and not b.gardes
    assert _lire(sortie) == blanc


async def test_le_client_cite_a_une_adresse_unique_sur_sa_fiche(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = _bon(tmp_path)
    db_session.add(Contact(company="Maison des Érables", address=NOUVELLE))
    await _joint(db_session, chemin, DEMANDE)
    a = {"format": "docx", "content": _texte("........"), "_demande_comprise": {"reprise": "corriger"}}
    await poser_la_retouche(a, db_session, "fil", DEMANDE, carnet_autorise=True)
    assert [SOURCE[1][1], NOUVELLE] in a["_retouche_ecran"]["changements"]
    pose = a[CLE_RETOUCHE]
    sortie = tmp_path / "copie.docx"
    retoucher("docx", chemin, pose["contenu"], sortie, message=DEMANDE, comprise=pose["_demande_comprise"])
    assert _lire(sortie) == NOUVELLE


@pytest.mark.parametrize("demande", [
    "Un bon de visite identique pour la Maison des Érables, pense à leurs coordonnées.",
    "C’est la Maison des Érables cette fois. Tu me fais leur exemplaire ?",
    "Le client sera désormais la Maison des Érables. Mets cette fiche à leur nom.",
])
async def test_le_client_est_nomme_dans_la_demande(db_session, demande):
    from app.services.retouche.adresse_word import adresse_de_la_fiche

    db_session.add(Contact(company="Maison des Érables", address=NOUVELLE))
    await db_session.commit()
    contenu, avis = await adresse_de_la_fiche(db_session, _texte("..."), demande, True)
    assert contenu == _texte(NOUVELLE)
    assert "fiche" in avis


@pytest.mark.parametrize("raison", ["désactivée", "nom du modèle", "homonymes", "casse", "autre dossier", "adresse donnée", "vide"])
async def test_aucun_emprunt_au_carnet_sans_identite_certaine_et_autorisation(db_session, raison):
    from app.services.retouche.adresse_word import adresse_de_la_fiche

    entreprise = "Maison des Érables"
    db_session.add(Contact(company=entreprise, address=NOUVELLE, scope="project" if raison == "autre dossier" else "global"))
    if raison == "casse":
        db_session.add(Contact(company=entreprise.lower(), address="5 place de la Poste"))
    if raison == "homonymes":
        db_session.add(Contact(company=entreprise, address="40 voie de la Tour"))
    await db_session.commit()
    message = "Reprends la fiche pour eux." if raison == "nom du modèle" else DEMANDE
    if raison == "vide":
        message += " Garde la case de l’adresse vide."
    avant = _texte("3 rue du Stade" if raison == "adresse donnée" else "........")
    contenu, avis = await adresse_de_la_fiche(db_session, avant, message, raison != "désactivée")
    assert contenu == avant and NOUVELLE not in avis
    if raison != "adresse donnée":
        assert "pointillés" in avis
