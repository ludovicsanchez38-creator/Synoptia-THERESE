"""Le modèle met le total en haut, dans son propre bloc, et les en-têtes dans le suivant."""

import pytest
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook


@pytest.mark.parametrize(("article", "message"), [
    ("Câble", "Ajoute un câble à 18 € après le premier poste."),
    ("Rosace", "Il manque une rosace à 18 €, juste avant le transport."),
    ("Cire", "Insère la cire, 18 € pièce, entre les deux."),
])
@pytest.mark.parametrize("retire", [False, True])
def test_un_total_separe_du_detail(tmp_path, article, message, retire):
    livre = Workbook()
    f = livre.active
    f.title = "Frais"
    f.append(["Suivi du mois"])
    f.append(["Client : Lisa"])
    f.append([])
    f.append(["Total", None, "=SUM(C6:C8)" if retire else "=SUM(C6:C7)"])
    f.append(["Poste", "Quantité", "Montant"])
    f.append(["Location", 1, 21])
    if retire:
        f.append([article, 1, 18])
    f.append(["Transport", 1, 12])
    livre.create_sheet("Rappel").append(["Total", "=Frais!C4"])
    src, dst = tmp_path / "source.xlsx", tmp_path / "copie.xlsx"
    livre.save(src)
    attendu = 33 if retire else 51
    milieu = "" if retire else f"| {article} | 1 | 18 |\n"
    texte = (f"## Feuille : Frais\nSuivi du mois |  | \nClient : Lisa |  | \n |  | \nTotal |  | {attendu}\n\n"
             f"| Poste | Quantité | Montant |\n|---|---|---|\n| Location | 1 | 21 |\n{milieu}| Transport | 1 | 12 |")
    retoucher("xlsx", src, texte, dst, message=f"Retire {article}." if retire else message,
              comprise={"reprise": "corriger", "a_retirer": [article] if retire else []})
    f = load_workbook(dst).active
    assert [c.value for c in f["A"]] == ["Suivi du mois", "Client : Lisa", None, "Total", "Poste", "Location", *([] if retire else [article]), "Transport"]
    assert f["C4"].value == ("=SUM(C6:C7)" if retire else "=SUM(C6:C8)")
    copie = load_workbook(dst, data_only=True)
    assert copie.active["C4"].value == copie["Rappel"]["B1"].value == attendu
