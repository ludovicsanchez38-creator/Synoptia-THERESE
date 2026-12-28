"""Un formulaire reste dans sa grille même si le modèle le dicte en morceaux."""

import json
from pathlib import Path

import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import poser_la_retouche
from app.services.retouche.geste import retoucher
from docx import Document


def _tableau(d, lignes):
    t = d.add_table(rows=len(lignes), cols=len(lignes[0]))
    for r, ligne in enumerate(lignes):
        for c, texte in enumerate(ligne):
            t.cell(r, c).text = texte
    return t


def _texte(d):
    return " ".join(c.text for t in d.tables for r in t.rows for c in r.cells) + " ".join(p.text for p in d.paragraphs)


def test_la_grille_complete_garde_la_place_des_visas(tmp_path):
    d = Document()
    d.sections[0].header.paragraphs[0].text = "Les Voiles de l’Ouest"
    t = _tableau(d, [
        ["PRISE EN CHARGE", "", "", "", "n° 879"],
        ["ÉQUIPAGE", "Pilote", "Camille Tison", "Second", "Joël Mille"],
        ["", "Embarquement", "18 mai 2026 à 11 h", "Retour", "19 mai à 17 h"],
        ["BORD", "Annexes", "3", "Gilets", "4"],
        ["", "Bateau", "Aurore", "", ""],
        ["OBSERVATIONS", "Voir avec Camille Tison", "", "", ""],
        ["VISAS", "Le pilote", "", "Le loueur", ""],
    ])
    for a, b, c, e in [(0, 0, 0, 3), (1, 0, 2, 0), (3, 0, 4, 0), (4, 2, 4, 4), (5, 1, 5, 4)]:
        t.cell(a, b).merge(t.cell(c, e))
    t.cell(1, 1).paragraphs[0].runs[0].bold = True
    source = tmp_path / "bateau.docx"
    d.save(source)
    texte = """Les Voiles de l’Ouest

# PRISE EN CHARGE
n° ........

## ÉQUIPAGE

| Pilote | Nora Simon | Second | Josée Hiver |
| --- | --- | --- | --- |
| Embarquement | 16 mai 2027 à 12 h | Retour | 17 mai à 9 h |

## BORD

| Annexes | 1 | Gilets | 2 |
| --- | --- | --- | --- |
| Bateau | Antares | | |

## OBSERVATIONS

........

## VISAS

| Le pilote | Le loueur |
| --- | --- |
| Nora Simon | |"""
    sortie = tmp_path / "copie.docx"
    bilan = retoucher("docx", source, texte, sortie, message="Une fiche pour Nora Simon", comprise={"reprise": "autre_destinataire"})
    lu = Document(sortie)
    assert len(lu.tables) == 1 and not [p.text for p in lu.paragraphs if p.text]
    grille = lu.tables[0]
    assert len(grille.rows) == 7 and len(grille.columns) == 5
    assert grille.cell(1, 0)._tc is grille.cell(2, 0)._tc
    assert grille.cell(4, 2)._tc is grille.cell(4, 4)._tc
    assert grille.cell(1, 1).paragraphs[0].runs[0].bold
    assert grille.cell(1, 2).text == grille.cell(6, 2).text == "Nora Simon"
    assert grille.cell(1, 4).text == "Josée Hiver" and grille.cell(4, 2).text == t.cell(4, 2).text.replace("Aurore", "Antares")
    assert grille.cell(3, 2).text == "1" and grille.cell(3, 4).text == "2"
    assert lu.sections[0].header.paragraphs[0].text == "Les Voiles de l’Ouest"
    assert not any(x in _texte(lu) for x in ("Tison", "Mille", "879", "Aurore", "2026"))
    assert not bilan.gardes


def _bon(tmp_path):
    d = Document()
    d.add_paragraph("Bon de retrait")
    _tableau(d, [["Client", "Luc Taillis", "Passage", "lundi 4"], ["Agence", "Quimper", "Référence", "BC-481"]])
    _tableau(d, [["Prestation", "Nombre", "Tarif", "Montant"], ["Bureau", "2", "30 €", "60 €"]])
    _tableau(d, [["Total HT", "60 €"], ["TVA 20 %", "12 €"], ["Total TTC", "72 €"]])
    d.add_paragraph("Marchandise remise en main propre au dépôt.")
    source = tmp_path / "bon.docx"
    d.save(source)
    return source


CONTENU = """Bon de retrait

Client : Léa Raoul
Passage : mardi 12

Agence : Brest
Référence : BC-711

| Prestation | Nombre | Tarif | Montant |
| --- | --- | --- | --- |
| Chaises | 6 | 20 € | 120 € |
| Total HT | | | 120 € |
| TVA 20 % | | | 24 € |
| Total TTC | | | 144 € |

Marchandise remise en main propre au dépôt."""


def test_les_lignes_retrouvent_le_cadre_et_les_totaux(tmp_path):
    _verifier_bon(tmp_path, "Un bon identique pour Léa Raoul")


def _verifier_bon(tmp_path, message):
    source = _bon(tmp_path)
    copie = tmp_path / "copie.docx"
    bilan = retoucher("docx", source, CONTENU, copie, message=message, comprise={"reprise": "corriger"})
    d = Document(copie)
    assert [len(t.columns) for t in d.tables] == [4, 4, 2]
    assert d.tables[0].cell(0, 1).text == "Léa Raoul"
    assert d.tables[0].cell(1, 3).text == "BC-711"
    assert len(d.tables[1].rows) == 2 and d.tables[1].cell(1, 0).text == "Chaises"
    assert [r.cells[1].text for r in d.tables[2].rows] == ["120 €", "24 €", "144 €"]
    assert not bilan.gardes and not any(x in _texte(d) for x in ("Taillis", "Quimper", "BC-481", "Bureau"))
    assert _texte(d).count("Léa Raoul") == 1


async def test_un_reliquat_est_signale_avant_accord(db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda x: Path(x))
    chemin = _bon(tmp_path)
    message = "Corrige le tarif des chaises."
    db_session.add(Conversation(id="bon", title="Retrait"))
    db_session.add(Message(conversation_id="bon", role="user", content=message,
                           extra_data=json.dumps({"attachments": [{"path": str(chemin)}]})))
    await db_session.commit()
    contenu = CONTENU.replace("120 € |\n| TVA", "180 € |\n| TVA")
    arguments = {"format": "docx", "content": contenu, "_demande_comprise": {"reprise": "corriger"}}
    await poser_la_retouche(arguments, db_session, "bon", message)
    assert "Bureau" in " ".join(arguments["_retouche_ecran"]["avis"])


@pytest.mark.parametrize("demande", [
    "Copie ce bon au nom de Léa Raoul, elle vient retirer six chaises.",
    "Léa passe mardi 12, tu me sors son papier comme celui-là ?",
    "À présent, au tour de Léa Raoul. Voilà les six chaises pour Brest.",
])
def test_la_somme_du_tableau_voisin_ne_depend_pas_des_mots(tmp_path, demande):
    _verifier_bon(tmp_path, demande)


def test_aucun_mot_ne_donne_le_droit_de_changer_de_client():
    from app.services.retouche.commun import permis

    assert not permis("Le même pour le mois prochain", comprise={"reprise": "corriger"}).autre
    assert permis("Au tour de Léa", comprise={"reprise": "autre_destinataire"}).autre


def test_un_centime_d_ecart_ne_prouve_pas_le_retrait(tmp_path):
    source = _bon(tmp_path)
    contenu = CONTENU.replace("120 € |\n| TVA", "120,01 € |\n| TVA")
    bilan = retoucher("docx", source, contenu, tmp_path / "copie.docx", message="Nouveau tarif", comprise={"reprise": "corriger"})
    assert any("Bureau" in g for g in bilan.gardes)
