"""0.93 (Plateau, passe 7) : `=IFERROR(D5/1,2,0)`, `=MAX(D5*1,2,10)`, `=ABS(D5*1,2)`. Les virgules de la langue, ailleurs que dans un arrondi.

La première a trois arguments, qu'Excel refuse en ouvrant le fichier ; la deuxième en a trois aussi, tous permis, et rend un prix faux sans un mot."""
import pytest
from app.services.skills.formules_tableur import formule_refusee, traduire_formule


@pytest.mark.parametrize(("ecrite", "lue"), [
    ("=MAX(D5*1,2,10)", "=MAX(D5*1.2,10)"),
    ("=IFERROR(D5/1,2,0)", "=IFERROR(D5/1.2,0)"),
    ("=IFERROR(D5*62,5,0)", "=IFERROR(D5*62.5,0)"),
    ("=ABS(D5*1,2)", "=ABS(D5*1.2)"),
    ("=INT(D5/7,5)", "=INT(D5/7.5)"),
    ("=MOD(D5*1,5,2)", "=MOD(D5*1.5,2)"),
    ("=CEILING(D5*1,2,0,5)", "=CEILING(D5*1.2,0.5)"),
    ("=IF(D5>0,D5*1,055,0)", "=IF(D5>0,D5*1.055,0)"),
])
def test_une_virgule_du_francais_dans_une_autre_fonction(ecrite, lue):
    assert traduire_formule(ecrite) == lue and not formule_refusee(lue)


@pytest.mark.parametrize("juste", ["=MAX(D5,2,10)", "=SUM(1,5,2,5)", "=IF(D5>0,1,2)", "=IF(D5=1,2,0)", "=IFERROR(D5,0)", "=VLOOKUP(A2,B2:D9,3,0)", "=DATE(2027,1,15)", "=SUM(D2:D5,10,20)", "=IF(C4=0,C4/0,24)"])
def test_une_formule_juste_ne_bouge_pas(juste):
    assert traduire_formule(juste) == juste and not formule_refusee(juste)


def test_le_doute_est_rendu_au_modele():
    """« =IF(D5>0,5,1,2) » a quatre arguments : Excel refuserait d'ouvrir le fichier, et deux lectures se valent."""
    assert traduire_formule("=IF(D5>0,5,1,2)") == "=IF(D5>0,5,1,2)"
    assert "un point" in formule_refusee("=IF(D5>0,5,1,2)")
