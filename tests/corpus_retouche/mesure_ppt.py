"""Ce qui a bougé entre une présentation et sa copie : textes, places, tailles, formes, images, tableaux, notes."""

import hashlib
from difflib import SequenceMatcher

from pptx import Presentation

CM = 360000


def _couleur(f):
    try:
        return str(f.fore_color.rgb) if f.type == 1 else str(f.type)
    except Exception:
        return "?"


class Forme:
    def __init__(s, f, dx=0, dy=0, ex=1, ey=1, groupe=""):
        s.nom, s.genre = f.name, str(getattr(f, "shape_type", ""))
        try:
            s.modele = str(f.auto_shape_type)
        except Exception:
            s.modele = ""
        s.x, s.y, s.l, s.h = [(v or 0) / CM for v in (f.left, f.top, f.width, f.height)]
        s.x, s.y, s.l, s.h = dx + s.x * ex, dy + s.y * ey, s.l * ex, s.h * ey
        s.rot = getattr(f, "rotation", 0) or 0
        s.groupe = groupe
        s.fond = _couleur(f.fill) if hasattr(f, "fill") else ""
        s.paras = []
        s.image = ""
        s.tableau = None
        s.graph = None
        if f.has_text_frame:
            s.paras = [
                (
                    "".join(r.text for r in p.runs) or p.text,
                    [(r.text, r.font.size.pt if r.font.size else None, r.font.bold, r.font.name, _encre(r)) for r in p.runs],
                    p.level,
                    str(p.alignment),
                )
                for p in f.text_frame.paragraphs
            ]
        s.coupe = (f.crop_left + f.crop_right, f.crop_top + f.crop_bottom) if s.genre.startswith("PICTURE") else (0, 0)  # Recadrée n'est pas déformée.
        if s.genre.startswith("PICTURE"):
            s.image = hashlib.md5(f.image.blob).hexdigest()[:8]
        if getattr(f, "has_table", False) and f.has_table:
            t = f.table
            s.tableau = (
                [round(c.width / CM, 2) for c in t.columns],
                [round(r.height / CM, 2) for r in t.rows],
                [
                    [
                        (
                            c.text,
                            c.is_merge_origin,
                            c.is_spanned,
                            c.text_frame.paragraphs[0].runs[0].font.size.pt
                            if c.text_frame.paragraphs[0].runs and c.text_frame.paragraphs[0].runs[0].font.size
                            else None,
                        )
                        for c in r.cells
                    ]
                    for r in t.rows
                ],
            )
        if getattr(f, "has_chart", False) and f.has_chart:
            s.graph = [(list(p.categories), [(q.name, list(q.values)) for q in p.series]) for p in f.chart.plots]

    @property
    def texte(s):
        return "\n".join(p[0] for p in s.paras).strip()

    def cadre(s):
        return (round(s.x, 2), round(s.y, 2), round(s.l, 2), round(s.h, 2))


def _encre(r):
    try:
        return str(r.font.color.rgb) if r.font.color and r.font.color.type == 1 else None
    except Exception:
        return None


def lire(chemin):
    p = Presentation(str(chemin))
    d = []

    def suite(formes, dx=0, dy=0, ex=1, ey=1, g=""):
        for f in formes:
            if str(f.shape_type).startswith("GROUP"):
                x = f._element.grpSpPr.xfrm
                o, e, co, ce = x.off, x.ext, x.chOff, x.chExt
                kx, ky = (e.cx / ce.cx if ce is not None and ce.cx else 1), (e.cy / ce.cy if ce is not None and ce.cy else 1)
                yield from suite(
                    f.shapes,
                    dx + (o.x - (co.x if co is not None else 0) * kx) / CM * ex,
                    dy + (o.y - (co.y if co is not None else 0) * ky) / CM * ey,
                    ex * kx,
                    ey * ky,
                    g + "/" + f.name,
                )
            else:
                yield Forme(f, dx, dy, ex, ey, g)

    for s in p.slides:
        d.append((s.slide_layout.name, list(suite(s.shapes)), s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""))
    return (p.slide_width / CM, p.slide_height / CM), d


def haut_du_texte(f):
    """La hauteur que prend le texte, en cm, à une demi-largeur de corps par signe (Calibri)."""
    h = 0
    for p in f.paras:
        if not p[0].strip():
            continue
        c = max((r[1] or 18 for r in p[1]), default=18)
        h += max(1, -(-len(p[0]) * c * 0.5 / 28.35 // max(f.l - 0.5, 0.5))) * c * 1.2 / 28.35
    return h


def recouvre(a, b, marge=0.15):
    """Les textes se touchent, pas leurs cadres : un cadre est souvent plus grand que ce qu'il dit."""

    def z(f):
        h = min(haut_du_texte(f), 99)
        return (f.y + (f.h - h) / 2 if f.genre.startswith("AUTO_SHAPE") else f.y + 0.13), h

    (ya, ha), (yb, hb) = z(a), z(b)
    return min(a.x + a.l, b.x + b.l) - max(a.x, b.x) > marge and min(ya + ha, yb + hb) - max(ya, yb) > marge


def comparer(o, c, geste, rang_offre=None, quoi=frozenset()):
    """`quoi` : « couleur » ou « taille », ce que la demande autorise à changer. Rend (écarts, changés, ajoutés, retirés)."""
    ec, ch, aj, re_ = [], [], [], []
    (L, H), da = lire(o)
    (L2, H2), db = lire(c)
    if (L, H) != (L2, H2):
        ec.append(("format", "", f"{L}×{H} devient {L2}×{H2}"))
    ta, tb = (
        ["\n".join(f.texte for f in d[1]) + "|" + "".join(f.image for f in d[1]) for d in da],
        ["\n".join(f.texte for f in d[1]) + "|" + "".join(f.image for f in d[1]) for d in db],
    )
    from tests.corpus_retouche.mesure_word import apparier

    cp = apparier(ta, tb, 0.3)
    for i in sorted(set(range(len(da))) - {x for x, _ in cp}):
        re_.append(f"diapositive {i + 1} : " + ta[i][:80])
    for j in sorted(set(range(len(db))) - {y for _, y in cp}):
        aj.append(f"diapositive {j + 1} : " + tb[j][:80])
        ec += [("diapositive en plus", f"diapositive {j + 1}", tb[j][:100])]
    for i, j in cp:
        (ma, fa, na), (mb, fb, nb) = da[i], db[j]
        w = f"diapositive {i + 1}"
        if ma != mb:
            ec.append(("modèle de diapositive", w, f"{ma} devient {mb}"))
        if na != nb:
            ec.append(("notes", w, f"{na[:50]!r} devient {nb[:50]!r}"))
        offre = rang_offre == i + 1 and geste.startswith(("offre", "retirer"))
        libres = list(range(len(fb)))
        paires = []

        def note(f, g):
            s = SequenceMatcher(None, f.texte, g.texte, autojunk=False).ratio() if f.texte or g.texte else 1
            return (
                (f.genre == g.genre and f.modele == g.modele) * 4
                + 3 * s
                + (f.nom == g.nom) * 1.5
                + (f.cadre() == g.cadre()) * 2
                + (f.image == g.image)
                + (f.groupe == g.groupe) * 0.5
                - (abs(f.x - g.x) + abs(f.y - g.y)) / 60
            )

        # La même forme : d'abord celle qui dit exactement la même chose, puis la plus ressemblante.
        reste = list(range(len(fa)))
        for k in list(reste):
            memes = [m for m in libres if fa[k].texte and fb[m].texte == fa[k].texte and fb[m].genre == fa[k].genre]
            if memes:
                m = max(memes, key=lambda m: note(fa[k], fb[m]))
                libres.remove(m)
                reste.remove(k)
                paires.append((k, m))
        for k in reste:
            m = max(libres, key=lambda m: note(fa[k], fb[m]), default=None)
            if m is None or note(fa[k], fb[m]) < 6.2 or (fa[k].texte and SequenceMatcher(None, fa[k].texte, fb[m].texte, autojunk=False).ratio() < 0.34):
                paires.append((k, None))
                continue
            libres.remove(m)
            paires.append((k, m))
        for k, m in paires:
            f = fa[k]
            if m is None:
                re_.append(f.texte or f.nom)
                if not offre or not geste.startswith("retirer"):
                    ec.append(("forme disparue", w, f"{f.nom} « {f.texte[:40]} »"))
                continue
            g = fb[m]
            if f.cadre() != g.cadre():
                if not offre:
                    ec.append(("place ou taille", w, f"{f.nom} « {f.texte[:30]} » : {f.cadre()} devient {g.cadre()}"))
                elif (
                    f.l
                    and f.h
                    and g.h
                    and "TABLE" not in f.genre
                    and not f.texte.strip()
                    and abs((g.l / (1 - g.coupe[0]) / (g.h / (1 - g.coupe[1]))) / (f.l / (1 - f.coupe[0]) / (f.h / (1 - f.coupe[1]))) - 1)
                    > (0.06 if "OVAL" in f.modele or "CROSS" in f.modele or f.image else 0.35)
                    and ("OVAL" in f.modele or "TRAPEZOID" in f.modele or "CROSS" in f.modele or "CHEVRON" in f.modele or f.image or "Manche" in f.nom)
                ):
                    ec.append(("dessin déformé", w, f"{f.nom} : {f.l:.1f}×{f.h:.1f} devient {g.l:.1f}×{g.h:.1f}"))
                elif "OVAL" in f.modele and abs(f.l / f.h - 1) < 0.02 and abs(g.l / g.h - 1) > 0.06:
                    ec.append(("dessin déformé", w, f"{f.nom}, rond : {g.l:.1f}×{g.h:.1f}"))
            if g.texte and f.genre.startswith("TEXT_BOX") and haut_du_texte(g) > g.h + 0.4 and haut_du_texte(f) <= f.h + 0.4:
                ec.append(("texte qui déborde", w, f"« {g.texte[:60]!r} » : {haut_du_texte(g):.1f} cm de texte dans {g.h:.1f}"))
            if f.fond != g.fond and "couleur" not in quoi:
                ec.append(("couleur", w, f"{f.nom} : {f.fond} devient {g.fond}"))
            if f.rot != g.rot:
                ec.append(("rotation", w, f.nom))
            if f.image != g.image:
                ec.append(("image", w, f.nom))
            if f.graph != g.graph:
                ec.append(("graphique", w, f"{f.graph} devient {g.graph}"))
            if f.tableau and g.tableau:
                if len(f.tableau[1]) == len(g.tableau[1]) and f.tableau[:2] != g.tableau[:2]:
                    ec.append(("tableau", w, f"{f.tableau[:2]} devient {g.tableau[:2]}"))
                if geste.startswith("ligne") and len(g.tableau[1]) == len(f.tableau[1]) + 1:
                    if g.y + sum(g.tableau[1]) > H:
                        ec.append(("tableau hors de la page", w, f"{g.y + sum(g.tableau[1]):.1f} cm sur {H}"))
                    bas = f.y + sum(f.tableau[1])
                    neuf = g.y + sum(g.tableau[1])
                    for z in fb:
                        if z is not g and z.y >= bas - 0.1 and z.y < neuf - 0.2 and min(z.x + z.l, g.x + g.l) - max(z.x, g.x) > 0.3:
                            ec.append(("recouvrement", w, f"le tableau descend à {neuf:.1f} cm, sur « {z.texte[:40]} » posé à {z.y:.1f}"))
                ca, cb = [x[0] for r in f.tableau[2] for x in r], [x[0] for r in g.tableau[2] for x in r]
                if len(ca) == len(cb):
                    ch.extend((x, y) for x, y in zip(ca, cb, strict=False) if x != y)
                else:
                    aj.extend(x for x in cb if x not in ca)
                sa, sb = {x[3] for r in f.tableau[2] for x in r if x[0]}, {x[3] for r in g.tableau[2] for x in r if x[0]}
                if not sb <= sa and "taille" not in quoi:
                    ec.append(("caractères", w, f"tailles du tableau {sa} deviennent {sb}"))
                continue
            pa, pb = [p[0] for p in f.paras], [p[0] for p in g.paras]
            for u, v in apparier(pa, pb, 0.3) if pa != pb else [(z, z) for z in range(len(pa))]:
                p, r = f.paras[u], g.paras[v]
                if p[0] != r[0]:
                    ch.append((p[0], r[0]))
                ha, hb = {x[1:] for x in p[1] if x[0].strip()}, {x[1:] for x in r[1] if x[0].strip()}
                def garde(x):
                    return tuple(y for z, y in enumerate(x) if not (z == 0 and "taille" in quoi) and not (z == 3 and "couleur" in quoi))
                if not {garde(x) for x in hb} <= {garde(x) for x in ha}:
                    if offre and {x[1:] for x in hb} <= {x[1:] for x in ha}:
                        mini = min((x[0] or 18) for x in hb) / max((x[0] or 18) for x in ha)
                        if mini < 0.6:
                            ec.append(("caractères", w, f"« {r[0][:40]} » réduit à {mini:.0%}"))
                    else:
                        ec.append(("caractères", w, f"« {r[0][:40]} » : {ha} devient {hb}"))
                if p[2:] != r[2:]:
                    ec.append(("forme du paragraphe", w, f"« {r[0][:40]} » : {p[2:]} devient {r[2:]}"))
            seuls = [x for z, x in enumerate(pb) if z not in {v for _, v in apparier(pa, pb, 0.3)}] if pa != pb else []
            aj.extend(seuls)
            re_.extend([x for z, x in enumerate(pa) if z not in {u for u, _ in apparier(pa, pb, 0.3)}] if pa != pb else [])
        for m in libres:
            aj.append(fb[m].texte or fb[m].nom)
            if not offre:
                ec.append(("forme en plus", w, f"{fb[m].nom} « {fb[m].texte[:40]} »"))
        for g in fb:
            if g.x < -0.05 or g.y < -0.05 or g.x + g.l > L + 0.05 or g.y + g.h > H + 0.05:
                a = next((f for f in fa if f.nom == g.nom), None)
                if a is None or a.cadre() != g.cadre():
                    ec.append(("hors de la page", w, f"{g.nom} « {g.texte[:30]} » {g.cadre()}"))
        def textes(fs):
            return [(x, y) for z, x in enumerate(fs) for y in fs[z + 1 :] if x.texte and y.texte and recouvre(x, y)]
        avant = {frozenset((x.texte, y.texte)) for x, y in textes(fa)}
        for x, y in textes(fb):
            if frozenset((x.texte, y.texte)) not in avant and (offre or x.cadre() not in {f.cadre() for f in fa} or y.cadre() not in {f.cadre() for f in fa}):
                ec.append(("recouvrement", w, f"« {x.texte[:30]} » et « {y.texte[:30]} »"))
        if offre and geste.startswith("offre"):
            [sum(f.genre == g.genre and f.modele == g.modele for g in fb) for f in fa]
            compte = {}
            for f in fa:
                compte[(f.genre, f.modele, f.image != "")] = compte.get((f.genre, f.modele, f.image != ""), 0) + 1
            for g in fb:
                compte[(g.genre, g.modele, g.image != "")] = compte.get((g.genre, g.modele, g.image != ""), 0) - 1
            # Tout ce qui se répète autant de fois qu'il y a d'offres doit gagner un exemplaire.
            for (genre, modele, im), n in compte.items():
                avant_n = sum((f.genre, f.modele, f.image != "") == (genre, modele, im) for f in fa)
                if avant_n >= 3 and n > -1:
                    ec.append(("dessin manquant", w, f"{genre} {modele} : {avant_n} avant, {avant_n - n} après"))
    return ec, ch, aj, re_
