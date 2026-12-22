"""0.93, Plateau (passe 4) : un vrai chiffrage d'entreprise se retouche, il ne se refait pas.

Lots et sous-totaux, prix cherchés dans une feuille de tarifs, totaux sous une ligne
vide, colonne de marge masquée, taux de TVA nommé : « passe la main-d'œuvre à 45 € »
rendait le tout au gabarit, la marge visible. Chaque valeur est recalculée. Données inventées.
"""
from pathlib import Path

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.file_parser import extract_text
from app.services.retouche import NonRetouchable, poser_la_retouche
from app.services.retouche.calcul import Calcul, EnErreur
from app.services.retouche.classeur import retoucher_classeur
from app.services.retouche.commun import permis
from openpyxl.styles import Font, PatternFill
from openpyxl.workbook.defined_name import DefinedName

EUROS = '#,##0.00" €"'


def _valeurs(classeur) -> dict[str, object]:
    calcul = Calcul(classeur)
    return {f"{f.title}!{c.coordinate}": calcul.valeur(f, c.row, c.column) for f in classeur.worksheets for r in f.iter_rows() for c in r}


@pytest.fixture
def chiffrage(tmp_path: Path) -> Path:
    w = openpyxl.Workbook()
    f, t = w.active, w.create_sheet("Tarifs")
    f.title = "Chiffrage"
    for r in (["Code", "Désignation", "Prix HT"], ["TER", "Terrassement", 48], ["DAL", "Dalles", 96], ["MO", "Main-d’œuvre", 42]):
        t.append(r)
    f["A1"] = "Chiffrage du jardin fictif"
    f.append([])
    f.append(["Code", "Désignation", "Quantité", "Prix HT", "Total HT", "Marge", None, "Taux de TVA", 0.2])
    for r in (["Lot 1", None, None], ["TER", None, 10], ["MO", None, 8], [None, "Sous-total Lot 1", None],
              ["Lot 2", None, None], ["DAL", None, 20], ["MO", None, 12], [None, "Sous-total Lot 2", None], []):
        f.append(r)
    for ligne in (5, 6, 9, 10):
        f[f"B{ligne}"], f[f"D{ligne}"] = f"=VLOOKUP(A{ligne},Tarifs!$A$2:$C$4,2,FALSE)", f"=VLOOKUP(A{ligne},Tarifs!$A$2:$C$4,3,FALSE)"
        f[f"E{ligne}"], f[f"F{ligne}"] = f"=C{ligne}*D{ligne}", f"=E{ligne}*0.3"
        f[f"D{ligne}"].number_format = f[f"E{ligne}"].number_format = EUROS
    f["E7"], f["E11"] = "=SUM(E5:E6)", "=SUM(E9:E10)"
    f["D13"], f["E13"], f["D14"], f["E14"], f["D15"], f["E15"] = "Total HT", "=E7+E11", "TVA 20 %", "=E13*taux", "Total TTC", "=E13+E14"
    f["I3"].number_format = "0%"
    f.column_dimensions["F"].hidden = True
    for c in f[3]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="2F6B3A")
    w.defined_names["taux"] = DefinedName("taux", attr_text="Chiffrage!$I$3")
    chemin = tmp_path / "chiffrage.xlsx"
    w.save(chemin)
    # Les valeurs calculées, comme un tableur les enregistre avec le fichier.
    valeurs = _valeurs(openpyxl.load_workbook(chemin))
    assert valeurs["Chiffrage!E13"] == 48 * 10 + 42 * 8 + 96 * 20 + 42 * 12
    _figer(chemin, valeurs)
    return chemin


def _figer(chemin: Path, valeurs: dict[str, object]) -> None:
    import re
    from zipfile import ZIP_DEFLATED, ZipFile

    with ZipFile(chemin) as archive:
        pieces = {n: archive.read(n) for n in archive.namelist()}
    feuille = pieces["xl/worksheets/sheet1.xml"].decode()

    def poser(m: re.Match[str]) -> str:
        v = valeurs[f"Chiffrage!{m['c']}"]
        genre = ' t="str"' if isinstance(v, str) else ""
        return f'<c r="{m["c"]}"{m["s"] or ""}{genre}><f>{m["f"]}</f><v>{v}</v></c>'

    feuille = re.sub(r'<c r="(?P<c>[A-Z]+\d+)"(?P<s> s="\d+")?(?: t="\w+")?><f>(?P<f>[^<]*)</f><v ?/?>(?:</v>)?</c>', poser, feuille)
    pieces["xl/worksheets/sheet1.xml"] = feuille.encode()
    with ZipFile(chemin, "w", ZIP_DEFLATED) as archive:
        for nom, contenu in pieces.items():
            archive.writestr(nom, contenu)


TITRE = "| Chiffrage du jardin fictif | | | | | | | | |\n| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n| | | | | | | | | |\n"
TARIFS = "\n## Feuille : Tarifs\n\n| Code | Désignation | Prix HT |\n| --- | --- | --- |\n| TER | Terrassement | 48 |\n| DAL | Dalles | 96 |\n| MO | Main-d’œuvre | {mo} |\n"


def _texte(dalles: int = 20, mo: int = 42, taux: str = "20 %", neuve: str = "", total: str = "=E7+E11") -> str:
    return f"""## Feuille : Chiffrage

{TITRE}| Code | Désignation | Quantité | Prix HT | Total HT | Marge | | Taux de TVA | {taux} |
| Lot 1 | | | | | | | | |
| TER | Terrassement | 10 | 48 | =C5*D5 | =E5*30% | | | |
| MO | Main-d’œuvre | 8 | {mo} | =C6*D6 | =E6*30% | | | |
| | Sous-total Lot 1 | | | =SUM(E5:E6) | | | | |
| Lot 2 | | | | | | | | |
| DAL | Dalles | {dalles} | 96 | =C9*D9 | =E9*30% | | | |
| MO | Main-d’œuvre | 12 | {mo} | =C10*D10 | =E10*30% | | | |
{neuve}| | Sous-total Lot 2 | | | =SUM(E9:E10) | | | | |
| | | | | | | | | |
| | | | Total HT | {total} | | | | |
| | | | TVA {taux} | =E13*{taux.replace(' ', '')} | | | | |
| | | | Total TTC | =E13+E14 | | | | |
"""


def _ouvrir(chemin: Path):
    w = openpyxl.load_workbook(chemin)
    return w["Chiffrage"], w["Tarifs"], _valeurs(w)


def test_relu_tel_quel_rien_ne_bouge(chiffrage, tmp_path):
    for texte in (_texte() + TARIFS.format(mo=42), extract_text(chiffrage) or ""):
        bilan = retoucher_classeur(chiffrage, texte, tmp_path / "s.xlsx")
        assert not bilan.change() and not bilan.gardes and not bilan.ecarts, bilan


def test_un_tarif_et_une_quantite(chiffrage, tmp_path):
    bilan = retoucher_classeur(chiffrage, _texte(dalles=25, mo=45) + TARIFS.format(mo=45), tmp_path / "s.xlsx",
                               permis=permis("Passe la main-d'œuvre à 45 € et mets 25 m² de dalles"))
    f, t, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert bilan.modifies == [("DAL : 20", "25"), ("MO : 42", "45")]
    assert (f["D6"].value, t["C4"].value) == ("=VLOOKUP(A6,Tarifs!$A$2:$C$4,3,FALSE)", 45)
    assert valeurs["Chiffrage!E13"] == 480 + 45 * 8 + 96 * 25 + 45 * 12
    assert f.column_dimensions["F"].hidden and f["A3"].fill.fgColor.rgb.endswith("2F6B3A")


def test_un_prix_donne_par_la_personne_remplace_la_formule(chiffrage, tmp_path):
    """Le modèle oublie la feuille des tarifs : le prix demandé se voit quand même."""
    bilan = retoucher_classeur(chiffrage, _texte(mo=45), tmp_path / "s.xlsx", permis=permis("La main-d'œuvre passe à 45 €"))
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert (f["D6"].value, f["D10"].value) == (45, 45) and valeurs["Chiffrage!E7"] == 480 + 45 * 8
    assert [apres for _, apres in bilan.modifies] == ["45", "45"]


def test_un_calcul_faux_du_modele_se_dit(chiffrage, tmp_path):
    bilan = retoucher_classeur(chiffrage, _texte(dalles=25, total="3 000 €"), tmp_path / "s.xlsx", permis=permis("Mets 25 m² de dalles"))
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert f["E13"].value == "=E7+E11" and valeurs["Chiffrage!E13"] == 480 + 336 + 2400 + 504
    assert bilan.ecarts == [("Total HT", "3 000 €", "3720")] and "3720 et non 3 000 €" in bilan.ecarts_en_clair()


def test_le_taux_a_cote_des_entetes(chiffrage, tmp_path):
    bilan = retoucher_classeur(chiffrage, _texte(taux="10 %"), tmp_path / "s.xlsx", permis=permis("Passe la TVA à 10 %"))
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert f["I3"].value == 0.1 and f["D14"].value == "TVA 10 %" and f["E14"].value == "=E13*taux"
    assert valeurs["Chiffrage!E14"] == pytest.approx(324) and bilan.modifies[0] == ("Taux de TVA : 20", "10 %")


def test_une_ligne_hors_des_tarifs(chiffrage, tmp_path):
    """La formule du dessus ne trouverait pas « OLI » dans les tarifs : le prix donné s'écrit."""
    neuve = "| OLI | Olivier | 3 | 185 | =C11*D11 | =E11*30% | | | |\n"
    texte = _texte(neuve=neuve, total="=E7+E12").replace("SUM(E9:E10)", "SUM(E9:E11)").replace("=E13*", "=E14*").replace("=E13+E14", "=E14+E15")
    bilan = retoucher_classeur(chiffrage, texte, tmp_path / "s.xlsx", permis=permis("Ajoute 3 oliviers à 185 € dans le lot 2"))
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert [c.value for c in f[11]][:5] == ["OLI", "Olivier", 3, 185, "=C11*D11"]
    assert f["E12"].value == "=SUM(E9:E11)" and valeurs["Chiffrage!E14"] == 3240 + 555
    assert len(bilan.ajoutes) == 1 and not bilan.modifies and "=" not in bilan.ajoutes[0]


def test_un_lot_retire_quitte_le_total(chiffrage, tmp_path):
    lignes = _texte().split("\n")
    debut = next(r for r, x in enumerate(lignes) if x.startswith("| Lot 2"))
    sans = "\n".join(lignes[:debut] + lignes[debut + 4:])
    demande = permis("Enlève le lot 2")
    juste = sans.replace("=E7+E11", "=E7").replace("=E13*20%", "=E9*20%").replace("=E13+E14", "=E9+E10")
    bilan = retoucher_classeur(chiffrage, juste, tmp_path / "s.xlsx", permis=demande)
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert f["D9"].value == "Total HT" and f["E9"].value == "=E7" and valeurs["Chiffrage!E11"] == pytest.approx(816 * 1.2)
    assert len(bilan.retires) == 4 and "Dalles" in " ".join(bilan.retires)
    # La formule du total lisait le lot retiré : sans remplaçante, rien n'est deviné.
    with pytest.raises(NonRetouchable, match="ligne retirée"):
        retoucher_classeur(chiffrage, sans.replace("=E7+E11", "816"), tmp_path / "t.xlsx", permis=demande)


def test_une_remise_entre_dans_les_totaux(chiffrage, tmp_path):
    """La TVA et le TTC partent du total après remise, pas de l'ancien."""
    bas = ("| | | | Total HT | =E7+E11 | | | | |\n| | | | Remise 15 % | =-E13*15% | | | | |\n| | | | Net HT | =E13+E14 | | | | |\n"
           "| | | | TVA 20 % | =E15*20% | | | | |\n| | | | Total TTC | =E15+E16 | | | | |\n")
    texte = _texte()[:_texte().index("| | | | Total HT")] + bas
    bilan = retoucher_classeur(chiffrage, texte, tmp_path / "s.xlsx", permis=permis("15 % de remise sur le total HT"))
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert [f[f"D{r}"].value for r in range(13, 18)] == ["Total HT", "Remise 15 %", "Net HT", "TVA 20 %", "Total TTC"]
    assert [round(valeurs[f"Chiffrage!E{r}"], 2) for r in range(13, 18)] == [3240, -486, 2754, 550.8, 3304.8]
    assert bilan.modifies == [("TVA 20 % : 648", "550,8"), ("Total TTC : 3888", "3304,8")] and not bilan.ecarts


def test_une_remise_se_range_avec_les_totaux_et_se_lit(chiffrage, tmp_path):
    """« Remise » se glissait au-dessus de la ligne vide, coupée par la colonne voisine."""
    for case in ("E13", "E14", "E15"):
        w = openpyxl.load_workbook(chiffrage)
        w["Chiffrage"][case].number_format = EUROS
        w.save(chiffrage)
    bas = ("| | | | Total HT avant remise | =E7+E11 | | | | |\n| | | | Remise 15 % | =-E13*15% | | | | |\n| | | | Total HT | =E13+E14 | | | | |\n"
           "| | | | TVA 20 % | =E15*20% | | | | |\n| | | | Total TTC | =E15+E16 | | | | |\n")
    texte = _texte()[:_texte().index("| | | | Total HT")] + bas
    bilan = retoucher_classeur(chiffrage, texte, tmp_path / "s.xlsx", permis=permis("15 % de remise sur le total HT"))
    f, _, valeurs = _ouvrir(tmp_path / "s.xlsx")
    assert [f[f"D{r}"].value for r in range(12, 18)] == [None, "Total HT avant remise", "Remise 15 %", "Total HT", "TVA 20 %", "Total TTC"]
    assert round(valeurs["Chiffrage!E17"], 2) == 3304.8 and f.column_dimensions["D"].width > 22
    assert [apres for _, apres in bilan.modifies][:1] == ["2\u202f754 €"]


def test_une_colonne_masquee_oubliee_reste_masquee(chiffrage, tmp_path):
    texte = "\n".join("|".join(x for r, x in enumerate(ligne.split("|")) if r != 6 or not ligne.startswith("|")) for ligne in _texte(dalles=25).split("\n"))
    assert "Marge" not in texte
    bilan = retoucher_classeur(chiffrage, texte, tmp_path / "s.xlsx", permis=permis("Enlève 5 m² de dalles"))
    f, _, _ = _ouvrir(tmp_path / "s.xlsx")
    assert f["F3"].value == "Marge" and f.column_dimensions["F"].hidden and not bilan.retires and f["C9"].value == 25


def test_une_colonne_de_cumul_ne_se_recalcule_pas_ligne_par_ligne(tmp_path, monkeypatch):
    """Huit cents lignes prenaient près d'une minute : chaque cumul relisait tous ceux d'avant."""
    w = openpyxl.Workbook()
    w.active.append(["Article", "Quantité", "Prix", "Total", "Cumul"])
    lignes = ["| Article | Quantité | Prix | Total | Cumul |", "| --- | --- | --- | --- | --- |"]
    for r in range(2, 122):
        formules = (f"=B{r}*C{r}", f"=E{r - 1}+D{r}" if r > 2 else "=D2")
        w.active.append([f"Article {r}", 2, 10, *formules])
        lignes.append(f"| Article {r} | {5 if r == 60 else 2} | 10 | {formules[0]} | {formules[1]} |")
    w.save(tmp_path / "c.xlsx")
    calculs = []
    d_origine = Calcul.formule
    monkeypatch.setattr(Calcul, "formule", lambda self, *a: calculs.append(1) or d_origine(self, *a))
    bilan = retoucher_classeur(tmp_path / "c.xlsx", "\n".join(lignes), tmp_path / "s.xlsx", permis=permis("Mets 5 articles 60"))
    assert bilan.modifies == [("Article 60 : 2", "5")] and not bilan.ecarts
    assert len(calculs) < 12 * 240, len(calculs)


HEURES = [["Date", "Salarié", "Heures"], ["01/12/2026", "Ada", 7], ["01/12/2026", "Bob", 7.5], ["02/12/2026", "Ada", 8]]


@pytest.fixture
def heures(tmp_path: Path) -> Path:
    w = openpyxl.Workbook()
    w.active.title = "Décembre"
    for r in HEURES:
        w.active.append(r)
    w.active["A1"].fill = PatternFill("solid", fgColor="FFE699")
    w.save(tmp_path / "heures.xlsx")
    return tmp_path / "heures.xlsx"


@pytest.mark.parametrize("tout", [True, False])
def test_une_feuille_de_plus(heures, tmp_path, tout):
    recopie = "## Décembre\n\n| Date | Salarié | Heures |\n| --- | --- | --- |\n" + "\n".join(f"| {a} | {b} | {c} |" for a, b, c in HEURES[1:]) + "\n\n"
    texte = (recopie if tout else "") + ("## Totaux\n\n| Salarié | Total heures |\n| --- | --- |\n| Ada | =SUMIF(Décembre!B2:B4;\"Ada\";Décembre!C2:C4) |\n"
                                         "| Bob | =SUMIF(Décembre!B2:B4;\"Bob\";Décembre!C2:C4) |\n| Total | =SUM(B2:B3) |\n").replace(";", ",")
    if not tout:
        texte = texte.replace("Décembre!B2:B4", "Décembre!$B:$B").replace("Décembre!C2:C4", "Décembre!$C:$C")
    bilan = retoucher_classeur(heures, texte, tmp_path / "s.xlsx", permis=permis("Ajoute une feuille avec le total des heures par salarié"))
    w = openpyxl.load_workbook(tmp_path / "s.xlsx")
    assert w.sheetnames == ["Décembre", "Totaux"] and bilan.ajoutes == ["feuille « Totaux »"] and not bilan.modifies
    valeurs = _valeurs(w)
    assert [valeurs[f"Totaux!B{r}"] for r in (2, 3, 4)] == [15, 7.5, 22.5]
    assert "€" not in w["Totaux"]["B2"].number_format
    if tout:
        assert w["Totaux"]["A1"].fill.fgColor.rgb.endswith("FFE699"), "l'aspect de la feuille voisine"


ANALYSE = """## Heures par salarié

| Salarié | Total heures | Dont heures de nuit |
| --- | --- | --- |
| Ada | 16,5 | 14 |
| Bob | 7,5 | 7 |
| **Total** | **24** | 21 |

## Jours travaillés par salarié

| Salarié | Nombre de jours |
| --- | --- |
| Ada | 2 |
| Bob | 1 |
"""


def test_un_total_additionne_de_tete_devient_une_formule(heures, tmp_path):
    """Mistral Large écrivait 91,5 h pour 85,5, dans un fichier propre."""
    bilan = retoucher_classeur(heures, ANALYSE, tmp_path / "s.xlsx", permis=permis("Ajoute une feuille avec le total des heures par salarié"))
    w = openpyxl.load_workbook(tmp_path / "s.xlsx")
    valeurs = _valeurs(w)
    assert [valeurs[f"Heures par salarié!B{r}"] for r in (2, 3, 4)] == [15, 7.5, 22.5]
    assert w["Heures par salarié"]["B2"].value == "=SUMIFS('Décembre'!$C$2:$C$4,'Décembre'!$B$2:$B$4,$A2)"
    assert bilan.ecarts == [("Ada", "16,5", "15"), ("Total", "24", "22,5")]
    # Une autre grandeur n'est pas cette somme : elle reste comme elle est écrite.
    assert w["Heures par salarié"]["C2"].value == 14 and w["Jours travaillés par salarié"]["B2"].value == 2


def test_un_tableau_croise_se_calcule(tmp_path):
    w = openpyxl.Workbook()
    w.active.title = "Relevé"
    for r in (["Salarié", "Chantier", "Heures"], ["Ada", "Nord", 7], ["Bob", "Sud", 7.5], ["Ada", "Sud", 8], ["Bob", "Nord", 6]):
        w.active.append(r)
    w.save(tmp_path / "r.xlsx")
    texte = "## Croisé\n\n| Salarié | Nord | Sud | Total |\n| --- | --- | --- | --- |\n| Ada | 7 | 8,5 | 15,5 |\n| Bob | 6 | 7,5 | 13,5 |\n| Total | 13 | 16 | 29 |"
    bilan = retoucher_classeur(tmp_path / "r.xlsx", texte, tmp_path / "s.xlsx", permis=permis("Ajoute une feuille"))
    valeurs = _valeurs(openpyxl.load_workbook(tmp_path / "s.xlsx"))
    assert [valeurs[f"Croisé!{c}4"] for c in "BCD"] == [13, 15.5, 28.5] and valeurs["Croisé!D2"] == 15
    assert ("Ada", "8,5", "8") in bilan.ecarts


def test_un_libelle_recopie_dans_la_colonne_voisine_ne_se_double_pas(chiffrage, tmp_path):
    """Mistral Large rangeait « Lot 1 » et « Total HT » sous « Désignation »."""
    texte = _texte(dalles=25).replace("| Lot 1 | |", "| | Lot 1 |").replace("| Lot 2 | |", "| | Lot 2 |").replace(
        "| | | | Total HT |", "| | Total HT | | |").replace("| | | | Total TTC |", "| | Total TTC | | |")
    bilan = retoucher_classeur(chiffrage, texte, tmp_path / "s.xlsx", permis=permis("Mets 25 m² de dalles"))
    f, _, _ = _ouvrir(tmp_path / "s.xlsx")
    assert (f["A4"].value, f["B4"].value, f["D13"].value, f["B13"].value) == ("Lot 1", None, "Total HT", None)
    assert bilan.modifies == [("DAL : 20", "25")]


def test_un_nom_seul_sur_sa_ligne_nomme_la_feuille(heures, tmp_path):
    texte = "Décembre\n\n| Date | Salarié | Heures |\n| --- | --- | --- |\n| 01/12/2026 | Ada | 7 |\n| 01/12/2026 | Bob | 7,5 |\n| 02/12/2026 | Ada | 8 |\n\nTotaux\n\n| Salarié | Heures |\n| --- | --- |\n| Ada | 15 |\n"
    retoucher_classeur(heures, texte, tmp_path / "s.xlsx")
    assert openpyxl.load_workbook(tmp_path / "s.xlsx").sheetnames == ["Décembre", "Totaux"]


def test_une_formule_en_erreur_ne_s_ecrit_pas(heures, tmp_path):
    texte = "## Totaux\n\n| Salarié | Heures |\n| --- | --- |\n| Ada | =1/0 |\n"
    with pytest.raises(NonRetouchable, match="erreur"):
        retoucher_classeur(heures, texte, tmp_path / "s.xlsx", permis=permis("Ajoute un onglet des totaux"))


def test_la_recherche_dans_une_table():
    w = openpyxl.Workbook()
    for r in (["A", 1], ["B", 2], [10, "dix"], [20, "vingt"]):
        w.active.append(r)
    w.active["D1"], w.active["D2"], w.active["D3"] = '=VLOOKUP("b",A1:B4,2,FALSE)', "=VLOOKUP(15,A3:B4,2)", '=VLOOKUP("z",A1:B4,2,0)'
    calcul = Calcul(w)
    assert (calcul.valeur(w.active, 1, 4), calcul.valeur(w.active, 2, 4)) == (2, "dix")
    with pytest.raises(EnErreur):
        calcul.valeur(w.active, 3, 4)


async def test_un_fichier_refait_se_dit_toujours(db_session, heures):
    """Sans ligne retrouvée non plus : le même document, à la mise en page de THÉRÈSE, est annoncé."""
    fil = Conversation(title="Heures")
    db_session.add(fil)
    await db_session.flush()
    import json

    db_session.add(Message(conversation_id=fil.id, role="user", content="Regroupe par jour",
                           extra_data=json.dumps({"attachments": [{"path": str(heures), "name": heures.name}]})))
    await db_session.commit()
    contenu = "| Jour | Ada et Bob, décembre 2026 |\n| --- | --- |\n| 01/12/2026 | Ada 7, Bob 7.5, salarié présent |\n| 02/12/2026 | Ada 8 heures |"
    arguments = {"format": "xlsx", "title": "Heures", "content": contenu}
    note = await poser_la_retouche(arguments, db_session, fil.id, "Regroupe par jour")
    assert "_retouche" not in arguments and "mise en page de THÉRÈSE" in arguments["_aspect_inchange"]
    assert "À dire à l'utilisateur" in note
