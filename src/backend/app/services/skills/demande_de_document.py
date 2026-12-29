"""Ce que la personne a demandé, lu par le moteur et porté jusqu'au fichier (0.93).

Le modèle écrit le contenu ; le nombre exact de diapositives et le style se
lisent dans les mots de la personne et suivent le document sous des clés
internes (préfixe « _ », jamais montrées sur la carte ni rendues au modèle).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from app.services.demande_comprise import (
    CLE_COMPRISE,
    REFAIRE,
    RETOURS,
    couleur_demandee,
    prendre,
    retour_demande,
)
from app.services.skills.couleur_d_etat import entetes_du_contenu, etat_vise
from app.services.skills.marques_document import sans_reperes_word
from app.services.skills.une_page import une_page_demandee
from app.services.style_document import (
    aspects_hors_de_portee,
    demande_un_aspect,
    est_sombre,
    fond_de_page,
    mise_en_valeur_demandee,
    mots_a_colorer,
    noms_de_la_colonne,
    parle_d_aspect,
    passages_presents,
    retour_aux_couleurs,
    style_dans,
    style_demande,
)

_EN_LETTRES = {
    "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10,
    "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "vingt": 20,
}
_DIAPOS = r"(?:slides?|diapositives?|diapos?|planches?)"
_NOMBRE_RE = re.compile(
    rf"(?P<avant>[^.;\n]{{0,28}})\b(?P<n>\d{{1,2}}|{'|'.join(_EN_LETTRES)})\s+(?:(?:belles?|petites?|grandes?|jolies?)\s+)?{_DIAPOS}\b(?P<apres>[^.;\n]{{0,24}})",
    re.IGNORECASE,
)
#: « au moins 8 », « 10 maximum », « 8 à 10 », « une dizaine » : une borne,
#: pas un nombre exact. Le modèle la lit, le gabarit ne la force pas.
_BORNE_AVANT_RE = re.compile(
    r"(?:au moins|minimum|min\.?|maximum|max\.?|au plus|jusqu'à|jusqu’à|environ|à peu près|moins de|plus de|entre|autour de|"
    r"\d\s*(?:à|ou|-|/|et)|pas plus de|la|les|ces|mes|tes|vos|premières?|dernières?|diapo(?:sitive)?|slide)\s*$",
    re.IGNORECASE,
)
_BORNE_APRES_RE = re.compile(r"^\s*(?:au moins|minimum|min\b|maximum|max\b|au plus|environ|à peu près|ou plus|ou moins|grand max|suivantes|précédentes)", re.IGNORECASE)

#: « Enlève la diapo 3 », « ajoute deux slides sur les prix » : le compte du
#: premier message ne vaut plus, celui du modèle est le bon.
_COMPTE_CHANGE_RE = re.compile(
    rf"\b(?:enl[eè]v|supprim|retir|efface|ôte|vire[rz]?\b|ajout|rajout|ins[eè]r|fusionn|regroup|dédoubl|coupe[rz]?\b)\w*[^.;\n]{{0,60}}?\b{_DIAPOS}\b",
    re.IGNORECASE,
)


#: « La 3 ne sert à rien, vire-la », « on peut se passer de la dernière » : le mot diapo n'y est pas toujours (0.93, passe 8).
_RETOUCHE_SANS_LE_MOT_RE = re.compile(
    r"\b(?:enl[eè]v|supprim|retir|efface|ajout|rajout|ins[eè]r|fusionn|regroup|raccourci)\w*|\b(?:ôte|vire|saute|coupe|garde)[rsz]?\b|\b(?:sert à rien|en trop|inutile|de trop|se passer d|laisse tomber)",
    re.IGNORECASE,
)


def nombre_de_diapositives(messages: Sequence[str]) -> int | None:
    """Le nombre exact demandé, dans le message le plus récent qui en parle."""
    for message in messages:
        retouche = _RETOUCHE_SANS_LE_MOT_RE.search(message or "")
        change = _COMPTE_CHANGE_RE.search(message or "")
        if change:
            # « Enlève la diapo 3, il m'en faut 5 slides » : la suite compte encore.
            message = message[: change.start()] + message[change.end():]
        trouves: list[int] = []
        for m in _NOMBRE_RE.finditer(message or ""):
            if _BORNE_AVANT_RE.search(m.group("avant")) or _BORNE_APRES_RE.match(m.group("apres")):
                continue
            brut = m.group("n").lower()
            nombre = int(brut) if brut.isdigit() else _EN_LETTRES[brut]
            if 2 <= nombre <= 40:
                trouves.append(nombre)
        if trouves:
            return trouves[0] if len(set(trouves)) == 1 else None
        if change or retouche:
            return None
    return None


#: « Mets sa case en orange », « surligne les congés » : le fond de la case, pas l'encre.
_CASE_A_REMPLIR_RE = re.compile(r"\b(?:cases?|cellules?)\b[^.;\n]{0,40}\ben\s+\w|\bsurlign\w+", re.IGNORECASE)


_LIGNES_DITES_RE = re.compile(r"\blignes?\b", re.IGNORECASE)
_COLONNE_DITE_RE = re.compile(r"\bcolonne\s+(?:«\s*)?(?P<c>[^«»\n]{2,40}?)(?:\s*»|\s+(?:contient|vaut|est|indique|porte|dit|égale?)\b|\s*[=:])", re.IGNORECASE)


def lignes_dites(style: str) -> str | None:
    """« Les lignes dont la colonne Payé contient « non » en rouge », dans le `style` du modèle : la ligne entière, et la colonne à lire. None : pas de ligne."""
    if not _LIGNES_DITES_RE.search(style):
        return None
    colonne = _COLONNE_DITE_RE.search(style)
    return " ".join(colonne["c"].split()) if colonne else ""


#: « Une affiche pour la vitrine » se lit de loin ; « affiche le total en rouge » est un ordre.
_AFFICHE_RE = re.compile(r"\b(?:une?|l['’]|cette|mon|ma|notre|des|petite|grande|belle)\s*(?:petite\s+|grande\s+|belle\s+)?(?:affiches?|affichettes?|pancartes?|[ée]criteaux?)\b", re.IGNORECASE)
#: « Un panneau à coller sur la porte », « un mot à scotcher sur la vitrine » (0.93, passe 8). Un panneau solaire n'en est pas une.
_A_AFFICHER_RE = re.compile(
    r"\bpanneaux?\b(?!\s+(?:solaires?|photovolta\w*|rayonnants?|sandwichs?|de (?:bois|contreplaqué|particules|toiture|bardage|commande|configuration)|électriques?|isolants?|acoustiques?))"
    r"(?=[^.;\n]{0,80}\b(?:portes?|vitrines?|entr[ée]e|mur|comptoir|caisse|portail|devanture|coll\w+|affich\w+|accroch\w+|scotch\w+|fermé\w*|ouvert\w*)\b)"
    r"|\b(?:mots?|papiers?|feuilles?|avis|messages?|pages?|documents?|word|textes?|annonces?)\b[^.;\n]{0,40}?\b(?:à|pour|qu['’]on|que je)\s+(?:\w+\s+)?(?:coll|affich|accroch|scotch|plac|pos|mett)\w*\s+"
    r"(?:sur|à|au|dans)\s+(?:la|le|l['’]|ma|mon|notre)?\s*(?:portes?|vitrines?|entr[ée]e|mur|comptoir|caisse|portail|devanture|façade)\b",
    re.IGNORECASE)
_AUTRE_DOCUMENT_RE = re.compile(r"\b(?:lettre|courrier|contrat|devis|facture|convention|attestation|rapport|compte[- ]rendu|planning|programme|menu|carte|bon|ordre)\b", re.IGNORECASE)


def affiche_demandee(messages: Sequence[str]) -> bool:
    """Le dernier document nommé dans la conversation est une affiche."""
    for message in messages:
        affiche, autre = _AFFICHE_RE.search(message or "") or _A_AFFICHER_RE.search(message or ""), _AUTRE_DOCUMENT_RE.search(message or "")
        if affiche or autre:
            # « Une lettre pour dire que l'affiche est prête » : le premier nommé est celui qu'on demande.
            return affiche is not None and (autre is None or affiche.start() < autre.start())
    return False


def demande_lue(messages: Sequence[str], fmt: str, style_du_modele: str | None = None) -> dict[str, Any]:
    """Les clés internes de la demande, le message le plus récent d'abord."""
    lues: dict[str, Any] = {}
    if style := style_demande(messages, style_du_modele):
        lues["_style_demande"] = style
    if fmt == "xlsx" and style and any(_CASE_A_REMPLIR_RE.search(m or "") for m in messages):
        lues["_style_demande"] = {**style, "mots": [{**mot, "case": True} for mot in style.get("mots") or []]} if style.get("mots") else style
    if fmt == "xlsx" and style and style_du_modele and (dites := lignes_dites(style_du_modele)) is not None:
        lues["_style_demande"] = {**(style := lues["_style_demande"]), "mots": [{**mot, "ligne": True, **({"colonne": dites} if dites else {})} for mot in style.get("mots") or []]}
    if fmt == "pptx" and (nombre := nombre_de_diapositives(messages)):
        lues["_nb_diapositives"] = nombre
    if fmt in ("docx", "pdf") and une_page_demandee(list(messages)):
        lues["_une_page"] = True
    if fmt == "docx" and affiche_demandee(messages):
        lues["_affiche"] = True
    return lues


#: Ce que le fichier n'aura pas, dit à la personne sur le reçu : le modèle,
#: prévenu, annonçait parfois quand même « tout est centré, les plats en rouge ».
ASPECT_INCHANGE = "_aspect_inchange"
CLES_DE_LA_DEMANDE = ("_style_demande", "_nb_diapositives", "_une_page", "_affiche", "_titre_affiche_avant", "_avis_affiche", ASPECT_INCHANGE, CLE_COMPRISE)
#: Posée quand le moteur a lu les messages de la personne : le registre ne
#: relit pas la demande dans le titre du document.
DEMANDE_LUE = "_demande_lue"


def note_sur_l_aspect(arguments: dict[str, Any], dernier_message: str) -> str:
    """Ce que le modèle peut annoncer de l'aspect, et rien de plus. « Texte
    agrandi, nom en vert » s'écrivait pour un fichier resté identique."""
    fmt = str(arguments.get("format") or "").strip().lower()
    style = arguments.get("_style_demande") or {}
    avant = arguments.get("_titre_affiche_avant")
    couleur_pdf = False
    if fmt == "pdf":
        from app.services.retouche.recoloriage import demande_de_couleur

        if retour_demande(arguments.get(CLE_COMPRISE)) or retour_aux_couleurs(dernier_message):
            avis_pdf = "Ce PDF garde les couleurs du gabarit standard. Aucun retour aux couleurs précédentes n’est appliqué."
            arguments[ASPECT_INCHANGE] = avis_pdf
            arguments["a_savoir"] = " ".join(filter(None, (arguments.get("a_savoir"), avis_pdf)))
            return f" {avis_pdf} Dis-le sans annoncer de changement de couleur."
        couleur_pdf = demande_de_couleur(dernier_message) is not None
    if not avant and not couleur_pdf and not parle_d_aspect(dernier_message) and not (style and (arguments.get("style") or (arguments.get(CLE_COMPRISE) or {}).get("a_colorer"))):
        return ""
    if (arguments.get(CLE_COMPRISE) or {}).get("reprise") == REFAIRE and not style.get("mots"):
        return ""  # « Plus joli » : ce que le fichier devient se dit avec la retouche, une fois ses couleurs lues.
    # « La couleur à 35 € », « 1 fond 200 x 80 » : un mot du métier, peut-être pas une demande. Le reçu ne reproche rien, le modèle tranche (0.94).
    certain = couleur_pdf or bool(style) or demande_un_aspect(dernier_message)
    if fmt == "pdf" and not certain:
        return " Aspect : ce PDF garde la mise en page standard. Si le message demandait une couleur ou une taille, dis-le et propose un Word ; sinon n'en parle pas."
    if fmt == "pdf":
        arguments[ASPECT_INCHANGE] = "ce PDF garde la mise en page standard, sans l'aspect demandé. Un Word peut le porter."
        arguments["a_savoir"] = " ".join(filter(None, (arguments.get("a_savoir"), arguments[ASPECT_INCHANGE])))
        return (" Aspect : ce PDF garde la mise en page standard, sans la couleur ni la taille demandées. "
                "Dis-le, et propose un Word si l'aspect compte.")
    appliques, absents = [], []
    if any(style.get(cle) for cle in ("fond", "accents", "titres", "theme")):
        appliques.append("les couleurs demandées")
    if fmt in ("docx", "xlsx") and (fond := style.get("fond")) and fond != "FFFFFF":
        # « Fond crème » était annoncé, et la page restait blanche.
        if fmt == "docx" and fond_de_page(style):
            absents.append("le fond de page se voit à l'écran ; Word ne l'imprime que si « Imprimer les couleurs et images "
                           "d'arrière-plan » est coché dans ses options")
        else:
            absents.append(f"la {'page' if fmt == 'docx' else 'feuille'} reste blanche"
                           + (", la couleur du fond va aux titres et aux bandeaux" if est_sombre(fond) else ""))
    if style.get("police"):
        appliques.append(f"la police {style['police']}")
    if style.get("grand") or avant:
        if fmt == "pptx":
            absents.append("la taille du texte ne change pas dans un PowerPoint, chaque diapositive l'ajuste")
        elif fmt == "docx" and arguments.get("_affiche"):
            appliques.append("un texte ajusté à la place disponible sur l’affiche")
        else:
            appliques.append("un texte plus gros")
    if centre := style.get("centre"):
        if fmt == "docx":
            appliques.append("tout le texte centré" if centre == "tout" else "le titre centré")
        else:
            absents.append(f"le centrage ne change pas dans un {'PowerPoint' if fmt == 'pptx' else 'Excel'}")
    demandes = dernier_message
    if fmt in ("docx", "xlsx", "pptx") and re.search(r"\b(mon|notre|le) logo\b", dernier_message, re.I):
        from app.services.user_profile import get_cached_profile

        demandes = re.sub(r"\b(mon|notre|le) logo\b", "", dernier_message, flags=re.I)
        profil = get_cached_profile()
        if profil and profil.logo_png:
            appliques.append("le logo du profil sur les nouvelles créations, sans changer celui d’un fichier joint")
        else:
            absents.append("aucun logo enregistré. Dans Paramètres, Profil, clique sur « Choisir un logo », puis sur « Enregistrer »")
    absents += aspects_hors_de_portee(demandes, fmt)
    if style.get("paysage") and fmt == "docx":
        appliques.append("la page en paysage")
    presents, manquants = passages_presents(style, str(arguments.get("content") or ""))
    if fmt == "xlsx":
        titres = entetes_du_contenu(str(arguments.get("content") or ""))
        regles = [p for p in manquants if any(etat_vise(p, ligne) for ligne in titres)]
        appliques += [f"une règle qui colore toute ligne « {p} », même remplie plus tard" for p in regles]
        manquants = [p for p in manquants if p not in regles]
    aspects: dict[str, str] = {m["texte"]: " et ".join(dit for cle, dit in (("couleur", "en couleur"), ("gras", "en gras"), ("italique", "en italique"), ("grand", "en plus grand"),
                                                            ("souligne", "souligné")) if m.get(cle))
               for m in style.get("mots") or []}
    appliques += [f"« {passage} » {aspects[passage]}" for passage in presents]
    if not presents:
        # Un passage trouvé suffit : « mon nom », que le modèle a traduit, n'est pas à signaler.
        absents += [f"« {passage} » n'est pas écrit ainsi dans le document, son aspect ne change pas" for passage in manquants]
    sans_passage = not style.get("mots") and mise_en_valeur_demandee(dernier_message) and not any(
        style.get(cle) for cle in ("fond", "accents", "titres", "theme"))
    if sans_passage:
        absents.append("la mise en valeur demandée n'a pas été comprise, ces mots gardent leur aspect")
    if absents:
        arguments[ASPECT_INCHANGE] = f"{' ; '.join(absents)}."
    note = f" Aspect que le fichier aura : {', '.join(appliques)}." if appliques else (
        " Aspect : le fichier garde sa mise en page, aucune des retouches d'aspect du message n'a été comprise." if certain else
        " Aspect : le fichier garde sa mise en page. Si le message demandait une retouche d'aspect, dis qu'elle n'a pas été comprise ; sinon n'en parle pas.")
    if absents:
        note += f" À dire à l'utilisateur : {' ; '.join(absents)}."
    if (manquants and not presents) or sans_passage:
        note += (" Si ces mots désignent plusieurs lignes du document, rappelle l'outil avec, dans style, chaque ligne citée "
                 "telle qu'elle est écrite dans content.")
    if avis := arguments.get("_avis_affiche"):
        note += f" {avis}"
    if avant:
        note += f" Le titre mesure {avant} avant la copie. Attends la mesure après création pour dire s’il a grandi."
    return note + " N'annonce aucun autre changement d'aspect."


#: Le modèle relit le document précédent et recopie sa mention de bas de page : elle s'imprimait en très grand au milieu d'une affiche (passe 10).
_MENTION_RE = re.compile(r"(?im)^[ \t>*_|]*r[ée]dig[ée]e?s? (?:avec|par) l['’]ia de th[ée]r[èe]se[ \t.*_|]*$\n?")


def poser_la_demande(arguments: dict[str, Any], messages: Sequence[str], *, deja_rendu: bool = False, contenu_precedent: str | None = None) -> None:
    """Pose sur la carte ce que la personne a demandé. Les clés sont toujours
    celles du moteur : celles que le modèle aurait écrites sont retirées.

    `deja_rendu` : ce fil a déjà donné un fichier de ce format. Le nombre de diapositives
    demandé alors a servi ; « sans la 4 » en coupait une en deux pour y revenir (passe 9)."""
    for cle in CLES_DE_LA_DEMANDE:
        arguments.pop(cle, None)
    comprise = prendre(arguments)
    fmt = str(arguments.get("format") or "").strip().lower()
    if isinstance(arguments.get("content"), str):
        arguments["content"] = _MENTION_RE.sub("", arguments["content"]).rstrip()
        if fmt in ("docx", "pdf"):
            arguments["content"] = sans_reperes_word(arguments["content"]).rstrip()
    style = arguments.get("style")
    retour = retour_demande(comprise)
    if retour and messages and retour_aux_couleurs(messages[0]) is None:
        # « Remé comme au debu » : le modèle l'a compris, le moteur relit la phrase qu'il connaît.
        messages = [RETOURS[retour], *messages[1:]]
    lues = demande_lue(messages, fmt, style if isinstance(style, str) and not retour else None)
    if deja_rendu and nombre_de_diapositives(messages[:1]) is None:
        lues.pop("_nb_diapositives", None)
    if comprise.get("affiche") and fmt == "docx":
        lues["_affiche"] = True
    if comprise.get("une_page") and fmt in ("docx", "pdf"):
        lues["_une_page"] = True
    elif lues.get("_une_page") and une_page_demandee(messages[:1]):
        # « Sur une page », lu dans la phrase : le fichier joint se resserre aussi.
        comprise["une_page"] = True
    if comprise.get("texte_plus_grand") and "grand" not in (lues.get("_style_demande") or {}):
        lues["_style_demande"] = {**(lues.get("_style_demande") or {}), "grand": True}
    if (couleur := couleur_demandee(comprise)) and not any((lues.get("_style_demande") or {}).get(c) for c in ("fond", "accents", "titres", "theme")):
        lues["_style_demande"] = {**(style_dans(f"style : {couleur}") or {}), **(lues.get("_style_demande") or {})}
        if not lues["_style_demande"]:
            del lues["_style_demande"]
    if siens := mots_a_colorer(comprise.get("a_colorer") or [], fmt):
        if fmt == "docx" and messages:
            noms_de_la_colonne(siens, str(arguments.get("content") or ""), messages[0])
        demande = dict(lues.get("_style_demande") or {})
        if set(demande.get("accents") or []) <= {m.get("couleur") for m in siens}:
            demande.pop("accents", None)  # « Les impayés en rouge » : le rouge est à ces lignes, pas au document.
        # Le champ nomme ce qui se colore ; ce que la phrase laissait deviner (« lé movais payeur ») n'ajoute rien.
        if any(m.get("grand") for m in siens) and not comprise.get("texte_plus_grand") and not lues.get("_affiche"):
            demande.pop("grand", None)  # « Plus gros, la date » : la date, pas la page.
        lues["_style_demande"] = {**demande, "mots": [*siens, *(m for m in demande.get("mots") or [] if not m.get("couleur"))]}
    if fmt == "docx" and (style_dans(messages[0] if messages else "") or {}).get("paysage"):
        comprise["paysage"] = True
    if comprise:
        lues[CLE_COMPRISE] = comprise
    arguments.update(lues)
    if deja_rendu and fmt in ("pptx", "docx", "pdf", "xlsx") and comprise.get("a_retirer"):
        from app.services.retouche.commun import cle as cle_du_texte
        from app.services.retouche.retrait_du_fil import retirer_les_citations

        # Un doublon peut avoir déjà disparu de la proposition. Ne jamais retirer le second.
        if contenu_precedent is None or cle_du_texte(contenu_precedent) == cle_du_texte(str(arguments.get("content") or "")):
            retirer_les_citations(arguments, fmt, messages[0] if messages else "")
    arguments[DEMANDE_LUE] = True
