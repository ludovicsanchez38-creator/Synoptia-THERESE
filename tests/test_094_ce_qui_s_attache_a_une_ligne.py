"""« Enlève Mme Isnard » : son lien mail et sa note restaient sur la ligne du suivant, et un clic sur le mail de M. Roux lui écrivait à elle.

Ce qui s'attache à une ligne ou à une colonne la suit, ou part avec elle, et chaque référence reste une case qui existe : liens, notes, listes de choix, alertes,
photos, volets, curseur, filtre, zone et titres d'impression, sauts de page, noms, graphiques. Données inventées."""
import re

import pytest
from app.services.file_parser import extract_text
from app.services.retouche.commun import NonRetouchable
from app.services.retouche.ecriture_classeur import Ecriture
from app.services.retouche.formules import Decalage
from app.services.retouche.geste import retoucher
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.utils import get_column_letter
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.table import Table

from tests.corpus_retouche import attaches_excel, fabrique_attaches, resultats
from tests.test_094_deux_listes_cote_a_cote import _grille, _texte, comptes  # noqa: F401

NOM = "A01 carnet de clients.xlsx"
MAILS = {r: x[3] for r, x in enumerate(fabrique_attaches.CLIENTS, start=2)}


@pytest.fixture
def carnet(tmp_path, monkeypatch):
    monkeypatch.setattr(resultats, "CONNUS", {NOM: resultats.CONNUS[NOM]})
    fabrique_attaches.tout(tmp_path)
    resultats.poser(tmp_path)
    assert not attaches_excel.validite(tmp_path / NOM)
    return tmp_path / NOM


def _place(ligne, place, sens):
    """Où va une case quand une ligne (ou une colonne) arrive ou part à cette place."""
    def ou(r, c):
        n = r if ligne else c
        if sens < 0 and n == place:
            return None
        n += sens * (n >= place)
        return (n, c) if ligne else (r, n)
    return ou


def _zone(ou, l1, c1, l2, c2):
    """La plage d'origine, moins ce qui en est parti."""
    cases = [p for r in range(l1, l2 + 1) for c in range(c1, c2 + 1) if (p := ou(r, c))]
    return (min(cases)[0], min(c for _, c in cases), max(cases)[0], max(c for _, c in cases)) if cases else None


def _controler(avant, apres, ligne, place, sens):
    ou, w = _place(ligne, place, sens), attaches_excel.Classeur(apres)
    assert not attaches_excel.validite(apres)
    assert not attaches_excel.comparer(avant, apres, "Clients", ou)

    def lue(texte):
        c1, l1, c2, l2 = attaches_excel.range_boundaries(texte.rpartition("!")[2].replace("$", ""))
        return l1, c1, l2, c2

    def suit(texte, *plage):
        """La plage a suivi ; elle a pu prendre la ligne ou la colonne ajoutée à son bord."""
        voulue, trouvee = _zone(ou, *plage), lue(texte)
        larges = [voulue]
        if sens > 0:
            larges += [tuple(x + (i == (2 if ligne else 3)) for i, x in enumerate(voulue)), tuple(x - (i == (0 if ligne else 1)) for i, x in enumerate(voulue))]
        assert trouvee in larges, f"{texte} au lieu de {voulue}"

    racine, noms = w.arbre(w.feuilles["Clients"]), dict(w.definis)
    for nom, plage in (("Montants", (2, 6, 6, 6)), ("Chantier_C03", (4, 6, 4, 6)), ("_xlnm.Print_Area", (1, 1, 7, 7)), ("_xlnm._FilterDatabase", (1, 1, 6, 7))):
        if _zone(ou, *plage) is None or nom not in noms:
            assert nom not in noms or nom.startswith("_xlnm"), f"{nom} nomme encore {noms.get(nom)}"
            assert _zone(ou, *plage) is None or nom == "_xlnm._FilterDatabase"
        else:
            suit(noms[nom], *plage)
    titres = _zone(ou, 1, 1, 1, 7)
    assert noms.get("_xlnm.Print_Titles", "").rpartition("!")[2] == (f"${titres[0]}:${titres[0]}" if titres else "")
    filtre = racine.find(f"{attaches_excel.M}autoFilter")
    suit(filtre.get("ref"), 1, 1, 6, 7)
    statut = ou(1 if ou(1, 5) else 2, 5)
    colonnes = [lue(filtre.get("ref"))[1] + int(x.get("colId")) for x in filtre]
    assert colonnes == ([statut[1]] if statut else []), "le filtre reste sur « Statut »"
    # Les volets : les mêmes lignes et les mêmes colonnes restent figées, celle qui s'y ajoute aussi.
    volet = racine.find(f".//{attaches_excel.M}pane")
    figes = {a: int(float(volet.get(a) or 0)) if volet is not None else 0 for a in ("ySplit", "xSplit")}
    dedans = place == 1
    assert figes == {"ySplit": 1 + (sens if ligne and dedans else 0), "xSplit": 1 + (sens if not ligne and dedans else 0)}
    if volet is not None:
        assert volet.get("topLeftCell") == f"{get_column_letter(figes['xSplit'] + 1)}{figes['ySplit'] + 1}", "la ligne ajoutée sous l'en-tête se voit à l'ouverture"
    saut = [int(x.get("id")) for x in racine.iter(f"{attaches_excel.M}brk")]
    assert saut in ([ou(5, 1)[0] - 1] if ou(5, 1) else [4], [ou(4, 1)[0]] if ou(4, 1) else [3]), "la page se coupe entre les mêmes clients"
    # Le graphique, et ce qu'il garde en mémoire.
    voulus = [_zone(ou, 1, 6, 1, 6), _zone(ou, 2, 2, 6, 2), _zone(ou, 2, 6, 6, 6)]
    if voulus[2] is None:
        assert not [x for x in w.graphiques if "$F$" in x and "B" not in x], "la colonne tracée est partie, sa série aussi"
    else:
        lues = [x for x in w.graphiques]
        assert len(lues) == sum(v is not None for v in voulus), lues
        suit(lues[-1], 2, 6, 6, 6)
    lien = attaches_excel.etree.fromstring(w.pieces[w.feuilles["Sommaire"]]).find(f".//{attaches_excel.M}hyperlink").get("location")
    assert lien == "Clients!{}{}".format(*((get_column_letter(p[1]), p[0]) if (p := ou(4, 2)) else ("B", 4)))
    tout = b"".join(w.pieces.values())
    if sens < 0:
        for r, mail in MAILS.items():
            assert (mail.encode() in tout) == (ou(r, 4) is not None or b"<t>" + mail.encode() in tout), f"{mail} reste dans le fichier"


@pytest.mark.parametrize("sens", [1, -1], ids=["ajouter", "retirer"])
@pytest.mark.parametrize(("ligne", "place"), [(True, x) for x in range(1, 9)] + [(False, x) for x in range(1, 9)],
                         ids=[f"ligne-{x}" for x in range(1, 9)] + [f"colonne-{x}" for x in range(1, 9)])
def test_tout_suit_sa_ligne_ou_part_avec_elle(carnet, tmp_path, ligne, place, sens):
    ecriture = Ecriture(carnet)
    ecriture.decaler(Decalage("Clients", ligne, place, sens))
    ecriture.enregistrer(tmp_path / "copie.xlsx")
    _controler(carnet, tmp_path / "copie.xlsx", ligne, place, sens)
    load_workbook(tmp_path / "copie.xlsx")


def test_la_ligne_qui_ouvre_la_liste_entre_dans_les_plages(carnet, tmp_path):
    """Ajoutée sous l'en-tête : la liste de choix, l'alerte, le graphique et le nom défini commencent à elle, et l'alerte lit toujours sa propre ligne."""
    ecriture = Ecriture(carnet)
    ecriture.decaler(Decalage("Clients", True, 2, 1, tete=True))
    ecriture.enregistrer(tmp_path / "copie.xlsx")
    _controler(carnet, tmp_path / "copie.xlsx", True, 2, 1)
    f = load_workbook(tmp_path / "copie.xlsx")["Clients"]
    assert {str(x.sqref): [r.formula for r in x.rules] for x in f.conditional_formatting} == {"F2:F7": [["1000"]], "A2:G7": [['$E2="fini"']], "A5:G5": [["$F$5>1500"]]}
    assert sorted(str(x.sqref) for x in f.data_validations.dataValidation) == ["C5", "E2:E7", "F2:F7"]


def test_un_titre_fusionne_en_hauteur_reste_lisible(tmp_path):
    """« Pains », fusionné sur trois lignes : une ligne ajoutée en tête ne le cache pas."""
    w = Workbook()
    f = w.active
    for x in (["Famille", "Produit", "Prix"], ["Pains", "Baguette", 1], [None, "Seigle", 3], [None, "Mie", 2], ["Total", None, "=SUM(C2:C4)"]):
        f.append(x)
    f.merge_cells("A2:A4")
    w.save(tmp_path / "a.xlsx")
    lu = extract_text(tmp_path / "a.xlsx").replace("Pains | Baguette | 1", "Pains | Complet | 4\n | Baguette | 1")
    retoucher("xlsx", tmp_path / "a.xlsx", lu, tmp_path / "b.xlsx", message="Ajoute le pain complet, 4 €, en premier.", comprise={"reprise": "corriger"})
    f = load_workbook(tmp_path / "b.xlsx").active
    fusions = [m.bounds for m in f.merged_cells.ranges]
    titres = [(c.row, c.value) for c in f["A"] if c.value]
    assert not attaches_excel.validite(tmp_path / "b.xlsx") and "Pains" in dict(titres).values()
    assert all((f.cell(b, a).value or "") == "Pains" for a, b, *_ in fusions), f"{fusions} cache un titre : {titres}"
    assert {f.cell(r, 2).value: f.cell(r, 3).value for r in range(2, 6)} == {"Complet": 4, "Baguette": 1, "Seigle": 3, "Mie": 2} and f["C6"].value == "=SUM(C2:C5)"


def _demander(carnet, copie, message, faire, retire=()):
    lu = extract_text(carnet)
    tete, lignes = lu.split("\n\n", 1)
    corps, _, reste = lignes.partition("\n## ")
    corps = "\n".join(faire(corps.split("\n")))
    comprise = {"reprise": "corriger", **({"a_retirer": list(retire)} if retire else {})}
    return retoucher("xlsx", carnet, f"{tete}\n\n{corps}\n## {reste}", copie, message=message, comprise=comprise)


@pytest.mark.parametrize("rang", [1, 3, 5], ids=["début", "milieu", "fin"])
def test_enleve_un_client(carnet, tmp_path, rang):
    code, nom, *_ = fabrique_attaches.CLIENTS[rang - 1]
    _demander(carnet, tmp_path / "copie.xlsx", f"Enlève {nom}, c'est fini.", lambda t: [x for x in t if not x.startswith(code)], [f"{code} | {nom}"])
    _controler(carnet, tmp_path / "copie.xlsx", True, rang + 1, -1)
    f = load_workbook(tmp_path / "copie.xlsx")["Clients"]
    assert [f.cell(r, 2).value for r in range(2, 6)] == [x[1] for x in fabrique_attaches.CLIENTS if x[1] != nom] and f["F6"].value == "=SUM(F2:F5)"
    assert all(f.cell(r, 4).hyperlink.target == f"mailto:{f.cell(r, 4).value}" for r in range(2, 6)), "chaque mail écrit à la bonne personne"


@pytest.mark.parametrize("rang", [0, 3, 5], ids=["début", "milieu", "fin"])
def test_ajoute_un_client(carnet, tmp_path, rang):
    neuve = "C-06 | Vidal | Volx | vidal@exemple.test | à faire | 500,00 € | "
    _demander(carnet, tmp_path / "copie.xlsx", "Ajoute Mme Vidal, de Volx, 500 €, à faire.", lambda t: [*t[:rang + 1], neuve, *t[rang + 1:]])
    _controler(carnet, tmp_path / "copie.xlsx", True, rang + 2, 1)
    f = load_workbook(tmp_path / "copie.xlsx")["Clients"]
    assert f.cell(rang + 2, 2).value == "Vidal" and f["F8"].value == "=SUM(F2:F7)", "le total compte la ligne ajoutée"


@pytest.mark.parametrize("titre", ["N°", "Contact", "Photo"], ids=["début", "milieu", "fin"])
def test_enleve_une_colonne(carnet, tmp_path, titre):
    place = ["N°", "Client", "Ville", "Contact", "Statut", "Montant", "Photo"].index(titre)
    _demander(carnet, tmp_path / "copie.xlsx", f"Enlève la colonne {titre}.", lambda t: [" | ".join(x for i, x in enumerate(y.split(" | ")) if i != place) for y in t], [titre])
    _controler(carnet, tmp_path / "copie.xlsx", False, place + 1, -1)


@pytest.mark.parametrize("place", [3, 7], ids=["milieu", "fin"])
def test_ajoute_une_colonne(carnet, tmp_path, place):
    valeurs = ["Téléphone", "04 92 00 00 01", "04 92 00 00 02", "04 92 00 00 03", "04 92 00 00 04", "04 92 00 00 05", ""]
    _demander(carnet, tmp_path / "copie.xlsx", "Ajoute une colonne Téléphone.",
              lambda t: [" | ".join([*(c := y.split(" | "))[:place], v, *c[place:]]) for y, v in zip(t, valeurs, strict=False)] + t[7:])
    _controler(carnet, tmp_path / "copie.xlsx", False, place + 1, 1)


def test_deux_listes_cote_a_cote_ont_chacune_leurs_notes(tmp_path):
    """Une ligne de moins à gauche : la note, sa bulle et le lien de droite ne bougent pas."""
    w = Workbook()
    f = w.active
    f.title = "Listes"
    for x in (["Vente", "Prix", None, "Achat", "Prix"], ["Roux", 1, None, "Bois", 5], ["Isnard", 2, None, "Vis", 6], ["Haddad", 3, None, "Colle", 7]):
        f.append(x)
    for ref in ("A3", "A4", "D3", "D4"):
        f[ref].comment, f[ref].hyperlink = Comment(f"note de {f[ref].value}", "Atelier"), f"mailto:{f[ref].value.lower()}@exemple.test"
    f.merge_cells("D3:E3")
    w.save(tmp_path / "a.xlsx")
    for place, sens in ((3, -1), (3, 1)):
        ecriture = Ecriture(tmp_path / "a.xlsx")
        ecriture.decaler(Decalage("Listes", True, place, sens, colonnes=(1, 2)))
        ecriture.enregistrer(tmp_path / "b.xlsx")
        gauche = _place(True, place, sens)
        assert not attaches_excel.validite(tmp_path / "b.xlsx")
        assert not attaches_excel.comparer(tmp_path / "a.xlsx", tmp_path / "b.xlsx", "Listes", lambda r, c, g=gauche: g(r, c) if c <= 2 else (r, c))


def test_une_note_ne_fait_pas_perdre_la_ligne_de_l_autre_liste(tmp_path, comptes):  # noqa: F811
    """Une seule note à gauche, et la ligne entière partait : l'achat de droite avec elle."""
    w = load_workbook(comptes)
    f = w["Mars"]
    f["B5"].comment, f["B3"].hyperlink, f["F3"].comment = Comment("relancée", "Atelier"), "mailto:sorel@exemple.test", Comment("facture reçue", "Atelier")
    w.save(tmp_path / "a.xlsx")
    g = [x if x[0] != "A-2" else None for x in _grille(tmp_path / "a.xlsx")]
    gauche, droite = [x[:5] for x in g if x], [x[5:] for x in _grille(tmp_path / "a.xlsx")]
    texte = _texte([(gauche[i] if i < len(gauche) else [""] * 5) + d for i, d in enumerate(droite)])
    retoucher("xlsx", tmp_path / "a.xlsx", texte, tmp_path / "c.xlsx", message="Enlève la facture de M. Sorel.", comprise={"reprise": "corriger", "a_retirer": ["A-2 | M. Sorel"]})
    f = load_workbook(tmp_path / "c.xlsx")["Mars"]
    assert [f.cell(r, 6).value for r in range(2, 7)] == ["Grossiste Fictif", "Transport Nord", "Papeterie", "Total", "Reste à payer"]
    assert [f.cell(r, 2).value for r in range(2, 6)] == ["Mme Roux", "Café Fictif", "Mme Tanguy", "M. Ubald"]
    retrait = _place(True, 3, -1)
    assert not attaches_excel.validite(tmp_path / "c.xlsx")
    assert not attaches_excel.comparer(tmp_path / "a.xlsx", tmp_path / "c.xlsx", "Mars", lambda r, c: retrait(r, c) if c <= 4 else (r, c), 10, 8)


@pytest.mark.parametrize(("apres", "cumuls", "moyennes"), [
    ("Mois | Vente | Cumul | Moyenne", ["=SUM($B$2:B3)", "=SUM($B$2:B4)", "=SUM($B$2:B5)", "=SUM($B$2:B6)"], ["=AVERAGE(B3:B5)", "=AVERAGE(B4:B6)"]),
    ("avril | 40 | 100 | 30", ["=SUM($B$2:B2)", "=SUM($B$2:B3)", "=SUM($B$2:B4)", "=SUM($B$2:B5)"], ["=AVERAGE(B2:B4)", "=AVERAGE(B3:B5)"]),
], ids=["début", "fin"])
def test_un_cumul_s_arrete_a_sa_ligne(tmp_path, apres, cumuls, moyennes):
    """« =SUM($B$2:B5) » en face d'avril : le mois ajouté dessous n'y entre pas, celui ajouté en tête y entre. Une moyenne sur trois mois en garde trois."""
    w = Workbook()
    f = w.active
    for x in (["Mois", "Vente", "Cumul", "Moyenne"], ["janvier", 10, 10, None], ["février", 20, 30, None], ["mars", 30, 60, 20], ["avril", 40, 100, 30], ["Total", 100, None, None]):
        f.append(x)
    w.save(tmp_path / "lu.xlsx")
    lu = extract_text(tmp_path / "lu.xlsx")
    for r in range(2, 6):
        f.cell(r, 3).value = f"=SUM($B$2:B{r})"
    f["D4"], f["D5"], f["B6"] = "=AVERAGE(B2:B4)", "=AVERAGE(B3:B5)", "=SUM(B2:B5)"
    w.save(tmp_path / "a.xlsx")
    assert apres in lu, lu
    texte = lu.replace(apres, f"{apres}\nmai | 50 |  | ").replace("Total | 100", "Total | 150")
    retoucher("xlsx", tmp_path / "a.xlsx", texte, tmp_path / "b.xlsx", message="Ajoute mai, 50 €.", comprise={"reprise": "corriger"})
    f = load_workbook(tmp_path / "b.xlsx").active
    rangs = {f.cell(r, 1).value: r for r in range(2, 8)}
    assert [f.cell(rangs[m], 3).value for m in ("janvier", "février", "mars", "avril")] == cumuls
    assert [f.cell(rangs[m], 4).value for m in ("mars", "avril")] == moyennes and f.cell(rangs["Total"], 2).value == "=SUM(B2:B6)"


def test_un_taux_nomme_ne_part_pas_en_silence(tmp_path):
    """« =B2*TVA » lisait, une fois la ligne du taux retirée, la case d'en dessous."""
    w = Workbook()
    f = w.active
    for x in (["Poste", "Montant"], ["Pose", 100], ["Dépose", 200], ["Taux", 0.2], ["Remise", 0.05], [None, None], ["TVA due", "=SUM(B2:B3)*TVA"]):
        f.append(x)
    w.defined_names["TVA"] = DefinedName("TVA", attr_text=f"{f.title}!$B$4")
    w.save(tmp_path / "a.xlsx")
    lu = extract_text(tmp_path / "a.xlsx").replace("Taux | 0.2\n", "").replace("Taux | 0,2\n", "")
    with pytest.raises(NonRetouchable):
        retoucher("xlsx", tmp_path / "a.xlsx", lu, tmp_path / "b.xlsx", message="Enlève la ligne du taux.", comprise={"reprise": "corriger", "a_retirer": ["Taux"]})


def test_un_tableau_excel_garde_une_ligne(tmp_path):
    """Un tableau sans aucune ligne sous ses titres : Excel propose de réparer le fichier."""
    w = Workbook()
    f = w.active
    f.append(["Client", "Montant"])
    f.append(["Roux", 100])
    f.add_table(Table(displayName="Clients", ref="A1:B2"))
    w.save(tmp_path / "a.xlsx")
    ecriture = Ecriture(tmp_path / "a.xlsx")
    ecriture.decaler(Decalage(f.title, True, 2, -1))
    ecriture.enregistrer(tmp_path / "b.xlsx")
    assert not attaches_excel.validite(tmp_path / "b.xlsx")


def test_une_regle_sur_toute_la_colonne_ne_sort_pas_de_la_feuille():
    d = Decalage("F", True, 5, 1)
    assert d.zone("B2:B1048576") == "B2:B1048576" and d.formule("=SUM($B$2:$B$1048576)", True) == "=SUM($B$2:$B$1048576)"
    assert re.fullmatch(r"\$C:\$C", Decalage("F", False, 2, -1).formule("$D:$D", True))
