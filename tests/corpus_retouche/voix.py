"""Le texte que le modèle renverrait : la lecture du fichier, les différences demandées, et trois façons de la recopier relevées dans les sorties du banc."""

import re

ENTETE = re.compile(r"^\[(En-tête|Pied de page)[^\]]*\]$")


def appliquer(texte: str, edits, fmt: str) -> str:
    t = texte.replace("\u202f", " ").split("\n")  # Le modèle recopie les milliers avec une espace ordinaire.
    if fmt == "docx":  # Les blocs de Word sont séparés par une ligne vide : on travaille sur les lignes pleines (une ligne de tabulations en est une).
        t = [x for x in t if x != ""]

    def y(s):
        return s.replace("⇥", "\t")

    for e in edits:
        q = e[0]
        if q == "S":
            n = "\n".join(t)
            assert y(e[1]) in n + "\n", f"absent : {e[1]!r}"
            t = (n + "\n").replace(y(e[1]), y(e[2]))[:-1].split("\n")
        elif q == "L":
            assert y(e[1]) in t, f"ligne absente : {e[1]!r}"
            t[t.index(y(e[1]))] = y(e[2])
        elif q == "VIDE":
            assert y(e[1]) in t
            t = [y(e[2]) if x == y(e[1]) else x for x in t]
        elif q == "A":
            i = t.index(y(e[1]))
            t[i + 1 : i + 1] = [y(x) for x in e[2:]]
        elif q == "R":
            for x in e[1:]:
                t.pop(t.index(y(x)))
        elif q == "C":
            i = t.index(y(e[1]))
            sep = "\t" if "⇥" in e[1] else " | "
            for v in e[2]:
                while t[i] == "":
                    i += 1
                t[i] = t[i] + sep + v if sep in t[i] or v else t[i]
                i += 1
        elif q in ("D", "FIN"):
            bornes = [k for k, x in enumerate(t) if x.startswith("--- Diapositive ")] + [len(t)]
            a, b = bornes[e[1] - 1], bornes[e[1]]
            if q == "D":
                t[a:b] = []
            else:
                while t[b - 1] == "":
                    b -= 1
                t[b:b] = [y(x) for x in e[2:]]
    return "\n".join(t)


def _tableau(rangs, vide=False):
    n = max(len(r) for r in rangs)
    rangs = [r + [""] * (n - len(r)) for r in rangs]
    lignes = ["| " + " | ".join(r) + " |" for r in rangs]
    tirets = "|" + " --- |" * n
    return ["|" + "  |" * n, tirets, *lignes] if vide else [lignes[0], tirets, *lignes[1:]]


def docx(texte: str, voix: str) -> str:
    corps, bandeaux, courant = [], {"En-tête": [], "Pied de page": []}, None
    for x in texte.split("\n"):
        if m := ENTETE.match(x):
            courant = m[1]
            continue
        (bandeaux[courant] if courant else corps).append(x)
    haut, bas = ([x for x in bandeaux[k] if x.strip()] for k in ("En-tête", "Pied de page"))
    if voix == "tabulations":
        return "\n\n".join([*corps, *haut, *bas])
    if voix == "espaces":
        return "\n\n".join(x.replace("\t", "  ").replace("<br>", "\n") for x in corps)
    s, i = [], 0
    if haut:
        s += [x.strip().replace("\t", " ") for x in "\n".join(haut).replace("<br>", "\n").split("\n")] + [""]
    premier = True
    while i < len(corps):
        x = corps[i]
        if "\t" in x:
            j = i
            while j < len(corps) and ("\t" in corps[j] or corps[j].startswith("Lot ")):
                j += 1
            rangs = [y.split("\t") for y in corps[i:j]]
            s += [*_tableau(rangs, vide=len(rangs[0]) == 2 and "€" in "".join(rangs[0])), ""]
            i = j
            continue
        suite = corps[i + 1] if i + 1 < len(corps) else ""
        if premier:
            s += ["# " + x, ""]
        elif re.match(r"\d+\. \S", x):
            s += ["## " + x, ""]
        elif x.endswith(";") or (x[0].islower() and len(x) < 60) or (" : " in x and "€" in x and len(x) < 60):
            s += ["- " + x]
        elif len(x) < 40 and not re.search(r"[.:;,€\d_]", x) and suite and not x.startswith(("☒", "Signature")):
            s += ["", "## " + x, ""]
        else:
            s += [x, ""]
        premier = False
        i += 1
    return "\n".join([*s, *([""] + bas if bas else [])])


def xlsx(texte: str, voix: str) -> str:
    feuilles, nom = [], None
    if voix == "brut":
        return texte
    for x in texte.split("\n"):
        if m := re.match(r"## Feuille : (.*)", x):
            feuilles.append((m[1], []))
            continue
        if x == "" or x.startswith("[") or re.fullmatch(r"-{10,}", x):
            continue
        if not feuilles:
            feuilles.append(("", []))
        feuilles[-1][1].append(x.split(" | "))
    s = []
    for nom, r in feuilles:
        s += ([f"## {nom}", ""] if len(feuilles) > 1 else []) + _tableau(r) + [""]
    return "\n".join(s).strip()


def pptx(texte: str, voix: str) -> str:
    if voix == "brut":
        return texte
    s = []
    for bloc in re.split(r"--- Diapositive \d+ ---\n", texte)[1:]:
        ls = [x for x in bloc.strip("\n").split("\n") if x and not x.startswith("[Notes]")]
        s += ["---", "## " + ls[0]]
        i = 1
        while i < len(ls):
            j = i
            while j < len(ls) and "\t" in ls[j]:
                j += 1
            if j > i:
                s += _tableau([y.split("\t") for y in ls[i:j]], vide=len(ls[i].split("\t")) == 2 and "€" in ls[i])
                i = j
            else:
                s.append(ls[i])
                i += 1
    return "\n".join(s[1:])


VOIX = {"docx": ("markdown", "tabulations", "espaces"), "xlsx": ("markdown", "formules", "brut"), "pptx": ("markdown", "brut")}


def contenu(lecture: str, geste, voix: str) -> str:
    fmt = "xlsx" if geste.fichier.endswith((".xlsx", ".csv")) else geste.fichier.rsplit(".", 1)[1]
    t = appliquer(lecture, [*geste.edits, *(geste.formules if voix == "formules" else [])], fmt)
    return {"docx": docx, "xlsx": xlsx, "pptx": pptx}[fmt](t, "markdown" if voix == "formules" else voix)
