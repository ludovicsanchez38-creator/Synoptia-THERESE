"""0.93 (Plateau, passe 11) : « refaire ce bon pour l'agence ». Le modèle écrit les totaux sous le tableau, « Total HT : 528,00 € » : ils sortaient du tableau de la
personne, en trois lignes de texte, et le reçu disait que rien d'autre n'avait bougé."""
from app.services.retouche.geste import retoucher
from docx import Document

RANGS = (("Pièce", "Quantité", "Prix HT", "Total HT"), ("Bol, grès bleu", "120", "8,50 €", "1 020,00 €"), ("Total HT", "", "", "1 020,00 €"), ("TVA 20 %", "", "", "204,00 €"),
         ("Total TTC", "", "", "1 224,00 €"))


def _bon(tmp_path, *apres):
    d = Document()
    d.add_paragraph("Destinataire : La Maison Bleue")
    d.add_paragraph("Livré le : jeudi 10 décembre 2026")
    t = d.add_table(rows=0, cols=4)
    for rang in RANGS:
        for case, dit in zip(t.add_row().cells, rang, strict=True):
            case.text = dit
    for ligne in apres:
        d.add_paragraph(ligne)
    d.add_paragraph("Reçu complet et sans casse, signature :")
    d.save(tmp_path / "bon.docx")
    return tmp_path / "bon.docx"


def _refaire(tmp_path, totaux, *apres, tva="TVA 20 %"):
    contenu = "\n\n".join(["Destinataire : Agence Corail", "Livré le : mercredi 30 décembre 2026", "| Pièce | Quantité | Prix HT | Total HT |\n|---|---|---|---|\n| Mug | 48 | 11,00 € | 528,00 € |",
                            *totaux, *apres, "Reçu complet et sans casse, signature :"])
    bilan = retoucher("docx", _bon(tmp_path, *apres), contenu, tmp_path / "s.docx", message="refaire pour l'agence corail : 48 mugs à 11 €", comprise={"reprise": "autre_destinataire"})
    d = Document(str(tmp_path / "s.docx"))
    return [[c.text for c in r.cells] for r in d.tables[0].rows], [p.text for p in d.paragraphs if p.text.strip()], bilan


def test_les_totaux_ecrits_dessous_rentrent_dans_le_tableau(tmp_path):
    grille, textes, _ = _refaire(tmp_path, ["Total HT : 528,00 €", "**TVA 20 %** : 105,60 €", "Total TTC : 633,60 €"])
    assert grille == [list(RANGS[0]), ["Mug", "48", "11,00 €", "528,00 €"], ["Total HT", "", "", "528,00 €"], ["TVA 20 %", "", "", "105,60 €"], ["Total TTC", "", "", "633,60 €"]]
    assert textes == ["Destinataire : Agence Corail", "Livré le : mercredi 30 décembre 2026", "Reçu complet et sans casse, signature :"]


def test_un_total_deja_ecrit_en_texte_dans_le_fichier_reste_du_texte(tmp_path):
    _, textes, _ = _refaire(tmp_path, [], "Total HT : 1 020,00 €")
    assert "Total HT : 1 020,00 €" in textes
