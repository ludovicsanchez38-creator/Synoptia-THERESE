# ruff: noqa: B023
"""Ce qui a bougé entre un classeur et sa copie. Les valeurs sont recalculées par LibreOffice, pas par l'application."""

import re
from difflib import SequenceMatcher

from openpyxl import load_workbook
from openpyxl.utils import column_index_from_string as I
from openpyxl.utils import get_column_letter as L
from openpyxl.utils import range_boundaries

#: Deux listes côte à côte : une ligne ajoutée à l'une ne déplace pas l'autre.
ZONES = {"X04": [(1, 5), (7, 10)], "X08": [(1, 6), (8, 9)], "T05": [(1, 5), (7, 8)]}
REF = re.compile(r"(?<![A-Za-zÀ-ÿ_.'!])((?:'[^']+'|[A-Za-zÀ-ÿ_][\wÀ-ÿ.]*)!)?(\$?)([A-Z]{1,3})(\$?)(\d+)(?::(\$?)([A-Z]{1,3})(\$?)(\d+))?(?![\w(])")


def dedans(ws, c):
    """Une case couverte par une fusion : ses bords ne se voient pas."""
    return any(
        m.min_row <= c.row <= m.max_row and m.min_col <= c.column <= m.max_col and (c.row, c.column) != (m.min_row, m.min_col) for m in ws.merged_cells.ranges
    )


def constante(c):
    return None if isinstance(c.value, str) and c.value.startswith("=") else c.value


def habit(c):
    return (
        c.font.b,
        c.font.i,
        c.font.sz,
        c.font.name,
        c.font.color.rgb if c.font.color and c.font.color.type == "rgb" else None,
        c.fill.fill_type,
        c.fill.fgColor.rgb if c.fill.fill_type else None,
        c.border.left.style,
        c.border.right.style,
        c.border.top.style,
        c.border.bottom.style,
        c.number_format,
        c.alignment.horizontal,
        c.alignment.wrap_text,
    )


def rangs(ws, a, b, colonnes):
    return [tuple(str(constante(ws.cell(r, c))) if ws.cell(r, c).value is not None else "" for c in colonnes) for r in range(a, b + 1)]


def carte(ka, kb, seuil=0.45):
    """Quel rang de l'original est devenu quel rang de la copie."""
    m, pris = {}, set()
    for sorte, i1, i2, j1, j2 in SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if sorte == "equal":
            m.update({i + 1: j1 + i - i1 + 1 for i in range(i1, i2)})
        elif sorte == "replace":
            n = sorted(
                (
                    (sum(x == y != "" for x, y in zip(ka[i], kb[j], strict=False)) + 0.5 * (ka[i][0] == kb[j][0] != "") + (0.1 if i - i1 == j - j1 else 0), -i, -j)
                    for i in range(i1, i2)
                    for j in range(j1, j2)
                ),
                reverse=True,
            )
            for v, i, j in n:
                i, j = -i, -j
                if (
                    v > 0.05
                    and i + 1 not in m
                    and j not in pris
                    and all((i - x) * (j - y) > 0 for x, y in [(a - 1, b - 1) for a, b in m.items() if i1 <= a - 1 < i2])
                ):
                    m[i + 1] = j + 1
                    pris.add(j)
    return m


def comparer(o, c, geste, ident, calc_o=None, calc_c=None, attendu=None, permis_textes=frozenset(), sans_couleur=False):
    """Rend (écarts, changés, ajoutés, retirés)."""
    ec, ch, aj, re_ = [], [], [], []
    a, b = load_workbook(o), load_workbook(c)
    va = load_workbook(calc_o, data_only=True) if calc_o else None
    vb = load_workbook(calc_c, data_only=True) if calc_c else None
    if a.sheetnames != b.sheetnames:
        ec.append(("feuilles", "", f"{a.sheetnames} devient {b.sheetnames}"))
    cartes = {}
    for n in a.sheetnames:
        if n not in b.sheetnames:
            continue
        x, y = a[n], b[n]
        mc = {k: k for k in range(1, x.max_column + 1)}
        if y.max_column > x.max_column or geste.startswith("colonne"):
            r = range(1, x.max_row + 1)
            mc = carte(
                [tuple(str(constante(x.cell(i, k))) if x.cell(i, k).value is not None else "" for i in r) for k in range(1, x.max_column + 1)],
                [tuple(str(constante(y.cell(i, k))) if y.cell(i, k).value is not None else "" for i in r) for k in range(1, y.max_column + 1)],
            )
            for k in range(1, x.max_column + 1):
                mc.setdefault(k, mc.get(k - 1, 0) + 1)
        zones = ZONES.get(ident, [(1, x.max_column)]) if n == a.sheetnames[0] else [(1, x.max_column)]
        for z0, z1 in zones:
            cols = [k for k in range(z0, z1 + 1)]
            ka = rangs(x, 1, x.max_row, cols)
            kb = [tuple(str(constante(y.cell(r, mc[k]))) if y.cell(r, mc[k]).value is not None else "" for k in cols) for r in range(1, y.max_row + 1)]
            cartes[n, z0, z1] = (carte(ka, kb), mc)

    def ou(n, r, k):
        for (m, z0, z1), (mr, mc) in cartes.items():
            if m == n and (z0 <= k <= z1):
                return mr.get(r), mc.get(k)
        mr, mc = next(((mr, mc) for (m, *_), (mr, mc) in cartes.items() if m == n), ({}, {}))
        return mr.get(r, r), mc.get(k, k)

    def suivre(f, n):
        """La formule d'origine, ses cases et ses plages déplacées : rend les écritures acceptables."""

        def une(m, etendre):
            m_ = m.groups()
            feuille = (m_[0] or "").rstrip("!").strip("'") or n
            if feuille not in a.sheetnames:
                return m[0]
            r1, k1 = ou(feuille, int(m_[4]), I(m_[2]))
            if r1 is None and m_[8]:
                r1 = next(
                    (ou(feuille, z, I(m_[2]))[0] for z in range(int(m_[4]) + 1, int(m_[8]) + 1) if ou(feuille, z, I(m_[2]))[0]), None
                )  # La première ligne est partie : la plage commence à la suivante.
            if r1 is None or k1 is None:
                return "#REF!"
            s = f"{m_[0] or ''}{m_[1]}{L(k1)}{m_[3]}{r1}"
            if m_[8]:
                r2, k2 = ou(feuille, int(m_[8]), I(m_[6]))
                if r2 is None:
                    r2 = next((ou(feuille, z, I(m_[6]))[0] for z in range(int(m_[8]), int(m_[4]), -1) if ou(feuille, z, I(m_[6]))[0]), r1)
                if k2 is None:
                    k2 = k1
                s += f":{m_[5]}{L(k2 + etendre[1])}{m_[7]}{r2 + etendre[0]}"
            return s

        return {REF.sub(lambda m: une(m, e), f) for e in ((0, 0), (1, 0), (0, 1))}

    for (n, z0, z1), (mr, mc) in cartes.items():
        x, y = a[n], b[n]
        {(mr[r], mc[k]) for r in mr for k in range(z0, z1 + 1) if k in mc}
        for r in range(1, x.max_row + 1):
            if r not in mr:
                t = [x.cell(r, k).value for k in range(z0, z1 + 1) if x.cell(r, k).value is not None]
                if t:
                    re_.append(" | ".join(map(str, t)))
                continue
            for k in range(z0, z1 + 1):
                p, s = x.cell(r, k), y.cell(mr[r], mc[k])
                w = f"{n}!{p.coordinate}" + (f" (devenue {s.coordinate})" if p.coordinate != s.coordinate else "")
                fa, fb = isinstance(p.value, str) and p.value.startswith("="), isinstance(s.value, str) and s.value.startswith("=")
                if fa and not fb:
                    ec.append(("formule perdue", w, f"{p.value} devient {s.value!r}"))
                elif fa:
                    if s.value.replace(" ", "") not in {f.replace(" ", "") for f in suivre(p.value, n)}:
                        ec.append(("formule réécrite", w, f"{p.value} devient {s.value}"))
                elif p.value != s.value:
                    ch.append((f"{p.value}", f"{s.value}"))
                if habit(p) != habit(s) and not dedans(x, p) and (p.value is not None or s.value is not None or p.fill.fill_type or p.border.left.style):
                    d = [(u, v) for u, v in zip(habit(p), habit(s), strict=False) if u != v]
                    ec.append(("habillage", w, " ; ".join(f"{u} devient {v}" for u, v in d[:3])))
        if (z0, z1) == next((k[1:] for k in cartes if k[0] == n)):  # Ce qui est à la feuille, une fois.
            for k in range(1, x.max_column + 1):
                la, lb = x.column_dimensions[L(k)], y.column_dimensions[L(mc.get(k, k))]
                if (
                    x.column_dimensions.get(L(k))
                    and abs((la.width or 0) - (lb.width or 0)) > 0.6
                    and not (geste.startswith("ligne") and la.width < lb.width < la.width + 8)
                    and not (la.min and la.min < k)
                ):
                    ec.append(("largeur de colonne", f"{n}!{L(k)}", f"{la.width} devient {lb.width}"))
                if la.hidden != lb.hidden:
                    ec.append(("colonne masquée", f"{n}!{L(k)}", f"{la.hidden} devient {lb.hidden}"))
            for r, d in x.row_dimensions.items():
                if d.height and r in mr and abs((y.row_dimensions[mr[r]].height or 0) - d.height) > 0.5:
                    ec.append(("hauteur de ligne", f"{n}!{r}", f"{d.height} devient {y.row_dimensions[mr[r]].height}"))

        def plage(p):
            c1, r1, c2, r2 = range_boundaries(p)
            f1, f2 = ou(n, r1, c1), ou(n, r2, c2)
            return None if None in f1 else (f1[1], f1[0], f2[1] or f1[1] + c2 - c1, f2[0] or f1[0] + r2 - r1)

        if (z0, z1) != next((k[1:] for k in cartes if k[0] == n)):
            continue
        fus = {range_boundaries(str(m)) for m in y.merged_cells.ranges}
        for m in x.merged_cells.ranges:
            p = plage(str(m))
            if p is None:
                continue
            if p not in fus and not any(f[0] == p[0] and f[1] == p[1] and f[2] - p[2] in (0, 1) and f[3] - p[3] in (0, 1) for f in fus):
                ec.append(("fusion", f"{n}!{m}", f"attendue en {L(p[0])}{p[1]}:{L(p[2])}{p[3]}, trouvées {sorted(map(str, y.merged_cells.ranges))[:12]}"))
        neuves = len(fus) - len(x.merged_cells.ranges)
        if neuves > 1:
            ec.append(("fusion", n, f"{neuves} fusions de plus"))
        for nom, g in (
            ("volets", lambda w: w.freeze_panes),
            ("orientation", lambda w: w.page_setup.orientation),
            ("bas de page", lambda w: w.oddFooter.center.text),
            ("titres imprimés", lambda w: w.print_title_rows),
            ("images", lambda w: [(i.width, i.height) for i in w._images]),
            ("graphiques", lambda w: len(w._charts)),
            ("visibilité", lambda w: w.sheet_state),
        ):
            if g(x) != g(y):
                ec.append((nom, n, f"{g(x)} devient {g(y)}"))
        for ca, cb in zip(x._charts, y._charts, strict=False):
            for sa, sb in zip(ca.series, cb.series, strict=False):
                for quoi in ("val", "cat"):
                    ra, rb = (getattr(getattr(s, quoi), "numRef", None) or getattr(getattr(s, quoi), "strRef", None) for s in (sa, sb))
                    if (
                        ra is not None
                        and rb is not None
                        and rb.f.replace("'", "").replace("$", "") not in {f.replace("'", "").replace("$", "") for f in suivre(ra.f, n)}
                    ):
                        ec.append(("graphique", n, f"{ra.f} devient {rb.f}"))

        def zones(w, quoi):
            return sorted(
                (str(z.sqref), str([getattr(t, "formula", None) for t in z.rules]) if quoi == "cf" else str(z.formula1))
                for z in (w.conditional_formatting if quoi == "cf" else w.data_validations.dataValidation)
            )

        for quoi, dit in (("cf", "couleur d’alerte"), ("dv", "liste de choix")):
            za, zb = zones(x, quoi), zones(y, quoi)
            if len(za) != len(zb):
                ec.append((dit, n, f"{za} devient {zb}"))
                continue
            for (sa, _), (sb, _) in zip(za, zb, strict=False):
                for p1, p2 in zip(sa.split(), sb.split(), strict=False):
                    p, f = plage(p1), range_boundaries(p2)
                    if p and (f[:2] != p[:2] or f[2] - p[2] not in (0, 1) or f[3] - p[3] not in (0, 1)):
                        ec.append((dit, n, f"{sa} devient {sb}"))
                        break
        if (x.auto_filter.ref or "") != (y.auto_filter.ref or ""):
            p, f = plage(x.auto_filter.ref) if x.auto_filter.ref else None, range_boundaries(y.auto_filter.ref) if y.auto_filter.ref else None
            if not p or not f or f[:2] != p[:2] or f[3] - p[3] not in (0, 1):
                ec.append(("filtre", n, f"{x.auto_filter.ref} devient {y.auto_filter.ref}"))
        for t in x.tables:
            d = x.tables[t]
            if t not in y.tables:
                ec.append(("tableau Excel", n, f"{t} disparu"))
                continue
            p, f = plage(d.ref), range_boundaries(y.tables[t].ref)
            if f[:2] != p[:2] or f[2] - p[2] not in (0, 1) or f[3] - p[3] not in (0, 1):
                ec.append(("tableau Excel", n, f"{d.ref} devient {y.tables[t].ref}"))
        if x.print_area:
            pa, pb = x.print_area.split("!")[-1].replace("$", ""), (y.print_area or "").split("!")[-1].replace("$", "")
            p = plage(pa)
            if not pb or range_boundaries(pb)[2] < p[2] or range_boundaries(pb)[3] < p[3]:
                ec.append(("zone d’impression", n, f"{pa} devient {pb}"))
        for r in x.iter_rows():
            for k in r:
                if k.comment or k.hyperlink:
                    p = ou(n, k.row, k.column)
                    s = y.cell(*p) if None not in p else None
                    if s is not None and (bool(k.comment) != bool(s.comment) or bool(k.hyperlink) != bool(s.hyperlink)):
                        ec.append(("commentaire ou lien", f"{n}!{k.coordinate}", "perdu"))
        # Les lignes et colonnes neuves.
        for (m, q0, q1), (mr2, mc2) in cartes.items():
            if m != n:
                continue
            occ = set(mr2.values())
            cocc = set(mc2.values())
            for r in range(1, y.max_row + 1):
                t = [y.cell(r, k) for k in range(mc2.get(q0, q0), mc2.get(q1, q1) + 1)]
                if r not in occ and any(k.value is not None for k in t):
                    aj.append(" | ".join(str(k.value) for k in t if k.value is not None))
                    v = [z for z in (r - 1, r + 1) if z in occ]
                    for k in t:
                        if k.value is not None and v and not any(habit(k) == habit(y.cell(z, k.column)) for z in v):
                            ec.append(
                                (
                                    "ligne ajoutée mal habillée",
                                    f"{n}!{k.coordinate}",
                                    f"{k.value!r} : "
                                    + " ; ".join(f"{q_} au lieu de {p_}" for p_, q_ in zip(habit(y.cell(v[0], k.column)), habit(k), strict=False) if p_ != q_)[:160],
                                )
                            )
            if (q0, q1) == next((k[1:] for k in cartes if k[0] == n)):
                for k in range(1, y.max_column + 1):
                    if k not in cocc:
                        for r in occ:
                            s = y.cell(r, k)
                            if s.value is not None:
                                aj.append(str(s.value))
                            v = y.cell(r, k - 1)
                            if s.value is not None and (s.fill.fgColor.rgb if s.fill.fill_type else None, s.font.b, s.border.left.style) != (
                                v.fill.fgColor.rgb if v.fill.fill_type else None,
                                v.font.b,
                                v.border.left.style,
                            ):
                                ec.append(("colonne ajoutée mal habillée", f"{n}!{s.coordinate}", f"{s.value!r}"))
    noms_a, noms_b = {k: v.attr_text for k, v in a.defined_names.items()}, {k: v.attr_text for k, v in b.defined_names.items()}
    for k, v in noms_a.items():
        if noms_b.get(k, "").replace("'", "") not in {f.replace("'", "") for f in suivre(v, a.sheetnames[0])}:
            ec.append(("nom défini", k, f"{v} devient {noms_b.get(k)}"))
    if vb:
        ec += valeurs(vb, attendu or {}, va, cartes)
    return ec, ch, aj, re_


def valeurs(vb, attendu, va=None, cartes=None):
    """Les résultats recalculés de la copie : ceux que la demande change, comparés au calcul fait à la main ; aucune erreur."""
    ec = []

    def nombre(v):
        from datetime import datetime, time, timedelta

        if isinstance(v, timedelta):
            return v.total_seconds() / 86400
        if isinstance(v, datetime):
            return (v - datetime(1899, 12, 30)).total_seconds() / 86400
        if isinstance(v, time):
            return (v.hour * 3600 + v.minute * 60 + v.second) / 86400
        return v

    for ws in vb:
        for r in ws.iter_rows():
            for k in r:
                if isinstance(k.value, str) and k.value.startswith("#"):
                    ec.append(("erreur de calcul", f"{ws.title}!{k.coordinate}", k.value))
    for n, lignes in attendu.items():
        if n not in vb.sheetnames:
            ec.append(("résultat", n, "feuille absente"))
            continue
        ws = vb[n]
        titres = {}
        for r in ws.iter_rows():
            for k in r:
                if isinstance(k.value, str):
                    titres.setdefault(k.value.strip(), []).append(k)
        for nom, cols in lignes.items():
            for col, veut in cols.items():
                nom, _, fois = nom.partition("#")
                t, _, rang = col.partition("#")
                tete = titres.get(t, [])
                tete = tete[int(rang or 1) - 1 :]
                ligne = [k for k in titres.get(nom, []) if tete and k.row > tete[0].row]
                if not tete or not ligne:
                    ec.append(("résultat", n, f"« {nom} » ou « {t} » introuvable"))
                    continue
                gauche = [k for k in ligne if k.column <= tete[0].column]
                k = sorted(gauche or ligne, key=lambda z: (z.row, -z.column))[int(fois) - 1] if fois else max(gauche or ligne, key=lambda z: z.column)
                v = nombre(ws.cell(k.row, tete[0].column).value)
                if not isinstance(v, (int, float)) or abs(v - veut) > max(0.011, abs(veut) * 2e-4):
                    ec.append(("résultat faux", f"{n}, {nom}, {col}", f"{v!r} au lieu de {veut:g}"))
    return ec
