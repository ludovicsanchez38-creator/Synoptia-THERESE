"""0.93, Plateau (passe 4) : un tableau Word à cases fusionnées se retouche sans rien perdre.

« Passe le forfait à 6 900 € » corrigeait chaque ligne, mais laissait l'ancien
montant dans la ligne « Total » (une case sur trois colonnes), sans le dire. Le
bloc des signatures, deux lignes par case, s'imprimait en double. Données inventées.
"""
from pathlib import Path

import pytest
from app.services.file_parser import extract_text
from app.services.retouche import NonRetouchable
from app.services.retouche.commun import permis
from app.services.retouche.word import retoucher_word
from docx import Document


@pytest.fixture
def contrat(tmp_path: Path) -> Path:
    d = Document()
    d.add_paragraph("Contrat d’entretien annuel, conclu entre les deux parties soussignées pour le jardin de la résidence.")
    t = d.add_table(1, 4)
    for case, texte in zip(t.rows[0].cells, ("Prestation", "Quantité", "Prix HT", "Total HT"), strict=True):
        case.text = texte
    for ligne in (("Tonte", "14", "280,00 €", "3 920,00 €"), ("Haies", "2", "980,00 €", "1 960,00 €")):
        for case, texte in zip(t.add_row().cells, ligne, strict=True):
            case.text = texte
    cases = t.add_row().cells
    cases[0].merge(cases[2]).text = "Total annuel HT"
    cases[3].text = "5 880,00 €"
    d.add_paragraph("Fait en deux exemplaires, le ..............")
    s = d.add_table(1, 2)
    s.rows[0].cells[0].text, s.rows[0].cells[1].text = "Pour l’entreprise\nAda Fictive", "Pour la résidence\nBob Inventé"
    d.save(str(tmp_path / "contrat.docx"))
    return tmp_path / "contrat.docx"


def _tableaux(chemin: Path) -> list[list[list[str]]]:
    lus = []
    for tableau in Document(str(chemin)).tables:
        lignes = []
        for rang in tableau.rows:
            vues: list[str] = []
            for tc in rang._tr.tc_lst:
                vues.append("\n".join("".join(x.text or ("\n" if x.tag.endswith("}br") else "") for x in p.iter() if x.tag.endswith(("}t", "}br")))
                                      for p in tc.p_lst))
            lignes.append(vues)
        lus.append(lignes)
    return lus


TETE = "Contrat d’entretien annuel, conclu entre les deux parties soussignées pour le jardin de la résidence.\n\n"
TABLEAU = "| Prestation | Quantité | Prix HT | Total HT |\n| --- | --- | --- | --- |\n| Tonte | 14 | 300,00 € | 4 200,00 € |\n| Haies | 2 | 980,00 € | 1 960,00 € |\n"
FIN = "\nFait en deux exemplaires, le ..............\n\n"
SIGNE = "| Pour l’entreprise<br>Ada Fictive | Pour la résidence<br>Bob Inventé |\n| --- | --- |\n"


@pytest.mark.parametrize("total", [
    "| **Total annuel HT** | | | 6 160,00 € |", "| Total annuel HT | 6 160,00 € |", "| Total annuel HT | 6 160,00 € | | |",
    "| Total annuel HT | Total annuel HT | Total annuel HT | 6 160,00 € |",
])
def test_le_total_sous_une_case_fusionnee_suit(contrat, tmp_path, total):
    bilan = retoucher_word(contrat, TETE + TABLEAU + total + "\n" + FIN + SIGNE, tmp_path / "s.docx")
    prix, signatures = _tableaux(tmp_path / "s.docx")
    assert prix[3] == ["Total annuel HT", "6 160,00 €"] and prix[1] == ["Tonte", "14", "300,00 €", "4 200,00 €"]
    assert ("5 880,00 €", "6 160,00 €") in bilan.modifies and len(bilan.modifies) == 3
    assert signatures == [["Pour l’entreprise\nAda Fictive", "Pour la résidence\nBob Inventé"]]


def test_une_valeur_sans_case_n_est_jamais_perdue_en_silence(contrat, tmp_path):
    with pytest.raises(NonRetouchable):
        retoucher_word(contrat, TETE + TABLEAU + "| Total annuel HT | 16 | | 6 160,00 € |\n" + FIN, tmp_path / "s.docx")


def test_une_ligne_de_plus_n_herite_pas_de_la_fusion(contrat, tmp_path):
    texte = TETE + TABLEAU + "| Total annuel HT | | | 6 460,00 € |\n| Buis | 2 | 150,00 € | 300,00 € |\n" + FIN
    retoucher_word(contrat, texte, tmp_path / "s.docx")
    assert _tableaux(tmp_path / "s.docx")[0][-1] == ["Buis", "2", "150,00 €", "300,00 €"]


def test_une_colonne_de_plus_elargit_la_case_fusionnee(contrat, tmp_path):
    texte = TETE + ("| Prestation | Quantité | Durée | Prix HT | Total HT |\n| --- | --- | --- | --- | --- |\n| Tonte | 14 | 3 h | 280,00 € | 3 920,00 € |\n"
                    "| Haies | 2 | 6 h | 980,00 € | 1 960,00 € |\n| Total annuel HT | | | | 5 880,00 € |\n") + FIN + SIGNE
    retoucher_word(contrat, texte, tmp_path / "s.docx")
    prix = Document(str(tmp_path / "s.docx")).tables[0]
    assert [[c.text for c in r.cells] for r in prix.rows][1:] == [
        ["Tonte", "14", "3 h", "280,00 €", "3 920,00 €"], ["Haies", "2", "6 h", "980,00 €", "1 960,00 €"],
        ["Total annuel HT"] * 4 + ["5 880,00 €"]]


@pytest.mark.parametrize("signature", [
    SIGNE, "| Pour l’entreprise | Pour la résidence |\n| --- | --- |\n| Ada Fictive | Bob Inventé |\n",
    "Pour l’entreprise\nAda Fictive\tPour la résidence\nBob Inventé\n", "Pour l’entreprise<br>Ada Fictive\tPour la résidence<br>Bob Inventé\n",
])
def test_les_signatures_ne_s_impriment_qu_une_fois(contrat, tmp_path, signature):
    texte = TETE + TABLEAU.replace("300,00 € | 4 200", "280,00 € | 3 920") + "| Total annuel HT | | | 5 880,00 € |\n" + FIN + signature
    bilan = retoucher_word(contrat, texte, tmp_path / "s.docx")
    assert not bilan.change() and not bilan.gardes
    assert _tableaux(tmp_path / "s.docx")[1] == [["Pour l’entreprise\nAda Fictive", "Pour la résidence\nBob Inventé"]]


def test_un_signataire_change_dans_sa_case(contrat, tmp_path):
    texte = TETE + TABLEAU.replace("300,00 € | 4 200", "280,00 € | 3 920") + "| Total annuel HT | | | 5 880,00 € |\n" + FIN
    retoucher_word(contrat, texte + SIGNE.replace("Bob Inventé", "Zoé Imaginaire"), tmp_path / "s.docx")
    assert _tableaux(tmp_path / "s.docx")[1] == [["Pour l’entreprise\nAda Fictive", "Pour la résidence\nZoé Imaginaire"]]


@pytest.mark.parametrize("bloc", [
    "Pour l’entreprise\nAda Fictive\n\nPour la résidence\nM. Zoé Imaginaire\n",
    "Pour l’entreprise\tPour la résidence\nAda Fictive\tM. Zoé Imaginaire\n",
])
def test_un_signataire_change_dans_un_bloc_deplie(contrat, tmp_path, bloc):
    texte = TETE + TABLEAU.replace("300,00 € | 4 200", "280,00 € | 3 920") + "| Total annuel HT | | | 5 880,00 € |\n" + FIN
    bilan = retoucher_word(contrat, texte + bloc, tmp_path / "s.docx")
    assert _tableaux(tmp_path / "s.docx")[1] == [["Pour l’entreprise\nAda Fictive", "Pour la résidence\nM. Zoé Imaginaire"]]
    assert not bilan.ajoutes and not bilan.gardes


def test_le_meme_contrat_pour_un_autre_client(contrat, tmp_path):
    """L'ancien client restait sous le nouveau, dans le bloc de signatures."""
    texte = TETE + TABLEAU.replace("300,00 € | 4 200", "280,00 € | 3 920") + "| Total annuel HT | | | 5 880,00 € |\n" + FIN
    bilan = retoucher_word(contrat, texte + "Pour l’entreprise  \nAda Fictive\n\nPour la mairie inventée  \nZoé Imaginaire\n", tmp_path / "s.docx",
                           permis=permis("Fais-moi le même contrat pour la mairie inventée"))
    assert _tableaux(tmp_path / "s.docx")[1] == [["Pour l’entreprise\nAda Fictive", "Pour la mairie inventée\nZoé Imaginaire"]]
    assert not bilan.ajoutes and not bilan.gardes


def test_un_montant_efface_par_le_modele_reste_et_se_dit(contrat, tmp_path):
    texte = TETE + TABLEAU.replace("300,00 € | 4 200,00 €", " | 3 920,00 €") + "| Total annuel HT | | | 5 880,00 € |\n" + FIN + SIGNE
    bilan = retoucher_word(contrat, texte, tmp_path / "s.docx")
    assert _tableaux(tmp_path / "s.docx")[0][1][2] == "280,00 €" and bilan.gardes == ["280,00 €"]
    bilan = retoucher_word(contrat, texte, tmp_path / "t.docx", permis=permis("Enlève le prix de la tonte"))
    assert _tableaux(tmp_path / "t.docx")[0][1][2] == "" and bilan.retires == ["280,00 €"]


def test_une_case_de_deux_lignes_se_lit_sur_une_seule(contrat):
    lu = extract_text(contrat) or ""
    assert "Pour l’entreprise<br>Ada Fictive\tPour la résidence<br>Bob Inventé" in lu
    assert "Total annuel HT\t\t\t5 880,00 €" in lu
