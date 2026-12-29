"""Marques écrites dans le contenu d'un document, reconnues par les générateurs."""

import re
import unicodedata

#: 0.93 (décision du 17/12) : « le corrigé sur une page à part ». La marque
#: annoncée au modèle est `[saut de page]`, seule sur sa ligne. Les autres
#: formes sont celles que les modèles écrivent d'eux-mêmes ; elles
#: s'imprimaient en clair dans le document.
_SAUT_DE_PAGE_RE = re.compile(
    r"^\s*(?:[*_-]{0,3}\s*\[?\s*(?:saut de page|nouvelle page|page break|pagebreak)\s*\]?\s*[*_-]{0,3}"
    r"|\\(?:newpage|pagebreak|clearpage)"
    r"|<div[^>]*page-break[^>]*>\s*(?:</div>)?"
    r"|<!--\s*(?:page-?break|saut de page|newpage)\s*-->)\s*$",
    re.IGNORECASE,
)


def meme_titre(du_contenu: str, du_fichier: str) -> bool:
    """« Conditions de dépôt-vente » et « Conditions de dépôt-vente - Atelier Fictif » : l'un reprend tous les mots de l'autre."""
    a, b = (set(re.findall(r"\w+", unicodedata.normalize("NFC", x).casefold())) for x in (du_contenu, du_fichier))
    return bool(a) and bool(b) and (a <= b or b <= a)


def est_un_saut_de_page(ligne: str) -> bool:
    return bool(_SAUT_DE_PAGE_RE.match(ligne))


def positions_des_sauts(lignes: list[str]) -> set[int]:
    """Les sauts utiles : ni en tête, ni en fin, ni deux de suite (une page
    blanche n'est jamais ce qui est demandé)."""
    utiles: set[int] = set()
    contenu_depuis = False
    for rang, ligne in enumerate(lignes):
        if est_un_saut_de_page(ligne):
            suite = any(autre.strip() and not est_un_saut_de_page(autre) for autre in lignes[rang + 1:])
            if contenu_depuis and suite:
                utiles.add(rang)
                contenu_depuis = False
        elif ligne.strip():
            contenu_depuis = True
    return utiles


_COUPURE_DE_MONTANT_RE = re.compile(
    r"(?<=\d) (?=\d{3}(?!\d)|(?:€|%|k€|M€|°C|m²|m2|m³|m3|km|kg|cm|mm)(?!\w))|(?<=«) | (?=[?!»])")


_TELEPHONE_RE = re.compile(r"(?<!\d)(?:0\d|\+33 ?\d)(?: \d{2}){4}(?!\d)")


def montants_insecables(texte: str) -> str:
    """Ni « 19 000 € », ni « 04 92 00 00 00 », ni « ? » ne se coupent en fin de ligne."""
    return _COUPURE_DE_MONTANT_RE.sub("\u00a0", _TELEPHONE_RE.sub(lambda m: m[0].replace(" ", "\u00a0"), texte))


#: Trois tirets, étoiles ou soulignés séparent deux parties. Une longue ligne de
#: soulignés est une place pour écrire à la main (0.93, Plateau, passe 3) : prise
#: pour un séparateur, elle disparaissait et le bon à imprimer n'avait plus de lignes.
SEPARATEUR = r"(?:-{3,}|\*{3,}|_{3,7})"


_CASE_A_COCHER_RE = re.compile(r"(?m)^([ \t]*)[-*+][ \t]+\[([ xX]?)\][ \t]+(?=\S)")
#: « Compte rendu », puis « ===== » dessous : l'autre façon d'écrire un titre en Markdown.
_TITRE_SOULIGNE_RE = re.compile(r"(?m)^(?![ \t]*[|#>*+-])([^\n|]{2,120})\n={3,}[ \t]*$")


def rendre_les_lignes_a_remplir(texte: str) -> str:
    """« \\_\\_\\_\\_ », que certains modèles échappent, redevient une ligne à remplir, « - [ ] » une case à cocher (0.94)."""
    texte = _CASE_A_COCHER_RE.sub(lambda m: f"{m[1]}{'☑' if m[2].strip() else '☐'} ", texte)
    texte = _TITRE_SOULIGNE_RE.sub(r"# \1", texte)
    return re.sub(r"(?:\\_){3,}", lambda m: "_" * (len(m[0]) // 2), texte)


#: Le document entier, ou un message à recopier, entre deux ``` : c'est du texte. Un bloc « python » ou « json » n'en est pas.
_BLOC_DE_TEXTE_RE = re.compile(
    r"(?ms)^[ \t]*(?P<marque>```|~~~)[ \t]*(?P<langue>markdown|md|texte?|txt|plaintext)?[ \t]*\n(?P<corps>.*?)\n?^[ \t]*(?P=marque)[ \t]*$")
_BLOC_GARDE_RE = re.compile(r"(?ms)(^[ \t]*(?:```[^\n]*\n.*?^[ \t]*```|~~~[^\n]*\n.*?^[ \t]*~~~)[ \t]*$)")
#: Colonnes alignées, tableau, titre, balise, citation, filet ou retrait : dans un PDF, ce bloc se recopie tel quel (B-1242).
_BLOC_A_RECOPIER_RE = re.compile(r"(?m)^[ \t]*(?:#|\||<|>|-{3})|\S(?: {2,}|\t)[ \t]*\S|^[ \t]+\S")
_BLOC_JAMAIS_FERME_RE = re.compile(r"\A\s*(?:```|~~~)[ \t]*(?:markdown|md|texte?|txt)[ \t]*\n")
#: « Voici le document demandé : », avant le premier titre, est adressé à la personne, pas à son client. « Voici nos tarifs : » reste.
_VOICI_LE_DOCUMENT_RE = re.compile(
    r"\A\s*(?:voici|voil[àa])\s+(?:le|la|ton|ta|votre|un|une)\s+(?:document|fichier|contenu|word|pdf|powerpoint|présentation|version|proposition de)\b"
    r"[^\n]{0,100}:[ \t]*\n+(?=\s*(?:#{1,3}\s|---))", re.IGNORECASE)
_FILET_RE = re.compile(r"(?m)^[ \t]*(?:\*(?:[ \t]*\*){2,}|_{3,7}|-(?:[ \t]+-){2,})[ \t]*$")
_IMAGE_RE = re.compile(r"!\[[^\[\]\n]*\]\([^()\n]*\)")
_LIEN_RE = re.compile(r"\[(?P<texte>[^\[\]\n]{1,200})\]\(<?(?P<adresse>(?:https?://|mailto:|tel:|www\.)[^\s()<>]+)>?(?:\s+\"[^\"\n]*\")?\)")
_TITRE_PROFOND_RE = re.compile(r"(?m)^([ \t]*)#{5,6}[ \t]+(?=\S)")
_GRAS_ITALIQUE_RE = re.compile(r"(?<![*\w])\*\*\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*\*\*(?![*\w])")
_GRAS_SOULIGNE_RE = re.compile(r"(?<![\w_])__(?=[^\s_])([^\n]*?[^\s_])__(?![\w_])")
_ITALIQUE_SOULIGNE_RE = re.compile(r"(?<![\w_/@.])_(?=[^\s_])([^_\n]*?[^\s_])_(?![\w_])")
_BALISE_RE = re.compile(r"</?(?:u|center|span|div|p|font|small|big|section|ul|ol|sub|sup)(?:\s[^<>\n]*)?>", re.IGNORECASE)
_ENTITES = {"&nbsp;": "\u00a0", "&amp;": "&", "&euro;": "€", "&lt;": "<", "&gt;": ">", "&#39;": "'", "&quot;": "\"", "&eacute;": "é"}


def _lien_lisible(m: re.Match[str]) -> str:
    """« [contact@atelier.fr](mailto:contact@atelier.fr) » se lit « contact@atelier.fr » ; une adresse différente du texte le suit."""
    texte, adresse = m["texte"].strip(), re.sub(r"^(?:mailto:|tel:|https?://)(?:www\.)?|/$", "", m["adresse"])
    nu, adresse_nue = re.sub(r"^https?://|^www\.|/$|[\s*_]", "", texte).casefold(), adresse.casefold()
    chiffres = re.sub(r"\D", "", adresse) if m["adresse"].startswith("tel:") else ""
    deja_dite = adresse_nue in nu or ("." in nu and nu in adresse_nue) or (chiffres and re.sub(r"\D", "", nu)[-9:] == chiffres[-9:])
    return texte if deja_dite else f"{texte} ({adresse})"


def liens_en_clair(texte: str) -> str:
    return _LIEN_RE.sub(_lien_lisible, _IMAGE_RE.sub("", texte)) if "](" in texte else texte


def _sans_bloc_de_texte(contenu: str, fmt: str) -> str:
    """Un message entre deux ``` est du texte. Seul le PDF sait garder un bloc : il le garde quand la mise en page compte."""
    def lire(m: re.Match[str]) -> str:
        corps = m["corps"]
        if fmt != "pdf" or m["langue"] in ("markdown", "md"):
            return corps
        document_entier = not m["langue"] and m[0].strip() == contenu.strip() and re.match(r"\s*#{1,6}\s", corps)
        phrases = re.search(r"\S \S", corps) and not _BLOC_A_RECOPIER_RE.search(corps)
        return corps if document_entier or phrases else m[0]

    contenu = _BLOC_DE_TEXTE_RE.sub(lire, contenu)
    # Une clôture oubliée se retire ; celle d'un bloc gardé reste.
    return contenu if _BLOC_GARDE_RE.search(contenu) else _BLOC_JAMAIS_FERME_RE.sub("", contenu)


_REPERE_WORD = re.compile(
    r"(?im)^[ \t]*(?:#{1,6}[ \t]+)?[*_]{0,2}\[(?:en-tête|pied de page)(?: de première page| de page paire)?,"
    r"[ \t]*section [0-9]+\][*_]{0,2}[ \t]*\r?$")


def sans_reperes_word(contenu: str) -> str:
    """Seules les lignes ajoutées par la lecture des sections disparaissent. Garder leur contenu."""
    if not _REPERE_WORD.search(contenu):
        return contenu
    return "".join(bloc if i % 2 else _REPERE_WORD.sub("", bloc) for i, bloc in enumerate(_BLOC_GARDE_RE.split(contenu)))


def remettre_au_propre(contenu: str, fmt: str) -> str:
    """0.94 : ce que les modèles écrivent en plus du Markdown attendu. Tout s'imprimait en clair chez le client, ou, entre deux ```,
    disparaissait du Word et sortait en police de machine à écrire dans le PDF."""
    if "```" in contenu or "~~~" in contenu:
        contenu = _sans_bloc_de_texte(contenu, fmt)
    contenu = _VOICI_LE_DOCUMENT_RE.sub("", contenu, count=1)
    # Un bloc gardé (du code, des colonnes) se recopie au caractère près : ses signes ne sont pas des marques.
    return "".join(bloc if rang % 2 else _texte_au_propre(bloc, fmt) for rang, bloc in enumerate(_BLOC_GARDE_RE.split(contenu)))


def _texte_au_propre(contenu: str, fmt: str) -> str:
    if fmt in ("docx", "pdf"):
        contenu = _REPERE_WORD.sub("", contenu)
    # « * * * », « ___ » : un filet. Dans une présentation, seul « --- » sépare deux diapositives.
    contenu = _FILET_RE.sub("" if fmt == "pptx" else "---", contenu)
    if "<" in contenu or "&" in contenu:
        contenu = re.sub(r"<h([1-6])[^<>\n]*>(.*?)</h\1>", lambda m: "#" * int(m[1]) + " " + m[2].strip(), contenu, flags=re.IGNORECASE)
        if fmt != "pdf":  # P-104 : dans un PDF, « <b> » reste écrit tel quel.
            contenu = re.sub(r"<(/?)(?:b|strong)>", "**", contenu, flags=re.IGNORECASE)
            contenu = re.sub(r"<(/?)(?:i|em)>", "*", contenu, flags=re.IGNORECASE)
        contenu = re.sub(r"(?im)^[ \t]*<li>", "- ", re.sub(r"</li>", "", contenu, flags=re.IGNORECASE))
        contenu = _BALISE_RE.sub("", contenu)
        for entite, signe in _ENTITES.items():
            contenu = contenu.replace(entite, signe)
    if fmt == "pptx":
        # Un lien vers une page y reste cliquable ; une adresse de messagerie se lit.
        contenu = re.sub(_LIEN_RE, lambda m: m[0] if m["adresse"].startswith("http") else _lien_lisible(m), _IMAGE_RE.sub("", contenu))
        contenu = _CASE_A_COCHER_RE.sub(lambda m: f"{m[1]}- {'☑' if m[2].strip() else '☐'} ", contenu)
        contenu = re.sub(r"(?m)^[ \t]*#{4,6}[ \t]+(?:\*\*)?(.+?)(?:\*\*)?[ \t]*$", r"**\1**", contenu)
    else:
        contenu = _TITRE_PROFOND_RE.sub(r"\1#### ", liens_en_clair(contenu))
    contenu = re.sub(r"(?m)^([ \t]*)•[ \t]+(?=\S)", r"\1- ", contenu)
    if fmt != "pdf":  # Le PDF sait écrire le gras italique.
        contenu = _GRAS_ITALIQUE_RE.sub(r"**\1**", contenu)
    contenu = _GRAS_SOULIGNE_RE.sub(r"**\1**", contenu)
    contenu = _ITALIQUE_SOULIGNE_RE.sub(r"*\1*", contenu)
    return re.sub(r"\\([\-.#+!()\[\]])", r"\1", contenu)
