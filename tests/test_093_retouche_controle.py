"""0.93, chasse « retouche » : la copie est relue avant d'être rendue.

Un passage imprimé deux fois refuse la retouche ; un mot demandé qui n'a pas trouvé sa place se dit,
sur la carte comme sous le fichier. Données inventées.
"""
from pathlib import Path

import openpyxl
import pytest
from app.services.retouche import Bilan, NonRetouchable
from app.services.retouche.commun import permis
from app.services.retouche.controle import verifier
from app.services.retouche.geste import recu, retoucher
from docx import Document


@pytest.fixture
def lettre(tmp_path: Path) -> Path:
    d = Document()
    for x in ("Le chantier commence le 4 mars 2027.", "Le prix est de 1 200 € HT.", "Merci de votre confiance."):
        d.add_paragraph(x)
    d.save(tmp_path / "lettre.docx")
    return tmp_path / "lettre.docx"


def test_un_passage_en_double_refuse_la_retouche(lettre):
    avant = "Le chantier commence le 4 mars 2027.\n\nLe prix est de 1 200 € HT."
    d = Document(str(lettre))
    d.add_paragraph("Le chantier commence le 4 mars 2027.")
    d.save(str(lettre))
    with pytest.raises(NonRetouchable, match="double") as refus:
        verifier("docx", avant, avant, lettre, Bilan(), permis(""))
    assert refus.value.part == 1.0  # le reçu dira que l'original n'est pas repris


def test_un_pied_repris_sur_une_diapositive_de_plus_n_est_pas_un_double(lettre):
    d = Document(str(lettre))
    for _ in range(3):
        d.add_paragraph("Menuiserie Fictive, document commercial")
    d.save(str(lettre))
    verifier("docx", "Menuiserie Fictive, document commercial\n" * 2, "", lettre, Bilan(), permis(""))


def test_ce_qui_n_a_pas_trouve_sa_place_se_dit(lettre):
    bilan = Bilan(modifies=[("a", "b")])
    verifier("docx", "Le prix est de 1 200 € HT.", "Le prix est de 1 350,00 € HT, remise de Pâques déduite.", lettre, bilan, permis("le prix passe à 1 350 €, remise de Pâques déduite"))
    assert bilan.perdus[:1] == ["1350"] and "pâques" in bilan.perdus
    assert "À vérifier : je n'ai pas trouvé où écrire « 1350 »" in recu("lettre.docx", bilan)


def test_un_montant_ecrit_autrement_n_est_pas_perdu(lettre, tmp_path):
    texte = "Le chantier commence le 4 mars 2027.\n\nLe prix est de **1 350 €** HT.\n\nMerci de votre confiance."
    bilan = retoucher("docx", lettre, texte, tmp_path / "s.docx", message="Passe le prix à 1350 euros")
    assert len(bilan.modifies) == 1 and not bilan.perdus


def test_un_classeur_ne_signale_que_ce_que_la_personne_a_dicte(tmp_path):
    w = openpyxl.Workbook()
    for x in (["Article", "Prix"], ["Vis", 12], ["Colle", 8], ["Total", "=SUM(B2:B3)"]):
        w.active.append(x)
    w.save(tmp_path / "prix.xlsx")
    texte = "| Article (référence) | Prix |\n| --- | --- |\n| Vis | 15 |\n| Colle | 8 |\n| Total | 23 |"
    bilan = retoucher("xlsx", tmp_path / "prix.xlsx", texte, tmp_path / "s.xlsx", message="Passe les vis à 15 €")
    assert bilan.modifies == [("Vis : 12", "15")] and not bilan.perdus
    bilan = Bilan()
    verifier("xlsx", "Article | Prix", texte + "\n| Clous | 4 |", tmp_path / "s.xlsx", bilan, permis("Ajoute les clous, 4 €"))
    assert bilan.perdus == ["clous", "4"]


def test_une_note_recopiee_sans_son_repere_n_est_pas_un_mot_perdu(tmp_path):
    """« *Hors pose, estimée à 1 100 € HT.* » : la note est dans le fichier, le reçu disait ne pas savoir où l'écrire."""
    d = Document()
    d.add_paragraph("Le devis porte sur douze portes.")
    d.save(tmp_path / "s.docx")
    bilan = Bilan()
    avant = "Le devis porte sur douze portes.\n[Note de bas de page]  Hors pose, estimée à 1 100 € HT."
    verifier("docx", avant, "Le devis porte sur douze portes.\n\n*Hors pose, estimée à 1 100 € HT.*", tmp_path / "s.docx", bilan, permis("Raccourcis"))
    assert not bilan.perdus
