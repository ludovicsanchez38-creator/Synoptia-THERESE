"""0.93, Plateau (passe 3) : « mets sa case en orange » remplit la case.

Le mot « Congé » passait en orange, la case restait blanche. Données inventées.
"""
import openpyxl
from app.services.skills.demande_de_document import demande_lue
from app.services.skills.habillage_classeur import retoucher_l_aspect


def test_la_case_se_remplit_quand_on_parle_de_la_case():
    """« Mets sa case en orange » colorait le mot, pas la case."""
    demande = demande_lue(["Inès est en congé vendredi, mets sa case en orange"], "xlsx", "« Congé » en orange")["_style_demande"]
    w = openpyxl.Workbook()
    w.active.append(["Inès", "Congé"])
    assert retoucher_l_aspect(w, [], demande)
    assert w.active["B1"].fill.fgColor.rgb.endswith("D9680F") and w.active["A1"].fill.fill_type is None
    encre = demande_lue(["mets « Congé » en orange"], "xlsx", None)["_style_demande"]
    assert "case" not in encre["mots"][0]
