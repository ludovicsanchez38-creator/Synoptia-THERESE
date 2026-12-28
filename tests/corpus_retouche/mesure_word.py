"""Ce qui a bougé entre un Word et sa copie. Lecture directe du XML, sans l'application."""

import hashlib
import re
import zipfile
from difflib import SequenceMatcher

from lxml import etree

N = {
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
}
def q(x):
    return "{%s}%s" % (N[x.split(":")[0]], x.split(":")[1])
JETER = {q("w:lastRenderedPageBreak"), q("w:proofErr"), q("w:bookmarkStart"), q("w:bookmarkEnd"), q("w:noProof")}
COULEURS = {q("w:color"), q("w:shd"), q("w:highlight")}
TAILLES = {q("w:sz"), q("w:szCs")}


def canon(e, sans=frozenset()):
    """Le XML sans les traces d'enregistrement ; `sans` : balises de couleur ou de taille mises de côté."""
    if e is None:
        return ""

    def ecrire(x):
        if not isinstance(x.tag, str) or x.tag in JETER or x.tag in sans:
            return ""
        if sans is COULEURS and x.tag == q("a:solidFill"):
            return ""
        att = " ".join(
            f"{k.split('}')[-1]}={v}"
            for k, v in sorted(x.attrib.items())
            if "rsid" not in k and "paraId" not in k and "textId" not in k and not (sans is COULEURS and ("olor" in k or k.endswith("fill")))
        )
        return f"<{x.tag.split('}')[-1]} {att}>{(x.text or '').strip()}{''.join(map(ecrire, x))}</>"

    s = ecrire(e)
    while (n := re.sub(r"<(?:rPr|pPr) ></>", "", s)) != s:
        s = n
    return s


class Para:
    def __init__(s, e, sans, media):
        s.e = e
        ppr = e.find(q("w:pPr"))
        s.sect = None
        s.chars = []
        s.objets = []
        s.sans = sans
        s.zones = []
        if ppr is not None:
            c = etree.fromstring(etree.tostring(ppr))
            for x in c.findall(q("w:sectPr")):
                s.sect = canon(x)
                c.remove(x)
            for x in c.findall(q("w:rPr")):
                c.remove(x)
            s.forme = canon(c, sans)
        else:
            s.forme = ""
        s.forme = "" if s.forme in ("<pPr ></>",) else s.forme
        s._lire(e, media)
        s.texte = "".join(c for c, _ in s.chars)

    def _lire(s, e, media):
        for x in e:
            if x.tag == q("w:r"):
                r = canon(x.find(q("w:rPr")), s.sans)
                r = "" if r == "<rPr ></>" else r
                for y in x:
                    if y.tag == q("w:t"):
                        s.chars += [(c, r) for c in y.text or ""]
                    elif y.tag == q("w:tab"):
                        s.chars.append(("\t", r))
                    elif y.tag == q("w:br"):
                        s.chars.append(("\n", r)) if y.get(q("w:type")) in (None, "textWrapping") else s.objets.append("saut " + y.get(q("w:type")))
                    elif y.tag == q("w:instrText"):
                        s.objets.append("champ " + (y.text or "").strip())
                    elif y.tag == q("w:drawing") or y.tag.endswith("AlternateContent"):
                        s._dessin(y, media)
                    elif y.tag in (q("w:footnoteReference"), q("w:endnoteReference")):
                        s.objets.append("note")
            elif isinstance(x.tag, str) and x.tag in (q("w:hyperlink"), q("w:ins"), q("w:smartTag"), q("w:fldSimple"), q("w:sdtContent")):
                s._lire(x, media)
            elif x.tag == q("w:sdt"):
                s.objets.append("contrôle")
                s._lire(x, media)

    def _dessin(s, y, media):
        ex = y.find(".//" + q("wp:extent"))
        pos = [z.text for z in y.iter(q("wp:posOffset"))]
        bl = y.find(".//" + q("a:blip"))
        lien = next((v for k, v in (bl.attrib.items() if bl is not None else ()) if k.endswith("embed")), "")
        s.objets.append(f"dessin {ex.get('cx') if ex is not None else '?'}×{ex.get('cy') if ex is not None else '?'} à {pos} {media.get(lien, '')}")
        z = next(iter(y.iter(q("w:txbxContent"))), None)
        if z is not None:
            s.zones.append(z)


class Doc:
    def __init__(s, chemin, sans=frozenset()):
        z = zipfile.ZipFile(chemin)
        s.noms = set(z.namelist())
        s.sans = sans
        rel = etree.fromstring(z.read("word/_rels/document.xml.rels"))
        s.media = {}
        for r in rel:
            t = r.get("Target")
            n = t.lstrip("/") if t.startswith("/") else "word/" + t
            if n in s.noms and "media" in n:
                s.media[r.get("Id")] = hashlib.md5(z.read(n)).hexdigest()[:8]
        s.corps = etree.fromstring(z.read("word/document.xml")).find(q("w:body"))
        s.sections = []
        s.sauts = 0
        s.parties = {}
        for n in s.noms:
            if re.fullmatch(r"word/(header|footer|numbering|styles|footnotes|endnotes)\d*\.xml", n) or ("/theme/" in n and sans is not COULEURS):
                s.parties[n] = canon(etree.fromstring(z.read(n)), sans)
        s.images = sorted(hashlib.md5(z.read(n)).hexdigest()[:8] for n in s.noms if "word/media/" in n)
        s.noeuds = s.lire(s.corps)
        s.sections = [p.sect for p in s.paras(s.noeuds) if p.sect] + [canon(x) for x in s.corps.findall(q("w:sectPr"))]

    def lire(s, e):
        n = []
        for x in e:
            if x.tag == q("w:p"):
                p = Para(x, s.sans, s.media)
                n.append(("p", p, p.texte))
                for z in p.zones:
                    n.append(("zone", s.lire(z), "zone"))
            elif x.tag == q("w:tbl"):
                rangs = []
                for tr in x.findall(q("w:tr")):
                    cases = [
                        (
                            canon(tc.find(q("w:tcPr")), s.sans),
                            s.lire(tc),
                            int(
                                (tc.find(f"{q('w:tcPr')}/{q('w:gridSpan')}").get(q("w:val"))) if tc.find(f"{q('w:tcPr')}/{q('w:gridSpan')}") is not None else 1
                            ),
                        )
                        for tc in tr.findall(q("w:tc"))
                    ]
                    rangs.append((canon(tr.find(q("w:trPr")), s.sans), cases))
                grille = [int(g.get(q("w:w")) or 0) for g in x.findall(f"{q('w:tblGrid')}/{q('w:gridCol')}")]
                t = (canon(x.find(q("w:tblPr")), s.sans), grille, rangs)
                n.append(("tbl", t, " / ".join(s.texte(c[1]) for r in rangs for c in r[1])))
            elif x.tag in (q("w:sdt"), q("w:sdtContent")):
                n += s.lire(x)
        return n

    def paras(s, noeuds):
        for g, x, _ in noeuds:
            if g == "p":
                yield x
            elif g == "zone":
                yield from s.paras(x)
            elif g == "tbl":
                for _, cases in x[2]:
                    for c in cases:
                        yield from s.paras(c[1])

    def texte(s, noeuds):
        return " ".join(p.texte for p in s.paras(noeuds)).strip()


def apparier(a, b, seuil=0.5):
    """Couples (i, j) dans l'ordre ; les égaux d'abord, les ressemblants ensuite."""
    c = []
    for sorte, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if sorte == "equal":
            c += zip(range(i1, i2), range(j1, j2), strict=False)
        elif sorte == "replace":
            if i2 - i1 == j2 - j1:
                c += [
                    (i1 + k, j1 + k)
                    for k in range(i2 - i1)
                    if (not a[i1 + k] and not b[j1 + k]) or SequenceMatcher(None, a[i1 + k], b[j1 + k], autojunk=False).ratio() >= 0.25
                ]
                continue
            notes = sorted(((SequenceMatcher(None, a[i], b[j], autojunk=False).ratio(), -i, -j) for i in range(i1, i2) for j in range(j1, j2)), reverse=True)
            pris = []
            for r, i, j in notes:
                i, j = -i, -j
                if r >= seuil and all((i - x) * (j - y) > 0 for x, y in pris):
                    pris.append((i, j))
            c += sorted(pris)
    return sorted(c)


def comparer(o: "Doc", c: "Doc", geste: str):
    """Rend (écarts, changés, ajoutés, retirés). Un écart : (sorte, où, quoi)."""
    ec, ch, aj, re_ = [], [], [], []
    formes = {(p.forme, r) for p in o.paras(o.noeuds) for _, r in p.chars} | {(p.forme, "") for p in o.paras(o.noeuds)}

    def para(a, b, ou):
        if a.forme != b.forme:
            ec.append(("forme du paragraphe", ou, f"« {b.texte[:50]} » : {a.forme[:160]} devient {b.forme[:160]}"))
        if a.objets != b.objets:
            ec.append(("image, saut ou champ", ou, f"« {b.texte[:40]} » : {a.objets} devient {b.objets}"))
        if a.texte == b.texte:
            d = [k for k, (x, y) in enumerate(zip(a.chars, b.chars, strict=False)) if x[1] != y[1]]
            if d:
                ec.append(("caractères", ou, f"« {b.texte[:50]} » : {a.chars[d[0]][1][:120]} devient {b.chars[d[0]][1][:120]}"))
            return
        ch.append((a.texte, b.texte))
        poses = {r for _, r in a.chars}
        for sorte, i1, _i2, j1, j2 in SequenceMatcher(None, a.texte, b.texte, autojunk=False).get_opcodes():
            faux = [k for k in range(j1, j2) if (b.chars[k][1] != a.chars[i1 + k - j1][1] if sorte == "equal" else a.chars and b.chars[k][1] not in poses)]
            if faux:
                ec.append(("caractères", ou, f"« {b.texte[:50]} » : « {''.join(b.chars[k][0] for k in faux)[:30]} » en {b.chars[faux[0]][1][:120]}"))
                break

    def voisins(b, j):
        """Un ajout dans une liste a la forme de la ligne d'avant ou d'après."""
        p = b[j][1]
        if b[j][0] != "p" or not p.texte or geste.startswith("offre"):
            return
        v = [b[k][1] for k in (j - 1, j + 1, j - 2, j + 2, j - 3) if 0 <= k < len(b) and b[k][0] == "p" and b[k][1].texte]
        if v and not any((p.forme, p.chars[0][1]) == (x.forme, x.chars[0][1]) for x in v):
            ec.append(
                (
                    "ajout mal habillé",
                    "corps",
                    f"« {p.texte[:50]} » : {p.forme[:90]} {p.chars[0][1][:60]}, sa voisine « {v[0].texte[:30]} » : {v[0].forme[:90]} {v[0].chars[0][1][:60]}",
                )
            )

    def neuf(noeuds, ou):
        for p in c.paras(noeuds):
            aj.append(p.texte)
            if p.texte and any((p.forme, r) not in formes for _, r in p.chars):
                ec.append(("ajout mal habillé", ou, f"« {p.texte[:50]} » : {p.forme[:100]} {p.chars[0][1][:120]}, forme absente du document"))

    def suite(a, b, ou):
        ca, cb = [f"{g}:{t}" for g, _, t in a], [f"{g}:{t}" for g, _, t in b]
        cp = [(i, j) for i, j in apparier(ca, cb) if a[i][0] == b[j][0]]
        for i, j in cp:
            g = a[i][0]
            if g == "p":
                para(a[i][1], b[j][1], ou)
            elif g == "zone":
                suite(a[i][1], b[j][1], ou + " zone")
            else:
                tableau(a[i][1], b[j][1], ou + f" tableau {i}")
        for i in set(range(len(a))) - {x for x, _ in cp}:
            t = [p.texte for p in o.paras([a[i]])]
            re_.extend(t)
            for p in o.paras([a[i]]):
                if p.objets:
                    ec.append(("image, saut ou champ", ou, f"{p.objets} disparu avec « {p.texte[:40]} »"))
        for j in set(range(len(b))) - {y for _, y in cp}:
            neuf([b[j]], ou)
            voisins(b, j)
        # L'ordre du reste : les couples croissants le garantissent, le contraire se voit en retiré plus ajouté.

    def tableau(a, b, ou):
        if a[0] != b[0]:
            ec.append(("tableau", ou, f"propriétés : {a[0][:140]} devient {b[0][:140]}"))
        if len(a[1]) == len(b[1]):
            if a[1] != b[1]:
                ec.append(("largeurs du tableau", ou, f"{a[1]} devient {b[1]}"))
        elif geste.startswith("colonne") and len(b[1]) == len(a[1]) + 1:
            if sum(b[1]) > max(sum(a[1]), 9900) * 1.03:
                ec.append(("tableau hors de la page", ou, f"{sum(a[1])} devient {sum(b[1])} vingtièmes de point"))
        else:
            ec.append(("tableau", ou, f"{len(a[1])} colonnes deviennent {len(b[1])}"))
        ta, tb = [[o.texte(x[1]) for x in r[1]] for r in a[2]], [[c.texte(x[1]) for x in r[1]] for r in b[2]]
        cp = apparier(["|".join(x) for x in ta], ["|".join(x) for x in tb], 0.45)
        pris = {y for _, y in cp}
        for i, j in cp:
            ra, rb = a[2][i], b[2][j]
            w = f"{ou} ligne {i + 1}"
            if ra[0] != rb[0]:
                ec.append(("ligne du tableau", w, f"{ra[0][:100]} devient {rb[0][:100]}"))
            xa, xb = ra[1], rb[1]
            if len(xb) == len(xa) + 1 and geste.startswith("colonne"):
                mod = xa[-1] if xa else None
                d = xb[-1]
                def strip(x):
                    return re.sub(r"<(?:tcW|gridSpan) [^>]*></>", "", x)
                if strip(d[0]) != strip(mod[0]):
                    ec.append(("colonne ajoutée mal habillée", w, f"{strip(mod[0])[:100]} et {strip(d[0])[:100]}"))
                neuf(d[1], w)
                xb = xb[:-1]
            elif len(xb) != len(xa):
                ec.append(("fusions", w, f"{len(xa)} cases deviennent {len(xb)}"))
            for k, (x, y) in enumerate(zip(xa, xb, strict=False)):
                sl = (lambda v: re.sub(r"<tcW [^>]*></>", "", v)) if geste.startswith("colonne") else (lambda v: v)
                if o.texte(x[1]) != c.texte(y[1]) and any(sl(y[0]) == sl(z_[0]) and o.texte(z_[1]) == c.texte(y[1]) for q_ in a[2] for z_ in q_[1]):
                    pass  # La couleur suit le mot : « Réserve » en jaune partout.
                elif sl(x[0]) != sl(y[0]) and not (
                    geste.startswith("colonne") and re.sub(r"<gridSpan [^>]*></>", "", sl(x[0])) == re.sub(r"<gridSpan [^>]*></>", "", sl(y[0]))
                ):
                    ec.append(("case du tableau", f"{w} case {k + 1}", f"{x[0][:120]} devient {y[0][:120]}"))
                suite(x[1], y[1], f"{w} case {k + 1}")
        for i in set(range(len(a[2]))) - {x for x, _ in cp}:
            re_.extend(p.texte for x in a[2][i][1] for p in o.paras(x[1]))
        for j in sorted(set(range(len(b[2]))) - pris):
            rg = b[2][j]
            w = f"{ou} ligne ajoutée {j + 1}"
            v = [b[2][k] for k in (j - 1, j + 1) if 0 <= k < len(b[2]) and k in pris and len(b[2][k][1]) == len(rg[1])]
            if not v:
                ec.append(("ligne ajoutée", w, "aucune voisine du même nombre de cases"))
            for k, x in enumerate(rg[1]):
                def sans(z):
                    return re.sub(r"<vMerge[^>]*></>", "", z)
                meme_mot = {
                    sans(z_[0]) for q_ in b[2] if q_ is not rg for z_ in q_[1] if c.texte(z_[1]) == c.texte(x[1])
                }  # « Bon » en vert suit le mot, pas la ligne du dessus.
                if (
                    v
                    and sans(x[0]) not in meme_mot
                    and not any(re.sub(r"<vMerge[^>]*></>", "", x[0]) == re.sub(r"<vMerge[^>]*></>", "", y[1][k][0]) for y in v)
                ):
                    ec.append(("ligne ajoutée mal habillée", f"{w} case {k + 1}", f"{x[0][:110]} au lieu de {v[0][1][k][0][:110]}"))
                ps, vs = list(c.paras(x[1])), [list(c.paras(y[1][k][1])) for y in v]
                aj.extend(p.texte for p in ps)
                if (
                    ps
                    and ps[0].texte
                    and vs
                    and all(z and z[0].texte for z in vs)
                    and not any((ps[0].forme, ps[0].chars[0][1]) == (z[0].forme, z[0].chars[0][1]) for z in vs)
                ):
                    ec.append(
                        (
                            "ligne ajoutée mal habillée",
                            f"{w} case {k + 1}",
                            f"« {ps[0].texte[:30]} » {ps[0].forme[:80]} {ps[0].chars[0][1][:80]} au lieu de {vs[0][0].forme[:80]} {vs[0][0].chars[0][1][:80]}",
                        )
                    )

    suite(o.noeuds, c.noeuds, "corps")
    retiree = (
        geste.startswith("retirer") and len(c.sections) == len(o.sections) - 1 and all(x in o.sections for x in c.sections)
    )  # Une page partie avec ce qu'elle contenait.
    if o.sections != c.sections and not retiree:
        ec.append(
            (
                "page",
                "sections",
                f"{len(o.sections)} deviennent {len(c.sections)}"
                if len(o.sections) != len(c.sections)
                else next(f"{x[:200]} devient {y[:200]}" for x, y in zip(o.sections, c.sections, strict=False) if x != y),
            )
        )
    for n, x in o.parties.items():
        if n not in c.parties:
            ec.append(("en-tête, pied ou styles", n, "disparu"))
        elif c.parties[n] != x:
            ec.append(("en-tête, pied ou styles", n, "modifié"))
    if o.images != c.images:
        ec.append(("image", "fichiers", f"{o.images} devient {c.images}"))
    return ec, ch, aj, re_


def tailles(chemin):
    """Taille réelle de chaque passage, en points, styles compris."""
    from docx import Document

    d = Document(str(chemin))
    defaut = d.styles.element.find(f"{q('w:docDefaults')}/{q('w:rPrDefault')}/{q('w:rPr')}/{q('w:sz')}")
    defaut = int(defaut.get(q("w:val"))) / 2 if defaut is not None else 10

    def style(s):
        while s is not None:
            if s.font.size:
                return s.font.size.pt
            s = s.base_style

    r = []
    from docx.text.paragraph import Paragraph

    for e in d.element.body.iter(q("w:p")):
        p = Paragraph(e, d._body)
        for x in p.runs:
            if x.text.strip():
                r.append((x.text.strip(), x.font.size.pt if x.font.size else style(x.style) or style(p.style) or defaut))
    return r
