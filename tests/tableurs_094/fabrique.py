"""Fabriques de tableurs écrits comme un modèle les écrit : numérotation des lignes, unités dans les cases, montants à la française,
heures, remises, plusieurs tableaux, hypothèses à part. Chaque valeur attendue est calculée ici, sans l'application. Graine notée."""
import random
from decimal import ROUND_HALF_UP, Decimal

C = "ABCDEFGHIJKLMNOP"
NOMS = ["Pose de prise", "Coupe et brushing", "Tuile canal", "Main d'œuvre", "Câble 3G2,5", "Livraison", "Croissant", "Bouquet d'accueil", "Vidange", "Tissu velours", "Soin visage", "Flyer A5",
        "Déplacement", "Ruche complète", "Semelle cuir", "Miel de lavande 500 g", "Étagère chêne", "Séance photo", "Retouche", "Location nacelle"]
CATS = ["Fournitures", "Main d'œuvre", "Déplacement"]


def cent(x):
    return Decimal(x).quantize(Decimal("0.01"), ROUND_HALF_UP)


def fabriquer(graine):
    r = random.Random(graine)
    n = r.randint(2, 9)
    base = r.choices([1, 3, 2], [80, 12, 8])[0]  # la ligne de l'en-tête, telle que le modèle la compte
    fr = r.random() < .3
    sep = ";" if fr and r.random() < .8 else ","
    SOMME, SI, SOMMESI = ("SOMME", "SI", "SOMME.SI") if fr else ("SUM", "IF", "SUMIF")
    ecriture = r.choice(["point", "virgule", "euros", "euros groupes", "euros point"])
    quantite = r.choice(["nu", "nu", "nu", "unite"]) if r.random() < .5 else "nu"
    famille = r.random() < .35
    par_ligne = r.random() < .4  # taux de TVA sur chaque ligne
    taux_ecrit = r.choice(["20 %", "20%", "0.2", "20"])
    remise = r.choice([None, None, None, 5, 10, 15])
    remise_ecrite = r.choice(["formule", "formule", "moins", "moins typo", "moins espace"])
    acompte = r.choice([None, None, 30, 40, 50])
    libelle_a_droite = r.random() < .15
    vide_avant = r.choice([False, False, False, "barres", "ligne"])
    gras = r.random() < .5
    titre = r.choice(["", "", "# Suivi\n\n", "## Suivi\n", "## Suivi du chantier\n", "Voici le tableau demandé.\n\n", "# Chantier Le Goff\n\n## Détail\n"])
    noms = r.sample(NOMS, n)

    def prix(x):
        t = f"{x:.2f}"
        e = t.split(".")
        g = f"{int(e[0]):,}".replace(",", " ")
        if x == int(x) and r.random() < .5:
            t, g = e[0], g
            return {"point": t, "virgule": t, "euros": f"{t} €", "euros groupes": f"{g} €", "euros point": f"{t} €"}[ecriture]
        return {"point": t, "virgule": t.replace(".", ","), "euros": t.replace(".", ",") + " €", "euros groupes": f"{g},{e[1]} €", "euros point": t + " €"}[ecriture]

    _lignes, vals = [], []
    for i in range(n):
        q = r.choice([1, 2, 3, 4, 5, 8, 10, 12, 25, Decimal("1.5"), Decimal("2.5"), Decimal("7.25")])
        p = Decimal(r.choice([r.randint(1, 60), r.randint(60, 2500)])) + Decimal(r.choice([0, 0, 0, "0.5", "0.9", "0.95", "0.35", "0.2"]))
        t = r.choice([20, 10, Decimal("5.5")]) if par_ligne else 20
        vals.append((noms[i], r.choice(CATS), Decimal(q), p, Decimal(t)))
    unites = {"nu": "", "unite": r.choice([" h", " m²", " kg", " pièces"])}[quantite]
    cols = ["Désignation"] + (["Catégorie"] if famille else []) + ["Quantité", r.choice(["Prix unitaire HT (€)", "Prix unitaire HT", "PU HT (€)", "Prix"])] + (["TVA (%)" if taux_ecrit == "20" else "Taux TVA"] if par_ligne else [])
    cols += ["Total HT (€)" if r.random() < .7 else "Total HT"] + (["TVA (€)", "Total TTC (€)"] if par_ligne else [])
    ix = {k: C[j] for j, k in enumerate(cols)}
    cq = ix["Quantité"]
    cp = C[cols.index("Quantité") + 1]
    ct = ix.get("Taux TVA") or ix.get("TVA (%)")
    ch = ix.get("Total HT (€)") or ix.get("Total HT")
    md = "| " + " | ".join(cols) + " |\n" + r.choice(["|" + "---|" * len(cols), "|" + " :--- |" * len(cols), "| " + " | ".join(["---"] * len(cols)) + " |"]) + "\n"
    l0 = base + 1
    att = []

    def dec(x):
        t = f"{x.normalize():f}"
        return t.replace(".", ",") if ecriture in ("virgule", "euros", "euros groupes") else t

    def pct(t):
        if taux_ecrit == "20":
            return dec(t)
        if taux_ecrit == "0.2":
            return dec(t / 100)
        return dec(t) + (" %" if taux_ecrit == "20 %" else "%")
    for i, (nom, cat, q, p, t) in enumerate(vals):
        li = l0 + i
        c = [nom] + ([cat] if famille else []) + [dec(q) + unites, prix(p)]
        if par_ligne:
            c.append(pct(t))
        c.append(f"={cq}{li}*{cp}{li}")
        if par_ligne:
            div = "/100" if taux_ecrit == "20" else ""
            c += [f"={ch}{li}*{ct}{li}{div}", f"={ch}{li}+{C[cols.index('TVA (€)')]}{li}"]
        md += "| " + " | ".join(c) + " |\n"
        att.append((nom, q * p))
    ln = l0 + n - 1
    ligne = ln + 1
    if vide_avant == "barres":
        md += "|" + " |" * len(cols) + "\n"
        ligne += 1
    ht = sum(q * p for _, _, q, p, _ in vals)

    def total(lib, formules, valeur):
        nonlocal md, ligne
        c = [""] * len(cols)
        place = cols.index("Quantité") + 1 if libelle_a_droite and "Total TTC (€)" not in cols else 0
        c[place] = f"**{lib}**" if gras else lib
        for k, f in formules.items():
            c[C.index(k)] = f"**{f}**" if gras and r.random() < .5 else f
        md += "| " + " | ".join(c) + " |\n"
        att.append((lib, valeur))
        ligne += 1
        return ligne - 1
    if par_ligne:
        tva = sum(q * p * t / 100 for _, _, q, p, t in vals)
        cv, cc = C[cols.index("TVA (€)")], C[cols.index("Total TTC (€)")]
        total("Total", {k: f"={SOMME}({k}{l0}:{k}{ln})" for k in (ch, cv, cc)}, ht)
        att.append(("Total", tva))
        att.append(("Total", ht + tva))
    else:
        plage = f"{ch}{l0}:{ch}{ln}"
        lt = total("Total HT", {ch: f"={SOMME}({plage})"}, ht)
        net = ht
        if remise:
            x = ht * remise / 100
            if remise_ecrite == "formule":
                lr = total(f"Remise {remise} %", {ch: f"=-{ch}{lt}*{remise}%" if r.random() < .5 else f"=-{ch}{lt}*{remise / 100}"}, -x)
            else:
                m = {"moins": "-", "moins typo": "\u2212", "moins espace": "- "}[remise_ecrite]
                x = cent(x)
                lr = total("Remise", {ch: m + prix(x)}, -x)
            net = ht - x
            lt = total("Net HT", {ch: f"={ch}{lt}+{ch}{lr}"}, net)
        taux = r.choice([20, 20, 10, Decimal("5.5")])
        f = r.choice([f"={ch}{lt}*{taux / 100 if isinstance(taux, int) else '0.055'}", f"={ch}{lt}*{taux}%".replace(".", "," if fr else "."), f"={ch}{lt}*{taux}/100".replace("5.5", "5.5")])
        if fr and sep == ";":
            f = f.replace(".", ",")
        lv = total(f"TVA {str(taux).replace('.', ',')} %", {ch: f}, net * taux / 100)
        ttc = net * (1 + Decimal(taux) / 100)
        lc = total("Total TTC", {ch: f"={ch}{lt}+{ch}{lv}" if r.random() < .7 else f"={SOMME}({ch}{lt}:{ch}{lv})"}, ttc)
        if acompte:
            la = total(f"Acompte {acompte} %", {ch: f"={ch}{lc}*{acompte}%"}, ttc * acompte / 100)
            total("Solde à payer", {ch: f"={ch}{lc}-{ch}{la}"}, ttc * (1 - Decimal(acompte) / 100))
    suite = r.random()
    if famille and suite < .75:
        meme = r.random() < .5
        cc_ = ix["Catégorie"]
        presentes = [k for k in CATS if any(v[1] == k for v in vals)]
        sommes = {k: sum(q * p for _, c, q, p, _ in vals if c == k) for k in presentes}
        if meme:
            md += "\n| Catégorie | Montant HT (€) |\n|---|---|\n"
            l2 = ligne + 2  # une ligne vide comptée, puis l'en-tête
            for j, k in enumerate(presentes):
                cle = f"\"{k}\"" if r.random() < .5 else f"A{l2 + j}"
                md += f"| {k} | ={SOMMESI}({cc_}{l0}:{cc_}{ln}{sep}{cle}{sep}{ch}{l0}:{ch}{ln}) |\n"
        else:
            onglet = "Détail" if titre.endswith("## Détail\n") else "Suivi" if titre == "## Suivi\n" else "Suivi du chantier" if "Suivi du chantier" in titre else None
            if onglet:
                o = f"'{onglet}'" if " " in onglet or r.random() < .5 else onglet
                md += "\n## Synthèse\n| Catégorie | Montant HT (€) |\n|---|---|\n"
                for j, k in enumerate(presentes):
                    cle = f"\"{k}\"" if r.random() < .5 else f"A{base + 1 + j}"
                    md += f"| {k} | ={SOMMESI}({o}!${cc_}${l0}:${cc_}${ln}{sep}{cle}{sep}{o}!${ch}${l0}:${ch}${ln}) |\n"
                md += f"| Total | ={SOMME}(B{base + 1}:B{base + len(presentes)}) |\n"
            else:
                sommes = {}
        for k, v in sommes.items():
            att.append((k, v))
    if r.random() < .3:
        md += "\nLes montants sont hors taxes. Dis-moi si tu veux ajouter une colonne.\n"
    reglages = dict(base=base, fr=fr, sep=sep, ecriture=ecriture, unite=unites, famille=famille, par_ligne=par_ligne, taux=taux_ecrit, remise=remise and remise_ecrite, vide=vide_avant, droite=libelle_a_droite, titre=titre.strip()[:20])
    return titre + md, [(k, float(v)) for k, v in att], reglages


MOIS = ["Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet", "Août", "Septembre", "Octobre", "Novembre", "Décembre"]
JOURS = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi"]
EQUIPE = ["Karim", "Léa", "Tom", "Inès", "Jean-Marc"]


def eur(r, x, style):
    e, _, d = f"{x:.2f}".partition(".")
    g = f"{int(e):,}".replace(",", r.choice([" ", "\u202f", "\u00a0"]))
    return {"nu": f"{x:g}", "virgule": f"{x:g}".replace(".", ","), "euros": f"{g},{d} €", "entier": f"{g} €" if x == int(x) else f"{g},{d} €"}[style]


def previsionnel(r):
    n = r.choice([3, 4, 6, 12])
    m0 = r.randint(0, 12 - n)
    style = r.choice(["nu", "virgule", "euros", "entier"])
    hyp = r.choice(["Hypothèses", "Paramètres", "Hypothèses de calcul"])
    ref = f"'{hyp}'" if " " in hyp or r.random() < .4 else hyp
    prix, charges, taux = Decimal(r.randint(20, 400)), Decimal(r.randint(300, 2500)), Decimal(r.choice([10, 15, 22, 24]))
    base = r.choices([1, 3, 2], [80, 10, 10])[0]
    b = base + 1
    taux_e = r.choice([f"{taux} %", f"{taux}%", f"{taux / 100}"])
    md = r.choice(["", "# Prévisionnel 2027\n\n"]) + f"## {hyp}\n| {r.choice(['Hypothèse', 'Paramètre'])} | Valeur |\n|---|---|\n| Prix de vente (€) | {eur(r, prix, style)} |\n| Charges fixes par mois (€) | {eur(r, charges, style)} |\n| Taux de cotisations | {taux_e} |\n\n## Prévisionnel\n| Mois | Ventes (nombre) | Chiffre d'affaires (€) | Charges (€) | Cotisations (€) | Résultat (€) | Cumul (€) |\n|---|---|---|---|---|---|---|\n"
    att, cum, tot = [], Decimal(0), [Decimal(0)] * 5
    d = r.choice(["$B$", "B", "$B$"])
    for i in range(n):
        li = b + i
        q = Decimal(r.randint(3, 60))
        ca = q * prix
        cot = ca * taux / 100
        res = ca - charges - cot
        cum += res
        cu = f"=F{li}" if i == 0 else f"=G{li - 1}+F{li}"
        md += f"| {MOIS[m0 + i]} | {q} | =B{li}*{ref}!{d}{b} | ={ref}!{d}{b + 1} | =C{li}*{ref}!{d}{b + 2} | =C{li}-D{li}-E{li} | {cu} |\n"
        att += [(MOIS[m0 + i], ca), (MOIS[m0 + i], res), (MOIS[m0 + i], cum)]
        tot = [a + x for a, x in zip(tot, (q, ca, charges, cot, res), strict=False)]
    f = b + n - 1
    g = r.choice(["", "**"])
    md += f"| {g}Total{g} | " + " | ".join(f"=SUM({c}{b}:{c}{f})" for c in "BCDEF") + " | |\n"
    att += [("Total", x) for x in tot]
    if r.random() < .5:
        md += f"\n## Synthèse\n| Indicateur | Valeur |\n|---|---|\n| Chiffre d'affaires annuel (€) | =Prévisionnel!C{f + 1} |\n| Résultat annuel (€) | ='Prévisionnel'!F{f + 1} |\n| Résultat moyen par mois (€) | =AVERAGE(Prévisionnel!F{b}:F{f}) |\n"
        att += [("Chiffre d'affaires annuel (€)", tot[1]), ("Résultat annuel (€)", tot[4]), ("Résultat moyen par mois (€)", tot[4] / n)]
    return md, att, dict(genre="previsionnel", base=base, style=style)


def planning(r):
    """Une ligne par jour, début et fin en heures ; total de la semaine, paie."""
    qui = r.sample(EQUIPE, r.randint(1, 2))
    ecrit = r.choice(["08:00", "8:00", "8h00", "8h", "8 h"])
    pause = r.choice([0, 0, 1, Decimal("0.5")])
    taux = Decimal(r.choice([12, 14, Decimal("15.5")]))

    def h(x):
        H, M = int(x), int((x - int(x)) * 60)
        return {"08:00": f"{H:02d}:{M:02d}", "8:00": f"{H}:{M:02d}", "8h00": f"{H}h{M:02d}", "8h": f"{H}h{M:02d}" if M else f"{H}h", "8 h": f"{H} h {M:02d}" if M else f"{H} h"}[ecrit]
    md = "## Planning\n| Jour | " + " | ".join(f"{q} début | {q} fin | {q} heures" for q in qui) + " |\n|---|" + "---|" * (3 * len(qui)) + "\n"
    att, tot = [], {q: Decimal(0) for q in qui}
    for i, j in enumerate(JOURS):
        li = 2 + i
        cases = []
        for k, q in enumerate(qui):
            a, z = C[1 + 3 * k], C[2 + 3 * k]
            f = f"({z}{li}-{a}{li})*24" + (f"-{pause}" if pause else "")
            if r.random() < .2:
                cases += ["", "", f'=IF(OR({a}{li}="",{z}{li}=""),0,{f})']
                continue
            d1 = Decimal(r.choice([7, 8, 9, Decimal("8.5")]))
            d2 = Decimal(r.choice([12, 16, 17, 18, Decimal("17.5")]))
            cases += [h(d1), h(d2), f'=IF(OR({a}{li}="",{z}{li}=""),0,{f})' if r.random() < .5 else f"={f}"]
            tot[q] += d2 - d1 - pause
            if len(qui) == 1:
                att.append((j, d2 - d1 - pause))
        md += f"| {j} | " + " | ".join(cases) + " |\n"
    md += "| Total | " + " | ".join(f" | | =SUM({C[3 + 3 * k]}2:{C[3 + 3 * k]}7)" for k in range(len(qui))) + " |\n"
    att += [("Total", tot[q]) for q in qui]
    md += "| Salaire brut (€) | " + " | ".join(f" | | ={C[3 + 3 * k]}8*{taux}" for k in range(len(qui))) + " |\n"
    att += [("Salaire brut (€)", tot[q] * taux) for q in qui]
    return md, att, dict(genre="planning", ecrit=ecrit, pause=str(pause))


def durees(r):
    """Des durées dites « 3h30 », multipliées par un taux ou seulement additionnées."""
    n, taux = r.randint(2, 7), Decimal(r.choice([35, 45, 55, 60]))
    fois = r.random() < .6
    ecrit = r.choice(["3h30", "3h30", "3 h 30", "3,5 h", "3.5"])
    md = "| Client | Durée |" + (" Montant (€) |" if fois else "") + "\n|---|---|" + ("---|" if fois else "") + "\n"
    tot, att = Decimal(0), []
    for i in range(n):
        x = Decimal(r.choice(["0.5", "0.75", "1", "1.5", "2", "2.25", "3.5", "4", "6.25", "7"]))
        H, M = int(x), int((x - int(x)) * 60)
        t = {"3h30": f"{H}h{M:02d}" if M else f"{H}h", "3 h 30": f"{H} h {M:02d}" if M else f"{H} h", "3,5 h": f"{x:g} h".replace(".", ","), "3.5": f"{x:g}"}[ecrit]
        nom = f"Client {C[i]}"
        md += f"| {nom} | {t} |" + (f" =B{i + 2}*{taux} |" if fois else "") + "\n"
        tot += x
        if fois:
            att.append((nom, x * taux))
    md += f"| Total | =SUM(B2:B{n + 1}) |" + (f" =SUM(C2:C{n + 1}) |" if fois else "") + "\n"
    att.append(("Total", tot))
    if fois:
        att.append(("Total", tot * taux))
    return md, att, dict(genre="durees", ecrit=ecrit, fois=fois)


def croise(r):
    """Un tableau croisé, totaux en ligne et en colonne, unité dans les cases ou non, prix dessous."""
    lig, col = r.randint(2, 6), r.randint(2, 5)
    unite = r.choice(["", " kg", " L", " u"])
    manque = r.choice(["0", "-", "", "—"])
    md = "| Site | " + " | ".join(f"Produit {C[j]}" for j in range(col)) + " | Total |\n|---|" + "---|" * (col + 1) + "\n"
    val = [[Decimal(r.choice([0, r.randint(1, 90), r.randint(1, 90), Decimal(r.randint(2, 180)) / 2])) for _ in range(col)] for _ in range(lig)]
    att = []
    for i, rang in enumerate(val):
        md += f"| Site {i + 1} | " + " | ".join((f"{x:g}".replace(".", ",") + unite) if x else manque for x in rang) + f" | =SUM(B{i + 2}:{C[col]}{i + 2}) |\n"
        att.append((f"Site {i + 1}", sum(rang)))
    md += "| Total | " + " | ".join(f"=SUM({C[j + 1]}2:{C[j + 1]}{lig + 1})" for j in range(col + 1)) + " |\n"
    totaux = [sum(v[j] for v in val) for j in range(col)]
    att += [("Total", t) for t in totaux] + [("Total", sum(totaux))]
    if r.random() < .6:
        p = [Decimal(r.randint(2, 30)) / 2 for _ in range(col)]
        md += "| Prix (€) | " + " | ".join(eur(r, x, "euros") for x in p) + " | |\n| Valeur (€) | " + " | ".join(f"={C[j + 1]}{lig + 2}*{C[j + 1]}{lig + 3}" for j in range(col)) + f" | =SUM(B{lig + 4}:{C[col]}{lig + 4}) |\n"
        att += [("Valeur (€)", a * b) for a, b in zip(totaux, p, strict=False)] + [("Valeur (€)", sum(a * b for a, b in zip(totaux, p, strict=False)))]
    return md, att, dict(genre="croise", unite=unite, manque=manque)


def deux_tableaux(r):
    """Recettes puis dépenses sur la même feuille, chacune avec son total, puis le solde. Le modèle compte les lignes de blanc, ou pas."""
    style = r.choice(["nu", "virgule", "euros", "entier"])
    n1, n2 = r.randint(2, 5), r.randint(2, 6)
    blancs = r.choice([1, 1, 1, 0])
    titres = r.random() < .4
    a = [Decimal(r.randint(50, 4000)) / r.choice([1, 2]) for _ in range(n1)]
    b = [Decimal(r.randint(20, 1500)) / r.choice([1, 2, 4]) for _ in range(n2)]
    md = "## Caisse\n| Recettes | Montant (€) |\n|---|---|\n" + "".join(f"| Recette {i + 1} | {eur(r, x, style)} |\n" for i, x in enumerate(a)) + f"| Total recettes | =SUM(B2:B{n1 + 1}) |\n\n"
    if titres:
        md += "### Dépenses\n\n"
    h = n1 + 2 + blancs + 1
    md += "| Dépenses | Montant (€) |\n|---|---|\n" + "".join(f"| Dépense {i + 1} | {eur(r, x, style)} |\n" for i, x in enumerate(b)) + f"| Total dépenses | =SUM(B{h + 1}:B{h + n2}) |\n"
    s = h + n2 + 1
    if r.random() < .5:
        md += f"| Solde | =B{n1 + 2}-B{s} |\n"
    else:
        md += f"\n| Solde | =B{n1 + 2}-B{s} |\n"
    return md, [("Total recettes", sum(a)), ("Total dépenses", sum(b)), ("Solde", sum(a) - sum(b))], dict(genre="deux", blancs=blancs, titres=titres, style=style)


def trimestres(r):
    """Sous-totaux par trimestre dans le même tableau, total général sur les sous-totaux."""
    val = [Decimal(r.randint(800, 9000)) for _ in range(12)]
    md = "| Mois | Chiffre d'affaires (€) | Dépenses (€) | Marge (€) |\n|---|---|---|---|\n"
    dep = [Decimal(r.randint(300, 4000)) for _ in range(12)]
    att, li, st = [], 2, []
    for t in range(4):
        d = li
        for m in range(3):
            k = 3 * t + m
            md += f"| {MOIS[k]} | {eur(r, val[k], 'entier')} | {eur(r, dep[k], 'entier')} | =B{li}-C{li} |\n"
            att.append((MOIS[k], val[k] - dep[k]))
            li += 1
        lib = r.choice([f"Sous-total T{t + 1}", f"Total T{t + 1}"])
        md += f"| {lib} | " + " | ".join(f"=SUM({c}{d}:{c}{li - 1})" for c in "BCD") + " |\n"
        att += [(lib, sum(val[3 * t:3 * t + 3])), (lib, sum(val[3 * t:3 * t + 3]) - sum(dep[3 * t:3 * t + 3]))]
        st.append(li)
        li += 1
    md += "| Total année | " + " | ".join("=" + "+".join(f"{c}{x}" for x in st) for c in "BCD") + " |\n"
    att += [("Total année", sum(val)), ("Total année", sum(val) - sum(dep))]
    return md, att, dict(genre="trimestres")


GENRES = [previsionnel, previsionnel, planning, planning, durees, croise, croise, deux_tableaux, deux_tableaux, trimestres]


def fabriquer_autre(graine):
    r = random.Random(graine * 7919 + 13)
    md, att, reg = GENRES[graine % len(GENRES)](r)
    reg = {"base": 1, "par_ligne": False, "unite": "", "remise": None, **reg}
    return md, [(k, float(v)) for k, v in att], reg
