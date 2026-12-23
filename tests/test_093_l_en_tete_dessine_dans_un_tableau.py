"""0.93 (Plateau, passe 11) : l'en-tête d'un artisan, nom à gauche, « PROCÈS-VERBAL » à droite, dessiné dans un tableau sans bordure. Le modèle le récrit en lignes et
en titres : il s'imprimait une seconde fois, sous lui-même, dans chaque retouche. Huit ratés sur dix-neuf dans la mesure."""
import pytest
from app.services.file_parser import extract_text
from app.services.retouche.geste import retoucher
from docx import Document

ENTETES = {
    "deux cases": [["MENUISERIE ROUX\nFenêtres et escaliers", "DEVIS\nn° D-2026-12"]],
    "trois cases": [["ROUX", "Menuisier depuis 1998\n04 92 00 00 01", "Page 1\n12/12/2026"]],
    "logo à gauche": [["", "MENUISERIE ROUX\nZA Nord\n04100 Manosque"]],
    "adresses": [["MENUISERIE ROUX\nZA Nord, 04100 Manosque\n04 92 00 00 01", "Mme Vial\n5 montée du Château\n04800 Gréoux"]],
}
FACONS = {
    "tel quel": lambda cases: "\t".join(c.replace("\n", "<br>") for c in cases),
    "en lignes": lambda cases: "\n".join(y for c in cases if c for y in c.split("\n")),
    "en titres": lambda cases: "\n".join(("# " if not k else "") + y for c in cases if c for k, y in enumerate(c.split("\n"))),
    "en gras": lambda cases: "\n\n".join("**" + c.replace("\n", "**\n", 1) + ("" if "\n" in c else "**") for c in cases if c),
}


def _fichier(tmp_path, cases, totaux=False):
    d = Document()
    t = d.add_table(1, len(cases))
    for case, dit in zip(t.rows[0].cells, cases, strict=True):
        case.text = dit
    d.add_paragraph("Objet : porte d’entrée en chêne")
    rangs = [("Ouvrage", "Quantité", "Prix HT", "Total HT"), ("Porte", "1", "900,00 €", "900,00 €")] + ([("Total HT", "", "", "900,00 €"), ("TVA 10 %", "", "", "90,00 €")] if totaux else [])
    u = d.add_table(len(rangs), 4)
    for r, rang in enumerate(rangs):
        for c, dit in enumerate(rang):
            u.cell(r, c).text = dit
    d.add_paragraph("Valable un mois.")
    d.save(tmp_path / "f.docx")
    return tmp_path / "f.docx"


@pytest.mark.parametrize("facon", FACONS)
@pytest.mark.parametrize("entete", ENTETES)
def test_l_en_tete_ne_s_imprime_qu_une_fois(tmp_path, entete, facon):
    source = _fichier(tmp_path, ENTETES[entete][0])
    contenu = FACONS[facon](ENTETES[entete][0]) + "\n\nObjet : porte d’entrée en chêne\n\n| Ouvrage | Quantité | Prix HT | Total HT |\n|---|---|---|---|\n| Porte | 1 | 950,00 € | 950,00 € |\n\nValable un mois."
    bilan = retoucher("docx", source, contenu, tmp_path / "s.docx", message="la porte passe à 950 €", comprise={"reprise": "corriger"})
    assert extract_text(tmp_path / "s.docx") == extract_text(source).replace("900,00", "950,00") and not bilan.ajoutes and not bilan.gardes


@pytest.mark.parametrize("totaux", ["| | | **Total HT** | **3 200,00 €** |\n| | | **TVA 20 %** | **640,00 €** |",
                                    "\n| | | Total HT | 3 200,00 € |\n|---|---|---|---|\n| | | TVA 20 % | 640,00 € |", "| | **Total HT** | | 3 200,00 € |\n| | **TVA 20 %** | | 640,00 € |"])
def test_un_total_ecrit_dans_une_autre_colonne_garde_sa_place(tmp_path, totaux):
    source = _fichier(tmp_path, ENTETES["deux cases"][0], totaux=True)
    contenu = ("MENUISERIE ROUX\nFenêtres et escaliers\n\n# DEVIS\nn° ........\n\nObjet : bibliothèque en chêne\n\n| Ouvrage | Quantité | Prix HT | Total HT |\n|---|---|---|---|\n"
               f"| Bibliothèque | 1 | 3 200,00 € | 3 200,00 € |\n{totaux}\n\nValable un mois.")
    retoucher("docx", source, contenu, tmp_path / "s.docx", message="le même pour l'agence", comprise={"reprise": "autre_destinataire"})
    d = Document(str(tmp_path / "s.docx"))
    assert [[c.text for c in r.cells] for r in d.tables[1].rows][1:] == [["Bibliothèque", "1", "3 200,00 €", "3 200,00 €"], ["Total HT", "", "", "3 200,00 €"], ["TVA 20 %", "", "", "640,00 €"]]
    assert [p.text for p in d.paragraphs if p.text.strip()] == ["Objet : bibliothèque en chêne", "Valable un mois."]
