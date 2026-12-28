"""Fabrique de documents en Markdown, avec les tics d'écriture des modèles. Chaque morceau de texte porte un jeton unique : il doit
se lire une fois, dans l'ordre, sans marque de mise en forme restée en clair."""
import random

MOTS = ["chantier", "toiture", "livraison", "facture", "bouquet", "vitrine", "salon", "atelier", "commande", "client", "devis", "réglage", "peinture", "cuisson", "tissu", "bois", "miel", "sonde", "câble", "tuile", "planning", "visite", "accueil", "garantie", "délai", "équipe", "matériel", "séance", "photo", "couleur", "coupe"]


class Compteur:
    def __init__(self, r):
        self.r, self.n, self.jetons = r, 0, []

    def texte(self, mini=2, maxi=9, style=True):
        """Quelques mots et un jeton ; parfois en gras, en italique, avec un signe spécial."""
        r = self.r
        self.n += 1
        jeton = f"zq{self.n:03d}x"
        self.jetons.append(jeton)
        mots = [r.choice(MOTS) for _ in range(r.randint(mini, maxi))]
        mots.insert(r.randint(0, len(mots)), jeton)
        if r.random() < .12:
            mots.append(r.choice(["& Fils", "l'œuvre", "n° 12", "« dit-il »", "50 %", "1 250,00 €", "A4 < A3", "3 × 4", "d'Hauteville", "20 °C", "m²", "C++", "R&D", "10/12", "→ suite"]))
        t = " ".join(mots).capitalize()
        if style and r.random() < .3:
            i = r.randint(0, len(mots) - 1)
            m = t.split(" ")
            marque = r.choice(["**", "**", "*", "__", "***", "_", "`", "~~"])
            m[i] = marque + m[i] + marque
            t = " ".join(m)
        return t


def bloc(c, fmt):
    r = c.r
    genre = r.choice(["paragraphe", "paragraphe", "puces", "puces", "numeros", "numeros)", "tableau", "tableau", "citation", "definitions", "sous-titre", "filet", "imbriquee", "adresse", "etoile", "puce ronde",
                      "lien", "citation longue", "cases", "tableau sans barres", "html"])
    if genre == "paragraphe":
        return "\n".join(c.texte(4, 30) + "." for _ in range(r.choice([1, 1, 1, 2]))) + "\n"
    if genre in ("puces", "etoile", "puce ronde"):
        p = {"puces": "- ", "etoile": "* ", "puce ronde": "• "}[genre]
        return "\n".join(p + c.texte(1, 14) for _ in range(r.randint(1, 7))) + "\n"
    if genre in ("numeros", "numeros)"):
        s = "." if genre == "numeros" else ")"
        blanc = r.choice(["\n", "\n", "\n\n"])
        return blanc.join(f"{i}{s} " + c.texte(1, 12) for i in range(1, r.randint(3, 7))) + "\n"
    if genre in ("tableau", "tableau sans barres"):
        k = r.randint(2, 5)
        b = genre == "tableau"

        def rang(x):
            return ("| " if b else "") + " | ".join(x) + (" |" if b else "")
        lignes = [rang([c.texte(0, 2, False) for _ in range(k)]), rang([r.choice(["---", ":---", "---:", ":---:"]) for _ in range(k)])]
        for _ in range(r.randint(1, 8)):
            lignes.append(rang([c.texte(0, 4) if r.random() < .85 or j == 0 else "" for j in range(k)]))
        return "\n".join(lignes) + "\n"
    if genre == "citation":
        return "> " + c.texte(3, 15) + "\n"
    if genre == "citation longue":
        return "\n".join("> " + c.texte(3, 12) for _ in range(3)) + "\n"
    if genre == "definitions":
        return "\n".join(f"**{c.texte(0, 2, False)} :** {c.texte(1, 8, False)}" for _ in range(r.randint(2, 5))) + "\n"
    if genre == "sous-titre":
        return r.choice(["### ", "### ", "#### ", "##### "]) + c.texte(1, 5, False) + "\n\n" + c.texte(4, 15) + "\n"
    if genre == "filet":
        return r.choice(["---", "***", "* * *", "___"]) + "\n\n" + c.texte(3, 9) + "\n"
    if genre == "imbriquee":
        e = r.choice(["  ", "    ", "\t"])
        return "\n".join(f"- {c.texte(1, 5)}\n{e}- {c.texte(1, 5)}\n{e}- {c.texte(1, 5)}" for _ in range(2)) + "\n"
    if genre == "adresse":
        return "\n".join(c.texte(1, 3, False) for _ in range(3)) + "\n"
    if genre == "lien":
        return f"{c.texte(1, 4, False)} : [{c.texte(1, 2, False)}](https://exemple.test/page)\n"
    if genre == "cases":
        return "\n".join(f"- [{r.choice([' ', 'x'])}] {c.texte(1, 5)}" for _ in range(3)) + "\n"
    if genre == "html":
        return f"{c.texte(1, 4, False)}<br>{c.texte(1, 4, False)}\n"
    raise AssertionError(genre)


def fabriquer(graine, fmt):
    r = random.Random(graine * 31 + {"docx": 1, "pdf": 2, "pptx": 3}[fmt])
    c = Compteur(r)
    titre = c.texte(1, 4, False)
    parts = [r.choice(["# ", "# ", "# **"]) + titre]
    if parts[0].startswith("# **"):
        parts[0] += "**"
    if fmt == "pptx":
        parts.append(c.texte(2, 6, False))
        n = r.randint(2, 7)
        for _ in range(n):
            parts.append(r.choice(["\n---\n", "\n---\n", "\n\n---\n\n"]) + "## " + c.texte(2, 6, False) + "\n")
            for _ in range(r.choice([1, 1, 1, 2])):
                parts.append(bloc(c, fmt))
    else:
        for _ in range(r.randint(1, 5)):
            parts.append("\n" + r.choice(["## ", "## ", "## 1. ", "## **"]) + c.texte(1, 5, False))
            if parts[-1].startswith("\n## **"):
                parts[-1] += "**"
            parts[-1] += "\n"
            for _ in range(r.randint(1, 4)):
                parts.append(bloc(c, fmt))
    contenu = "\n".join(parts)
    enrobe = r.random()
    if enrobe < .08:
        contenu = "```markdown\n" + contenu + "\n```"
    elif enrobe < .14:
        contenu = "Voici le document demandé :\n\n" + contenu
    return titre, contenu, c.jetons
