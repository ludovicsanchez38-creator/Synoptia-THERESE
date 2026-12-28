"""
THÉRÈSE v2 - Email Response Generator

Génère des brouillons de réponse intelligents via LLM.
US-EMAIL-09
"""

import logging
import re
from typing import TYPE_CHECKING

from app.services.llm import get_llm_service
from app.services.user_profile import get_cached_profile

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class GenerationImpossible(RuntimeError):
    """La rédaction assistée a échoué, avec une cause dicible à l'utilisateur."""


# Causes reconnues, de la plus specifique a la plus generale. Le message dit ce
# qui s'est passe ET ce que l'utilisateur peut faire : un diagnostic sans issue
# ne vaut pas mieux qu'un silence.
_CAUSES_CONNUES: tuple[tuple[tuple[str, ...], str], ...] = (
    (
        ("api key", "unauthorized", "401", "invalid_api_key", "authentication"),
        "La clé d'API du fournisseur est refusée. Vérifie-la dans Paramètres, "
        "rubrique IA.",
    ),
    (
        ("does not support tools", "tool", "function calling"),
        "Le modèle choisi ne sait pas rédiger de réponse assistée. Choisis un "
        "autre modèle dans Paramètres, rubrique IA.",
    ),
    (
        ("timed out", "timeout", "deadline"),
        "Le modèle a mis trop de temps à répondre. Réessaie, ou choisis un "
        "modèle plus rapide.",
    ),
    (
        ("connection refused", "connect", "unreachable", "network", "dns"),
        "Impossible de joindre le fournisseur. Vérifie ta connexion, ou que "
        "ton serveur local est bien démarré.",
    ),
    (
        ("rate limit", "429", "quota", "insufficient_quota"),
        "Le fournisseur a refusé la demande : quota atteint. Réessaie plus "
        "tard, ou vérifie ton compte.",
    ),
    (
        ("context length", "too many tokens", "maximum context"),
        "Le message est trop long pour ce modèle. Choisis un modèle à plus "
        "grande fenêtre, ou réponds à un extrait.",
    ),
)


def cause_lisible(erreur_brute: str) -> str:
    """Traduit une erreur technique en phrase utile, sans rien laisser fuiter.

    L'erreur brute d'un fournisseur contient parfois une URL interne, un nom
    d'hote ou un fragment de cle. Elle n'est JAMAIS recopiee : seule une phrase
    ecrite d'avance remonte a l'ecran, le detail restant au journal.
    """
    minuscule = (erreur_brute or "").lower()

    for marqueurs, message in _CAUSES_CONNUES:
        if any(marqueur in minuscule for marqueur in marqueurs):
            return message

    return (
        "La rédaction assistée n'a pas abouti. Le détail est dans le journal "
        "de l'application ; tu peux réessayer ou changer de modèle dans "
        "Paramètres, rubrique IA."
    )


def build_email_system_prompt(
    user_name: str,
    user_role: str,
    user_company: str,
    tone: str = "formal",
    length: str = "medium",
    avec_intention: bool = False,
) -> str:
    """Construit le prompt système du générateur de réponses email.

    Extrait pour être testable (US-003). La consigne « ne mentionne jamais que
    tu es une IA » a été retirée (IA Act art. 50) ; la signature au nom de
    l'utilisateur et la protection des données CRM sont conservées.
    """
    tone_instructions = {
        "formal": "Ton professionnel et formel. Vouvoiement. Formules de politesse complètes.",
        "friendly": "Ton amical et décontracté. Tutoiement si approprié. Style direct et chaleureux.",
        "neutral": "Ton équilibré et courtois. Ni trop formel ni trop familier.",
    }
    length_instructions = {
        "short": "Réponse courte et concise (2-3 phrases maximum).",
        "medium": "Réponse de longueur moyenne (1 paragraphe).",
        "detailed": "Réponse détaillée et complète (2-3 paragraphes).",
    }

    if user_name:
        identite = f"de {user_name}"
        if user_role:
            identite += f", {user_role}"
        if user_company:
            identite += f" chez {user_company}"
        introduction = f"Tu es l'assistant email {identite}."
        signature = f"Signe toujours avec le nom de {user_name} (pas \"Assistant IA\")"
    else:
        introduction = "Tu es un assistant de rédaction d'emails."
        signature = "N'invente pas le nom ni l'organisation de l'expéditeur et ne signe pas à leur place."

    directives = (
        "- La section « Intention de la personne qui rédige » contient l’intention principale.\n"
        "- Rédige à partir de cette intention. Le courriel reçu et son historique servent de contexte.\n"
        "- Ne prends aucun engagement et n’ajoute aucun fait, prix ou créneau que la personne n’a pas demandé."
        if avec_intention else
        "- Réponds directement aux questions posées\n"
        "- Sois concret et actionnable\n"
        "- Propose des créneaux/dates si pertinent"
    )

    return f"""{introduction}

Tu rédiges des réponses professionnelles et pertinentes aux emails reçus.

{tone_instructions.get(tone, tone_instructions['neutral'])}
{length_instructions.get(length, length_instructions['medium'])}

Règles importantes :
- {signature}
{directives}
- Ne mentionne JAMAIS le score CRM, le stage commercial, les notes internes, les informations de pipeline, ni aucune donnée confidentielle issue du CRM dans ta réponse."""


class EmailResponseGenerator:
    """Génère des réponses emails via LLM."""

    @staticmethod
    async def generate_response(
        subject: str,
        from_name: str,
        from_email: str,
        body: str,
        tone: str = 'formal',  # formal | friendly | neutral
        length: str = 'medium',  # short | medium | detailed
        contact_context: str | None = None,
        thread_context: str | None = None,
        session: "AsyncSession | None" = None,
        intent: str | None = None,
    ) -> str:
        """
        Génère un brouillon de réponse.

        Args:
            subject: Sujet de l'email original
            from_name: Nom expéditeur
            from_email: Email expéditeur
            body: Contenu email original
            tone: Ton de la réponse (formal/friendly/neutral)
            length: Longueur (short/medium/detailed)
            contact_context: Contexte CRM du contact
            thread_context: Emails précédents du thread
            intent: Ce que l'utilisateur veut répondre, si précisé

        Returns:
            Brouillon de réponse en texte
        """
        # Récupérer profil utilisateur
        profile = get_cached_profile()
        if profile is None and session is not None:
            # B-394 (05/09/2026) : le préchargement au démarrage ne déchiffre
            # pas le profil (pas de prompt trousseau bloquant), donc sur un
            # poste au profil chiffré le cache reste vide jusqu'à la première
            # sauvegarde, et le brouillon partait signé « Ludo / Synoptïa »
            # chez une utilisatrice qui s'appelle Marie. Lecture de secours en
            # session, qui répare le cache au passage (même remède que le
            # statut de facturation en juillet).
            from app.services.user_profile import get_user_profile

            profile = await get_user_profile(session)

        user_name = (profile.name if profile else None) or ''
        user_company = (profile.company if profile else None) or ''
        user_role = (profile.role if profile else None) or ''

        # Prompt système (US-003 : sans consigne de dissimulation IA)
        intention = (intent or "").strip()
        system_prompt = build_email_system_prompt(
            user_name, user_role, user_company, tone, length, avec_intention=bool(intention)
        )

        # B-035. Le corps d'un e-mail reçu, son sujet et son expéditeur sont
        # des données TIERCES : elles entrent dans le prompt encadrées par
        # [Source: email]...[End email], et les marqueurs qu'elles portent
        # sont neutralisés — exactement ce que fait déjà _summarize_emails sur
        # le même contenu. Sans cette enveloppe, un faux [End email] placé
        # dans le corps sortait de l'encadrement et le reste du message était
        # lu comme une consigne.
        from app.services.prompt_security import get_prompt_security

        securite = get_prompt_security()
        message_recu = securite.sanitize_for_context(
            f"De : {from_name} ({from_email})\nSujet : {subject}\n\n{body}",
            source="email",
        )

        # Contexte additionnel
        additional_context = ""
        if contact_context:
            # Le CRM vient de la base de l'utilisateur, pas d'un tiers.
            additional_context += f"\n\nContexte CRM du contact :\n{contact_context}"
        if thread_context:
            # Même origine non fiable que le corps : même enveloppe.
            historique = securite.sanitize_for_context(thread_context, source="email")
            additional_context += f"\n\nHistorique de la conversation :\n{historique}"

        if intention:
            additional_context += f"\n\nIntention de la personne qui rédige :\n{intention}"

        # Prompt utilisateur
        user_prompt = f"""Email reçu :

{message_recu}
{additional_context}

Rédige une réponse appropriée en français."""

        # Appeler le LLM
        llm_service = get_llm_service()

        try:
            response = await llm_service.generate_content(
                prompt=user_prompt,
                system_prompt=system_prompt,
            )

            # Nettoyer la réponse (retirer signatures multiples, etc.)
            response_text = texte_de_courriel(response or "").strip()
            if not response_text:
                # B-461 (05/09/2026) : un flux vide (coupure, filtre de
                # contenu silencieux, modèle qui ne rend que du raisonnement)
                # devenait un brouillon réduit à « Cordialement, Marie ».
                raise GenerationImpossible(
                    "Le modèle n'a rendu aucun texte : réessaie, ou change de modèle dans les réglages."
                )

            # S'assurer qu'il y a une signature
            if user_name and user_name not in response_text:
                response_text += f"\n\nCordialement,\n{user_name}"

            from app.services.marquage_ia import TexteIA, provenance_service
            # Jamais str() ici : TexteIA est un str qui porte la provenance du
            # marquage IA, une conversion la perdrait. La variable annotée suffit
            # à mypy, qui voit les imports `app.` comme Any.
            brouillon: str = TexteIA(response_text, provenance_service(llm_service))
            return brouillon

        except GenerationImpossible:
            raise
        except Exception as e:
            # BUG-171. Ce bloc renvoyait un brouillon FABRIQUE (« Je reviens
            # vers vous rapidement ») avec un HTTP 200. L'utilisateur recevait
            # donc un texte qu'aucune IA n'avait ecrit, sans savoir que la
            # generation avait echoue — et pouvait l'envoyer tel quel a son
            # client.
            #
            # Entre un echec annonce et un faux succes, l'echec annonce est
            # toujours preferable. Le detail technique va au journal, la cause
            # traduite remonte a l'ecran.
            logger.warning("Generation de reponse email impossible : %s", e, exc_info=True)
            raise GenerationImpossible(cause_lisible(str(e))) from e


def build_new_email_system_prompt(
    user_name: str,
    user_role: str,
    user_company: str,
    tone: str = "formal",
    length: str = "medium",
) -> str:
    """Prompt système d'un nouveau mail (0.91, point 17 septies).

    Même base que la réponse assistée (ton, longueur, signature, protection des
    données CRM, aucun engagement inventé), adaptée à un mail qui ne répond à
    rien : la consigne de l'utilisateur est la seule source, et la première
    ligne porte l'objet pour remplir le champ du même nom.
    """
    base = build_email_system_prompt(
        user_name, user_role, user_company, tone, length, avec_intention=True
    )
    base = base.replace(
        "Tu rédiges des réponses professionnelles et pertinentes aux emails reçus.",
        "Tu rédiges un nouvel email, qui ne répond à aucun message reçu.",
    ).replace(
        "- Rédige à partir de cette intention. Le courriel reçu et son historique servent de contexte.",
        "- Rédige à partir de cette intention. La fiche du destinataire, si elle est fournie, sert de contexte.",
    )
    return (
        base
        + "\n- Première ligne : « Objet : » suivi d'un objet court. Puis une ligne vide, puis le corps du mail."
    )


_GRAS_RE = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_ITALIQUE_RE = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![\w*])")
_LIEN_RE = re.compile(r"(?<!!)\[([^\]\n]+)\]\((https?://[^\s)]+|mailto:[^\s)]+)\)")


def texte_de_courriel(texte: str) -> str:
    """0.93 : « soit **148 000 €** » partait tel quel chez le destinataire.

    Un mail part en texte simple : la mise en forme du modèle s'enlève, les mots, les
    listes et les adresses restent. Une étoile qui multiplie ou un nom_de_fichier ne bouge pas.

    0.94 : pas de grand blanc. Deux cents lignes vides après « Bonne journée » cachaient la suite du mail sous la carte."""
    lignes = []
    for ligne in (texte or "").splitlines():
        ligne = re.sub(r"^\s{0,3}#{1,6}\s+(?=\S)", "", ligne)
        lignes.append(re.sub(r"^(\s*)\*\s+(?=\S)", r"\1- ", ligne).rstrip())
    propre = re.sub(r"\n{4,}", "\n\n\n", re.sub(r"[ \t\u00a0\u2000-\u200a\u202f\u3000]{60,}", "  ", "\n".join(lignes)))
    propre = _GRAS_RE.sub(r"\2", propre)
    propre = _ITALIQUE_RE.sub(r"\1", propre)
    return _LIEN_RE.sub(lambda m: m[1] if m[1] == m[2].removeprefix("mailto:") else f"{m[1]} ({m[2].removeprefix('mailto:')})", propre)


_CLOTURE_DE_CODE = re.compile(r"^\s*```[\w-]*\s*$")
_PREAMBULE = re.compile(
    r"^(?:bien s[uû]r|voici|voil[aà]|here is|here's|sure|d'accord|ok)\b.*"
    r"\b(?:e-?mail|mail|courriel|message|brouillon|proposition|draft)\b.*:\s*$",
    re.IGNORECASE,
)
_LIGNE_OBJET = re.compile(
    r"^(?:objet|sujet|subject)(?:\s+(?:du|de l')\s*(?:mail|e-?mail|courriel|message))?\s*:\s*(.*)$",
    re.IGNORECASE,
)
_ETIQUETTE_CORPS = re.compile(
    r"^(?:corps|message|body|texte)(?:\s+du\s+(?:mail|e-?mail|courriel|message))?\s*:\s*$", re.IGNORECASE
)
_GUILLEMETS = "«»\"'“”‘’`"


def _sans_habillage(ligne: str) -> str:
    """Retire le gras, l'italique et les titres Markdown d'une ligne courte."""
    return ligne.strip().lstrip("#").strip().replace("**", "").replace("__", "").strip()


def separer_objet_et_corps(texte: str) -> tuple[str, str]:
    """Sépare l'objet du corps rendu par le modèle (relance du 07/12, 19h40).

    Les modèles habillent souvent leur sortie : « Voici le mail : » en tête,
    bloc de code autour, objet en gras ou entre guillemets, « Subject: »,
    étiquette « Corps : ». L'objet n'est cherché qu'en tête (après le
    préambule) : une phrase du corps qui commence par « Objet : » reste au
    corps. Sans ligne d'objet reconnue, tout le texte reste le corps, débarrassé
    des seuls habillages.
    """
    lignes = [ligne for ligne in (texte or "").strip().splitlines() if not _CLOTURE_DE_CODE.match(ligne)]

    def premiere_non_vide(depart: int) -> int:
        while depart < len(lignes) and not lignes[depart].strip():
            depart += 1
        return depart

    i = premiere_non_vide(0)
    if i < len(lignes) and _PREAMBULE.match(_sans_habillage(lignes[i])):
        i = premiere_non_vide(i + 1)

    objet = ""
    if i < len(lignes):
        trouve = _LIGNE_OBJET.match(_sans_habillage(lignes[i]))
        if trouve:
            objet = trouve.group(1).strip().strip(_GUILLEMETS).strip()
            i = premiere_non_vide(i + 1)
            if i < len(lignes) and _ETIQUETTE_CORPS.match(_sans_habillage(lignes[i])):
                i = premiere_non_vide(i + 1)

    corps = "\n".join(lignes[i:]).strip()
    return objet, corps


async def generate_new_email(
    intent: str,
    tone: str = "formal",
    length: str = "medium",
    recipients: list[str] | None = None,
    subject: str | None = None,
    contact_context: str | None = None,
    session: "AsyncSession | None" = None,
) -> tuple[str, str]:
    """Rédige un nouveau mail à partir d'une consigne. Rend (objet, corps).

    Le corps garde la provenance du marquage IA (TexteIA) comme la réponse
    assistée. Les échecs remontent en GenerationImpossible, cause lisible.
    """
    profile = get_cached_profile()
    if profile is None and session is not None:
        from app.services.user_profile import get_user_profile

        profile = await get_user_profile(session)
    user_name = (profile.name if profile else None) or ''
    user_company = (profile.company if profile else None) or ''
    user_role = (profile.role if profile else None) or ''

    system_prompt = build_new_email_system_prompt(user_name, user_role, user_company, tone, length)

    contexte = ""
    destinataires = [adresse.strip() for adresse in (recipients or []) if adresse and adresse.strip()]
    if destinataires:
        contexte += f"\n\nDestinataire(s) : {', '.join(destinataires)}"
    objet_saisi = (subject or "").strip()
    if objet_saisi:
        contexte += f"\n\nObjet déjà choisi par la personne (à garder) : {objet_saisi}"
    if contact_context:
        contexte += f"\n\nContexte CRM du destinataire :\n{contact_context}"

    user_prompt = f"""Intention de la personne qui rédige :
{intent.strip()}
{contexte}

Rédige ce nouvel email en français."""

    llm_service = get_llm_service()
    try:
        response = await llm_service.generate_content(prompt=user_prompt, system_prompt=system_prompt)
        objet, corps = separer_objet_et_corps(response or "")
        corps = texte_de_courriel(corps).strip()
        if not corps:
            raise GenerationImpossible(
                "Le modèle n'a rendu aucun texte : réessaie, ou change de modèle dans les réglages."
            )
        if user_name and user_name not in corps:
            corps += f"\n\nCordialement,\n{user_name}"
        from app.services.marquage_ia import TexteIA, provenance_service

        brouillon: str = TexteIA(corps, provenance_service(llm_service))
        return (objet_saisi or objet), brouillon
    except GenerationImpossible:
        raise
    except Exception as e:
        logger.warning("Redaction d'un nouveau mail impossible : %s", e, exc_info=True)
        raise GenerationImpossible(cause_lisible(str(e))) from e
