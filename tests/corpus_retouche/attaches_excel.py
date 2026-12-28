"""Ce qui s'attache à une ligne ou à une colonne d'un classeur la suit, ou part avec elle, et chaque référence du fichier reste valide.

Lu dans les pièces du fichier, sans l'application : un lien, une note et sa bulle, une liste de choix, une couleur d'alerte, une photo, les volets,
le curseur, le filtre, les sauts de page, les noms, les graphiques."""
import hashlib
import posixpath
import re
import zipfile
from pathlib import Path

from lxml import etree
from openpyxl.utils import column_index_from_string, get_column_letter, range_boundaries

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
XDR = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
G = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
X = "{urn:schemas-microsoft-com:office:excel}"
V = "{urn:schemas-microsoft-com:vml}"
CASE = r"\$?([A-Z]{1,3})\$?([1-9]\d{0,6})"
ADRESSE = re.compile(rf"(?:('(?:[^']|'')+'|[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)!)?(?<![\w.]){CASE}(?::{CASE})?(?![\w(.])")
#: Une liste vide, ou qui ment sur son compte : Excel propose de réparer le fichier.
LISTES = ("hyperlinks", "dataValidations", "mergeCells", "rowBreaks", "colBreaks", "protectedRanges", "ignoredErrors", "conditionalFormatting", "cellWatches",
          "conditionalFormattings", "sparklines", "sparklineGroups", "definedNames", "cols")


def _nom(e):
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _ordonnee(zone, *, seule=False):
    """« B4 » ou « B4:C9 », dans la feuille, et dans l'ordre."""
    m = re.fullmatch(rf"{CASE}(?::{CASE})?", zone)
    if not m or (seule and m[3]):
        return False
    c1, l1, c2, l2 = column_index_from_string(m[1]), int(m[2]), column_index_from_string(m[3] or m[1]), int(m[4] or m[2])
    return 1 <= c1 <= c2 <= 16384 and 1 <= l1 <= l2 <= 1048576


class Classeur:
    def __init__(self, chemin: Path):
        with zipfile.ZipFile(chemin) as z:
            self.noms, self.pieces = z.namelist(), {n: z.read(n) for n in z.namelist()}
        classeur = self.arbre("xl/workbook.xml")
        liens = {i: cible for i, _, cible, _ in self.liens("xl/workbook.xml")}
        self.feuilles = {s.get("name"): liens[s.get(f"{R}id")] for s in classeur.iter(f"{M}sheet")}
        self.definis = [(d.get("name"), d.text or "") for d in classeur.iter(f"{M}definedName")]
        self.graphiques = [f.text or "" for n in self.noms if re.match(r"xl/charts/chart\d", n) for f in self.arbre(n).iter(f"{G}f")]

    def arbre(self, nom):
        return etree.fromstring(self.pieces[nom])

    def liens(self, nom):
        rels = posixpath.join(posixpath.dirname(nom), "_rels", posixpath.basename(nom) + ".rels")
        for x in self.arbre(rels) if rels in self.pieces else ():
            cible, dehors = x.get("Target") or "", x.get("TargetMode") == "External"
            chemin = cible if dehors else cible.lstrip("/") if cible.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(nom), cible))
            yield x.get("Id"), x.get("Type").rpartition("/")[2], chemin, dehors


def _formule_valide(texte, feuilles, ou):
    if "#REF!" in texte:
        return [f"{ou} : {texte}"]
    fautes = []
    for m in ADRESSE.finditer(re.sub(r'"[^"]*"', '""', texte)):
        feuille = (m[1] or "").strip("'").replace("''", "'")
        if (feuille and feuille not in feuilles) or not _ordonnee(m[0].rpartition("!")[2]):
            fautes.append(f"{ou} : {texte}")
    for a, b in re.findall(r"\$?([A-Z]{1,3}):\$?([A-Z]{1,3})(?![\w(])", texte):
        if column_index_from_string(a) > column_index_from_string(b):
            fautes.append(f"{ou} : {texte}")
    return fautes + [f"{ou} : {texte}" for a, b in re.findall(r"(?<![\w$])\$?(\d+):\$?(\d+)(?!\d)", texte) if not 1 <= int(a) <= int(b)]


def validite(chemin: Path) -> list[str]:
    """Chaque référence du fichier : une case ou une plage qui existe, dans l'ordre, et rien de vide ni d'orphelin."""
    w, fautes = Classeur(chemin), []
    for nom in w.noms:
        if nom.endswith(".rels"):
            porteur = posixpath.join(posixpath.dirname(posixpath.dirname(nom)), posixpath.basename(nom)[:-5])
            fautes += [f"{nom} : {cible} absent" for _, _, cible, dehors in w.liens(porteur) if not dehors and cible not in w.pieces] if porteur in w.pieces else []
    for declare in w.arbre("[Content_Types].xml"):
        if declare.get("PartName") and declare.get("PartName").lstrip("/") not in w.pieces:
            fautes.append(f"type déclaré sans pièce : {declare.get('PartName')}")
    for titre, piece in w.feuilles.items():
        racine = w.arbre(piece)
        rangs = [int(r.get("r")) for r in racine.iter(f"{M}row")]
        if rangs != sorted(set(rangs)):
            fautes.append(f"{titre} : lignes en désordre ou en double")
        hors = [e for bloc in racine if bloc.tag != f"{M}sheetData" for e in bloc.iter()]
        for e in hors:
            nom = _nom(e)
            for a in ("sqref", "ref"):
                if e.get(a) is not None and not (e.get(a) and all(_ordonnee(z) for z in e.get(a).split())):
                    fautes.append(f"{titre} : {nom} {a}=« {e.get(a)} »")
            for a in ("topLeftCell", "activeCell"):
                if e.get(a) is not None and not _ordonnee(e.get(a), seule=True):
                    fautes.append(f"{titre} : {nom} {a}=« {e.get(a)} »")
            if nom == "sqref" and not (e.text and all(_ordonnee(z) for z in e.text.split())):
                fautes.append(f"{titre} : {nom} « {e.text} »")
            if nom in LISTES and not [x for x in e if _nom(x) not in ("sqref", "")]:
                fautes.append(f"{titre} : {nom} vide")
            if nom in LISTES and e.get("count") and int(e.get("count")) != len(e):
                fautes.append(f"{titre} : {nom} en compte {e.get('count')} pour {len(e)}")
            if nom in ("formula", "formula1", "formula2", "f") and e.text:
                fautes += _formule_valide(e.text, w.feuilles, f"{titre} : {nom}")
            if nom == "selection" and e.get("activeCell") and not any(
                    a <= c <= d and b <= r <= f for c, r, _, _ in [range_boundaries(e.get("activeCell"))] for a, b, d, f in map(range_boundaries, e.get("sqref").split())):
                fautes.append(f"{titre} : le curseur {e.get('activeCell')} est hors de {e.get('sqref')}")
            if nom == "autoFilter" and e.get("ref"):
                a, _, b, _ = range_boundaries(e.get("ref"))
                fautes += [f"{titre} : filtre sur la colonne {x.get('colId')}" for x in e.iter(f"{M}filterColumn") if not 0 <= int(x.get("colId")) <= b - a]
        for vue in racine.iter(f"{M}sheetView"):
            volet = vue.find(f"{M}pane")
            if volet is not None and (volet.get("state") or "").startswith("frozen"):
                debut, coin = range_boundaries(vue.get("topLeftCell") or "A1"), range_boundaries(volet.get("topLeftCell"))
                figes = [int(float(volet.get(a) or 0)) for a in ("xSplit", "ySplit")]
                if not any(figes) or any(n and coin[k] < debut[k] + n for k, n in enumerate(figes)):
                    fautes.append(f"{titre} : volets figés {figes}, première case {volet.get('topLeftCell')}")
        sauts = [int(b.get("id")) for b in racine.iter(f"{M}brk")]
        if any(x < 1 for x in sauts) or len(sauts) != len(set(sauts)):
            fautes.append(f"{titre} : sauts de page {sauts}")
        fusions = [range_boundaries(x.get("ref")) for x in racine.iter(f"{M}mergeCell")]
        fautes += [f"{titre} : fusions qui se couvrent {a} {b}" for i, a in enumerate(fusions) for b in fusions[i + 1:] if a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]]
        cites = {v for e in racine.iter() for a, v in e.attrib.items() if a.startswith(R)}
        liens = list(w.liens(piece))
        fautes += [f"{titre} : lien {x} sans adresse" for x in cites - {i for i, *_ in liens}]
        fautes += [f"{titre} : adresse {cible} oubliée dans le fichier" for i, sorte, cible, _ in liens if sorte == "hyperlink" and i not in cites]
        fautes += _voisines_valides(w, titre, liens, racine)
    for nom, texte in w.definis:
        fautes += _formule_valide(texte, w.feuilles, f"nom {nom}") if texte else [f"nom {nom} vide"]
    for texte in w.graphiques:
        fautes += _formule_valide(texte, w.feuilles, "graphique")
    return sorted(set(fautes))


def _voisines_valides(w, titre, liens, racine):
    fautes, notes, bulles = [], [], []
    for _, sorte, piece, dehors in liens:
        if dehors or piece not in w.pieces:
            continue
        if sorte == "comments":
            notes += [x.get("ref") for x in w.arbre(piece).iter(f"{M}comment")]
        elif sorte == "vmlDrawing":
            for d in w.arbre(piece).iter(f"{X}ClientData"):
                if d.get("ObjectType") == "Note":
                    bulles.append(f"{get_column_letter(int(d.find(f'{X}Column').text) + 1)}{int(d.find(f'{X}Row').text) + 1}")
                    cadre = [int(x) for x in d.find(f"{X}Anchor").text.split(",")] if d.find(f"{X}Anchor") is not None else []
                    if cadre and (min(cadre) < 0 or cadre[0] > cadre[4] or cadre[2] > cadre[6]):
                        fautes.append(f"{titre} : bulle au cadre {cadre}")
        elif sorte == "table":
            t = w.arbre(piece)
            a, b, c, d = range_boundaries(t.get("ref"))
            colonnes = [x.get("name") for x in t.iter(f"{M}tableColumn")]
            if d - b + 1 < int(t.get("headerRowCount") or 1) + int(t.get("totalsRowCount") or 0) + 1 or len(colonnes) != c - a + 1 or len(set(colonnes)) != len(colonnes):
                fautes.append(f"{titre} : tableau {t.get('name')} {t.get('ref')}, colonnes {colonnes}")
            fautes += [f"{titre} : tableau, {_nom(e)} {e.get('ref')}" for e in t.iter() if e.get("ref") is not None and not _ordonnee(e.get("ref"))]
        elif sorte == "drawing":
            ids = {i for i, *_ in w.liens(piece)}
            for ancre in w.arbre(piece):
                bouts = [(int(x.find(f"{XDR}row").text), int(x.find(f"{XDR}rowOff").text), int(x.find(f"{XDR}col").text), int(x.find(f"{XDR}colOff").text))
                         for x in (ancre.find(f"{XDR}from"), ancre.find(f"{XDR}to")) if x is not None]
                if any(min(b) < 0 for b in bouts) or (len(bouts) == 2 and (bouts[0][:2] >= bouts[1][:2] or bouts[0][2:] >= bouts[1][2:])):
                    fautes.append(f"{titre} : dessin ancré {bouts}")
                fautes += [f"{titre} : dessin sans son image {v}" for e in ancre.iter() for a, v in e.attrib.items() if a.startswith(R) and v and v not in ids]
    if sorted(notes) != sorted(bulles):
        fautes.append(f"{titre} : notes en {sorted(notes)}, bulles en {sorted(bulles)}")
    return fautes


def _cases(zones, jusqu_a=60):
    return {(r, c) for z in zones.split() for a, b, d, e in [range_boundaries(z)] for r in range(b, min(e, jusqu_a) + 1) for c in range(a, min(d, 40) + 1)}


def attaches(chemin: Path, feuille: str, jusqu_a: int = 60) -> dict:
    """{(sorte, ce que c'est): les cases qui le portent}."""
    w = Classeur(chemin)
    piece, vu = w.feuilles[feuille], {}
    racine, liens = w.arbre(piece), {i: (sorte, cible) for i, sorte, cible, _ in w.liens(w.feuilles[feuille])}

    def poser(sorte, quoi, cases):
        vu.setdefault((sorte, quoi), set()).update(cases)

    def sans_place(formule, zones=""):
        """« $E2 », dans une règle qui commence ligne 2, lit sa propre ligne : « @0 ». Le même décalage est voulu dans la copie."""
        debut = range_boundaries(zones.split()[0])[1] if zones else 0
        return re.sub(r"\$?[A-Z]{1,3}(\$?)(\d+)", lambda m: "@" if m[1] or not zones else f"@{int(m[2]) - debut}", formule or "")

    for h in racine.iter(f"{M}hyperlink"):
        poser("lien", (liens.get(h.get(f"{R}id")) or ("", re.sub(r"\d+", "", h.get("location") or "")))[1], _cases(h.get("ref")))
    for v in racine.iter(f"{M}dataValidation"):
        poser("liste de choix", (v.get("type"), v.get("operator"), sans_place(v.findtext(f"{M}formula1"), v.get("sqref"))), _cases(v.get("sqref"), jusqu_a))
    for bloc in racine.iter(f"{M}conditionalFormatting"):
        for regle in bloc.iter(f"{M}cfRule"):
            poser("couleur d’alerte", (regle.get("type"), regle.get("operator"), sans_place(regle.findtext(f"{M}formula"), bloc.get("sqref"))), _cases(bloc.get("sqref"), jusqu_a))
    for sorte, cible in liens.values():
        if sorte == "comments":
            for n in w.arbre(cible).iter(f"{M}comment"):
                poser("note", "".join(n.itertext()), _cases(n.get("ref")))
        elif sorte == "drawing":
            images = {i: c for i, _, c, _ in w.liens(cible)}
            for ancre in w.arbre(cible):
                for photo in ancre.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"):
                    coin, bout = ancre.find(f"{XDR}from"), ancre.find(f"{XDR}to")
                    a = (int(coin.find(f"{XDR}row").text) + 1, int(coin.find(f"{XDR}col").text) + 1)
                    taille = (int(bout.find(f"{XDR}row").text) + 1 - a[0], int(bout.find(f"{XDR}col").text) + 1 - a[1]) if bout is not None else (
                        ancre.find(f"{XDR}ext").get("cx"), ancre.find(f"{XDR}ext").get("cy"))
                    haute = next((float(r.get("ht") or 15) for r in racine.iter(f"{M}row") if r.get("r") == str(a[0])), 15) * 12700
                    grande = bout is None and int(taille[1]) > 1.5 * haute  # Un logo sur plusieurs lignes n'appartient pas à la première.
                    poser("image", (hashlib.md5(w.pieces[images[photo.get(f"{R}embed")]]).hexdigest()[:8], taille), {(*a, "grande")} if grande else {a})
    return vu


def _regle_partie(chemin: Path, feuille: str, cle, ou) -> bool:
    """« $E2="fini" », quand la colonne E est partie : la règle ne lit plus rien."""
    w = Classeur(chemin)
    for e in w.arbre(w.feuilles[feuille]).iter(f"{M}formula", f"{M}formula1"):
        if re.sub(r"\$?[A-Z]{1,3}\$?\d+", "@", e.text or "") != re.sub(r"@-?\d+", "@", cle[1][2]):
            continue
        for col_fixe, col, lig_fixe, lig in re.findall(r"(\$?)([A-Z]{1,3})(\$?)(\d+)", e.text or ""):
            c = column_index_from_string(col)
            if (col_fixe and all(ou(r, c) is None for r in range(1, 60))) or (lig_fixe and all(ou(int(lig), k) is None for k in range(1, 40))):
                return True
    return False


def comparer(avant: Path, apres: Path, feuille: str, ou, lignes: int = 60, colonnes: int = 40) -> list[tuple[str, str, str]]:
    """`ou(ligne, colonne)` : la place d'une case dans la copie, None si elle est partie. Une règle peut gagner la ligne ajoutée, pas une voisine."""
    a, b, ecarts = attaches(avant, feuille, 55), attaches(apres, feuille), []
    venues = {p: (r, c) for r in range(1, lignes + 1) for c in range(1, colonnes + 1) if (p := ou(r, c)) is not None}

    def dire(cases):
        return ", ".join(f"{get_column_letter(c)}{r}" for r, c in sorted(cases)) or "nulle part"

    for cle in {**a, **b}:
        voulues = {p for x in a.get(cle, ()) if (p := ou(*x[:2])) is not None}
        trouvees = {x[:2] for x in b.get(cle, ())}
        if not voulues and any(len(x) > 2 for x in a.get(cle, ())):
            voulues = {x[:2] for x in a[cle]}
        if voulues and not trouvees and cle[0] in ("couleur d’alerte", "liste de choix") and _regle_partie(avant, feuille, cle, ou):
            continue
        siennes = {x[:2] for x in a.get(cle, ())}
        chez_un_autre = {x for x in trouvees - voulues if x in venues and venues[x] not in siennes}
        if voulues - trouvees or chez_un_autre or (cle[0] in ("lien", "note", "image") and trouvees != voulues):
            ecarts.append((f"{cle[0]} mal placé", f"{feuille}!{dire({x[:2] for x in a.get(cle, ())})}", f"{str(cle[1])[:60]} attendu en {dire(voulues)}, trouvé en {dire(trouvees)}"))
    return ecarts
