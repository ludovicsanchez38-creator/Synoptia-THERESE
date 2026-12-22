"""
THÉRÈSE v2 - Skill Intent Detector

Détecte automatiquement quel skill déclencher à partir du message utilisateur.
Supporte aussi la syntaxe explicite {{action: skill_id}}.

BUG-093 : les skills ne se déclenchaient que via l'UI guidée.
"""

import logging
import re

logger = logging.getLogger(__name__)

# Mapping mots-clés → skill_id
# Chaque entrée : (patterns_regex, skill_id, format_fichier)
SKILL_PATTERNS: list[tuple[list[str], str, str]] = [
    # PPTX - Présentations
    (
        [
            r"\b(?:power\s*point|pptx|présentation|diaporama|slides?)\b",
            r"\b(?:créer?|génér?er?|fai[st]|produi[st]|prépare)\b.*\b(?:présentation|slides?|diapo)\b",
            r"\b(?:présentation|slides?|diapo)\b.*\b(?:créer?|génér?er?|fai[st]|produi[st])\b",
        ],
        "pptx-pro",
        "pptx",
    ),
    # DOCX - Documents Word
    (
        [
            r"\b(?:document\s+word|docx|\.docx)\b",
            r"\b(?:créer?|génér?er?|fai[st]|produi[st]|rédige)\b.*\b(?:document|rapport|guide|procédure|compte.rendu)\b",
            r"\b(?:document|rapport|guide|procédure|compte.rendu)\b.*\b(?:créer?|génér?er?|fai[st]|produi[st]|rédige)\b",
        ],
        "docx-pro",
        "docx",
    ),
    # XLSX - Tableurs Excel
    (
        [
            r"\b(?:excel|xlsx|tableur|spreadsheet|\.xlsx)\b",
            r"\b(?:créer?|génér?er?|fai[st]|produi[st])\b.*\b(?:tableur|feuille\s+de\s+calcul|excel)\b",
        ],
        "xlsx-pro",
        "xlsx",
    ),
    # HTML - Pages web
    (
        [
            r"\b(?:page\s+web|html|site\s+web|landing\s+page)\b.*\b(?:créer?|génér?er?|fai[st])\b",
            r"\b(?:créer?|génér?er?|fai[st])\b.*\b(?:page\s+web|html|site|landing)\b",
        ],
        "html-pro",
        "html",
    ),
    # Email pro
    (
        [
            r"\b(?:rédige|écris|compose)\b.*\b(?:e-?mail|mail|courriel)\b",
            r"\b(?:e-?mail|mail|courriel)\b.*\b(?:professionnel|pro|formel)\b",
        ],
        "email-pro",
        "text",
    ),
    # Post LinkedIn
    (
        [
            r"\b(?:linkedin|post\s+linkedin)\b",
            r"\b(?:rédige|écris|compose|génère)\b.*\blinkedin\b",
        ],
        "linkedin-post",
        "text",
    ),
    # Proposition commerciale
    (
        [
            r"\b(?:proposition\s+commerciale|devis|offre\s+commerciale|propale)\b",
        ],
        "proposal-pro",
        "text",
    ),
]

# Syntaxe explicite {{action: skill_id}}
ACTION_PATTERN = re.compile(
    r"\{\{action\s*:\s*([a-zA-Z0-9_-]+)\s*\}\}",
    re.IGNORECASE,
)

# Le repli Excel propose une confirmation. Il ne réactive pas la détection
# générale par mots-clés, qui prenait les demandes de nommage pour des ordres.
_DEMANDE_TABLEUR = re.compile(
    r"^\s*(?:cr[ée]e|g[ée]n[èe]re|fais|produis)(?:[- ]moi)?\s+"
    r"(?:un|le|mon|ce)\s+(?:tableur|classeur|(?:tableau|fichier)\s+(?:excel|xlsx))\b",
    re.IGNORECASE,
)


_TABLEUR_DIFFERE = re.compile(
    r"\b(?:pour plus tard|sans (?:le )?(?:cr[ée]er|g[ée]n[ée]rer))\b", re.IGNORECASE,
)


def demande_explicite_de_tableur(message: str) -> bool:
    return bool(_DEMANDE_TABLEUR.match(message)) and not _TABLEUR_DIFFERE.search(message)


_MENTION_CLIENT_OU_FACTURE = re.compile(
    r"\b(?:annuaire|clients?|contacts?|coordonnées|crm|devis|factures?|fiches?)\b",
    re.IGNORECASE,
)


def demande_de_planning_excel_seul(message: str) -> bool:
    """Un planning dans un classeur ne crée pas de contact au nom d’une phase."""
    if _MENTION_CLIENT_OU_FACTURE.search(message):
        return False
    if re.match(r"^\s*mets\s+dans\s+(?:un|le)\s+classeur\s+excel\s+(?:un|le)\s+planning\b", message, re.IGNORECASE):
        return not _TABLEUR_DIFFERE.search(message)
    ouverture = _DEMANDE_TABLEUR.match(message)
    return bool(ouverture and not _TABLEUR_DIFFERE.search(message) and re.match(
        r"\s+(?:(?:excel|xlsx)\s+)?(?:de |pour (?:un |le )?)planning\b", message[ouverture.end():], re.IGNORECASE,
    ))


def demande_de_tableur_de_facturation_seul(message: str) -> bool:
    """Un classeur de facturation peut être demandé sans création dans les modules métier."""
    ouverture = _DEMANDE_TABLEUR.match(message)
    if ouverture is None or not demande_explicite_de_tableur(message):
        return False
    suite = message[ouverture.end():]
    return bool(
        re.match(r"\s+(?:(?:excel|xlsx)\s+)?de facturation\b", suite, re.IGNORECASE)
        and not _MENTION_CLIENT_OU_FACTURE.search(suite)
    )


# 0.90.2 (lot premiere, Camille) : une demande de création se suffit à
# elle-même. Une recherche vide faite par précaution ne doit pas clore le tour.
# Ancrée en tête de message (après une formule de politesse) ; dans le doute, non.
_OBJET_A_CREER = (
    r"(?:un|une|le|la|mon|ma|ce|cette|des)\s+(?:(?:nouveau|nouvelle|petit|petite|joli|jolie|beau|belle)\s+)?"
    r"(?:(?:tableur|classeur|tableau|fichier|document|power\s*point|pptx|docx|xlsx|pr[ée]sentation|"
    r"diaporama|note|compte[- ]rendu|courrier|lettre|rapport|"
    # 0.93 (Plateau, passe 2) : « Fais une affiche Word pour mon stand » n'était pas une création.
    r"word|excel|affiche(?:tte)?|flyer|tract|prospectus|plaquette|brochure|menu|carte de menu|[ée]tiquettes?|"
    r"planning|contrat|attestation|check-?list)\b"
    # « Un planning d'équipe en Excel », « une carte des vins Word » : le format dit que c'est un fichier.
    r"|(?!devis\b|factures?\b)[^\n.;:?!]{1,50}?\b(?:word|excel|power\s*point|pptx?|docx|xlsx|pdf)\b)"
)
# Une gérante écrit rarement à l'impératif sec : « Bonjour, peux-tu me faire
# un tableau… », « Je voudrais un courrier… », « J'ai besoin d'une note… ».
_POLITESSE = r"(?:(?:bonjour|bonsoir|salut|coucou|hello|merci|s['’]il te pla[iî]t|stp)\b[\s,!.]*)*"
_A_L_IMPERATIF = (
    r"(?:cr[ée]e|g[ée]n[èe]re|fais|produis|pr[ée]pare|r[ée]dige|[ée]labore|construis|[ée]cris)"
    r"(?:[- ](?:moi|nous))?\s+"
)
_A_L_INFINITIF = (
    r"(?:(?:peux|pourrais|veux|voudrais)[- ]tu|tu (?:peux|pourrais|veux)|est-ce que tu (?:peux|pourrais)"
    r"|merci de|il faudrait)\s+(?:(?:me|nous|bien)\s+|m['’])*"
    r"(?:cr[ée]er|g[ée]n[ée]rer|faire|produire|pr[ée]parer|r[ée]diger|[ée]laborer|construire)\s+"
)
_AU_SUBJONCTIF = (
    r"(?:je (?:voudrais|veux|souhaite)|j['’]aimerais) que tu\s+(?:(?:me|nous)\s+|m['’])?"
    r"(?:cr[ée]es|g[ée]n[èe]res|fasses|produises|pr[ée]pares|r[ée]diges|[ée]labores|construises)\s+"
)
_EN_BESOIN = (
    r"(?:(?:je (?:voudrais|veux|souhaite)|j['’]aimerais|il me (?:faut|faudrait))\s+"
    r"|j['’]ai besoin (?:d['’]|de\s+))"
)
_DEMANDE_DE_CREATION = re.compile(
    r"^\s*" + _POLITESSE
    + r"(?:" + _A_L_IMPERATIF + r"|" + _A_L_INFINITIF + r"|" + _AU_SUBJONCTIF + r"|" + _EN_BESOIN + r")"
    + _OBJET_A_CREER,
    re.IGNORECASE,
)
# Lire, retrouver ou résumer une source existante n'est pas créer.
_DEMANDE_SUR_UNE_SOURCE = re.compile(
    r"r[ée]sum|synth[èe]se|\bretrouve|\bouvre|\brelis|\blis\b|\breprend|\bque dit"
    r"|\bà partir d|\bd'apr[èe]s\b|\ben te basant|\ben t'appuyant|\bdepuis (?:mon|ma|le|la|ce|cette)\b",
    re.IGNORECASE,
)


def demande_explicite_de_creation(message: str) -> bool:
    """Classeur, document ou présentation à créer, sans fichier source à lire."""
    if not isinstance(message, str) or _DEMANDE_SUR_UNE_SOURCE.search(message):
        return False
    return demande_explicite_de_tableur(message) or (
        bool(_DEMANDE_DE_CREATION.match(message))
        and not re.search(r"\b(?:pour plus tard|sans (?:le )?(?:cr[ée]er|g[ée]n[ée]rer))\b",
                          message, re.IGNORECASE)
    )


def parse_action_syntax(message: str) -> tuple[str | None, str]:
    """
    Parse la syntaxe {{action: skill_id}} dans le message.

    Returns:
        Tuple (skill_id ou None, message nettoyé sans le tag {{action}})
    """
    match = ACTION_PATTERN.search(message)
    if match:
        skill_id = match.group(1).strip()
        # Retirer le tag du message
        clean_message = ACTION_PATTERN.sub("", message).strip()
        logger.info(f"Action explicite détectée : {{{{action: {skill_id}}}}}")
        return skill_id, clean_message
    return None, message


def detect_skill_intent(message: str) -> tuple[str | None, str | None]:
    """
    Détecte automatiquement le skill à déclencher depuis le message.

    Returns:
        Tuple (skill_id ou None, format_fichier ou None)
    """
    message_lower = message.lower()

    for patterns, skill_id, file_format in SKILL_PATTERNS:
        for pattern in patterns:
            if re.search(pattern, message_lower):
                logger.info(f"Skill auto-détecté : {skill_id} (pattern: {pattern})")
                return skill_id, file_format

    return None, None


def resolve_skill_from_message(
    message: str,
    explicit_skill_id: str | None = None,
) -> tuple[str | None, str | None, str]:
    """
    Résout le skill à utiliser, avec priorité :
    1. skill_id explicite (passé par l'UI)
    2. syntaxe {{action: skill_id}}
    3. détection automatique par mots-clés

    Returns:
        Tuple (skill_id, file_format, message nettoyé)
    """
    # 1. Explicite (depuis l'UI guided prompts)
    if explicit_skill_id:
        return explicit_skill_id, None, message

    # 2. Syntaxe {{action: ...}}
    action_skill_id, clean_message = parse_action_syntax(message)
    if action_skill_id:
        return action_skill_id, None, clean_message

    # 3. SUPPRIMÉ (BUG-137, 11/07/2026) : la détection automatique par
    # mots-clés (detect_skill_intent) forçait une génération de fichier sur
    # des phrases ordinaires (« crée un document nommé X » = l'utilisateur
    # voulait NOMMER, pas produire). Règle produit posée avec Dr_logic :
    # effet de bord = demande explicite ({action: produire}, {{action:}},
    # sélecteur UI, ou outil generate_document au jugement du modèle).
    return None, None, message


def resolve_action_agent_from_message(
    message: str,
) -> tuple[str | None, str]:
    """
    Detecte si le message contient {{action: xxx}} pointant vers un action agent.

    Returns:
        Tuple (agent_id ou None, message nettoye)
    """
    match = ACTION_PATTERN.search(message)
    if not match:
        return None, message

    candidate_id = match.group(1).strip()

    # Verifier si c'est un action agent (pas un skill)
    try:
        from app.services.action_agents import get_agent_definitions

        defs = get_agent_definitions()
        if candidate_id in defs:
            clean_message = ACTION_PATTERN.sub("", message).strip()
            logger.info(f"Action agent detecte : {{{{action: {candidate_id}}}}}")
            return candidate_id, clean_message
    except Exception as e:
        logger.debug("Impossible de verifier les action agents : %s", e)

    return None, message
