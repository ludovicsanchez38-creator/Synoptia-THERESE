"""Catalogue NEUTRE des modèles LLM - la source unique (jalon 0.48).

Un seul endroit porte : les listes ordonnées par fournisseur (la TÊTE est
le frontier - c'est un choix ÉDITORIAL, relevé dans la documentation
officielle de chaque fournisseur à chaque release, PAS un choix
mécanique), la politique d'effort par modèle, et les recommandations de
sortie. Les quatre tables de llm.py, la liste UI de config.py et les
providers en DÉRIVENT - plus aucun modèle codé en dur ailleurs.

Relevé aux sources le 25/08/2026 (fiches modèles + guides reasoning des
cinq fournisseurs du Board, listes UI reprises du relevé 24/08 de la
0.43.4). N'importe JAMAIS llm.py (cycle) : l'enum vient de providers.base.

Politique d'effort - trois états par modèle :
- ``None`` (non envoyé) : support non vérifié dans la doc du fournisseur ;
- ``TEL_QUEL`` : le fournisseur accepte nos valeurs telles quelles ;
- une table de traduction : la demande logique (low..max) devient la
  valeur propre au modèle (plafond compris).
Un modèle INCONNU du catalogue est transmis tel quel quand le fournisseur
est dynamique (Ollama, ou inconnu) - le provider garde sa dégradation
gracieuse - et n'est PAS envoyé pour un fournisseur déclaré (prudence,
comportement historique conservé, OpenRouter notamment).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from app.services.providers.base import LLMProvider

# Sentinelle « transmis tel quel ».
TEL_QUEL = "tel_quel"

#: Fournisseurs dont les modèles sont découverts dynamiquement : un modèle
#: inconnu y est transmis tel quel (dégradation gracieuse côté provider).
_FOURNISSEURS_DYNAMIQUES = {"ollama"}


@dataclass(frozen=True)
class FicheModele:
    """La politique d'un modèle précis."""

    #: None = jamais envoyé ; TEL_QUEL = valeurs transmises telles quelles ;
    #: dict = traduction demande logique -> valeur émise (plafond inclus).
    effort: str | dict[str, str] | None = None
    max_tokens_recommande: int | None = None
    #: Fenêtre de contexte propre au modèle quand elle diffère de celle du fournisseur.
    context_window: int | None = None
    #: Plafond de sortie chiffré par le fournisseur. None : non sourcé.
    limite_sortie_fournisseur: int | None = None
    #: L'API accepte d'omettre max_tokens et le fournisseur ne chiffre pas de plafond.
    omettre_max_tokens: bool = False
    #: L'API refuse la température de THÉRÈSE : le paramètre n'est pas envoyé.
    temperature_refusee: bool = False


@dataclass(frozen=True)
class FicheFournisseur:
    provider: LLMProvider
    env_vars: tuple[str, ...]
    context_window: int
    #: Liste ordonnée - la TÊTE est le frontier (l'ordre EST la
    #: recommandation, contrat de la liste UI).
    modeles: tuple[str, ...]
    fiches: dict[str, FicheModele] = field(default_factory=dict)


# Traductions d'effort vérifiées aux sources (25/08/2026).
_EFFORT_ANTHROPIC = {"low": "low", "medium": "medium", "high": "high", "max": "max"}
_EFFORT_GROK_46 = {"low": "low", "medium": "medium", "high": "high", "max": "xhigh"}
_EFFORT_GROK_45 = {"low": "low", "medium": "medium", "high": "high", "max": "high"}
_EFFORT_GEMINI_3 = {"low": "LOW", "medium": "MEDIUM", "high": "HIGH", "max": "HIGH"}
_EFFORT_MISTRAL_MEDIUM = {"low": "high", "medium": "high", "high": "high", "max": "high"}

_ANTHROPIC_EFFORT_OK = FicheModele(effort=_EFFORT_ANTHROPIC)
# P-122 : Opus 5.5 accepte les cinq niveaux, xhigh compris (doc effort, 25/09/2026).
_EFFORT_ANTHROPIC_OPUS_55 = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "max"}

_EFFORT_GPT6 = {"low": "low", "medium": "medium", "high": "high", "xhigh": "xhigh", "max": "max"}

# Contrats des API relevés le 24/11/2026. La casse de thinkingLevel
# suit celle du chemin generateContent déjà utilisé.
_GEMINI_4 = FicheModele(
    effort=_EFFORT_GEMINI_3,
    max_tokens_recommande=65_536,
    context_window=1_048_576,
    limite_sortie_fournisseur=65_536,
)
_GEMINI_4_XHIGH = FicheModele(
    effort={**_EFFORT_GEMINI_3, "xhigh": "XHIGH", "max": "XHIGH"},
    max_tokens_recommande=65_536,
    context_window=1_048_576,
    limite_sortie_fournisseur=65_536,
)
_GPT_62 = FicheModele(context_window=1_050_000, limite_sortie_fournisseur=128_000)
_KIMI_K3 = FicheModele(
    effort={"low": "low", "medium": "high", "high": "high", "xhigh": "max", "max": "max"},
    context_window=1_048_576,
    limite_sortie_fournisseur=1_048_576,
)
_GLM_53_FLASH = FicheModele(
    effort={"max": "max"}, context_window=1_000_000, limite_sortie_fournisseur=128_000,
)
_DEEPSEEK_V4 = FicheModele(
    effort={"low": "low", "medium": "high", "high": "high", "xhigh": "high", "max": "max"},
    context_window=1_000_000,
    limite_sortie_fournisseur=384_000,
)

# Catalogue de secours et tarifs à l'usage relevés sur
# https://api.synthetic.new/openai/v1/models le 24/11/2026.
_CONTEXTES_SYNTHETIC = {
    "syn:large:text": 524_288,
    "syn:small:text": 196_608,
    "syn:large:vision": 524_288,
    "hf:moonshotai/Kimi-K3.1-Pro": 524_288,
    "hf:deepseek-ai/DeepSeek-V4.1-Flash-1017": 524_288,
    "hf:zai-org/GLM-5.3": 524_288,
    "hf:zai-org/GLM-5.3-Flash": 524_288,
    "hf:Qwen/Qwen3.8-27B": 262_144,
    "hf:openai/gpt-oss-120b": 131_072,
    "hf:zai-org/GLM-4.7-Flash": 196_608,
}
# https://api.synthetic.new/openai/v1/models, relevé du 26/11/2026.
_INKLING_SYNTHETIC = "hf:thinkingmachines/Inkling-2-Mini"
_SORTIE_SYNTHETIC = 65_536


def _sortie_recommandee_synthetic(contexte: int) -> int:
    """0.91 : le plafond publié, sans dépasser le quart de la fenêtre.

    Sans recommandation, LLMConfig gardait 4 096 et les longues réponses
    s'arrêtaient net (testeurs du 06/12/2026). prepare_context réserve
    max_tokens sur la fenêtre : le quart laisse les trois quarts à la
    conversation et aux pièces jointes des petits modèles.
    """
    return min(_SORTIE_SYNTHETIC, contexte // 4)


# Mistral 5 Flash et Nano, préversion publique du 17/12/2026. Fiches
# docs.mistral.ai/models/mistral-5-flash et mistral-5-nano : « Context
# window 1M », « Max output 256K », version « v 5.0 », deux identifiants
# chacun. 256K est lu 256 000, comme les autres plafonds « K » du catalogue.
# La page Reasoning ne cite aucun de ces identifiants : aucun effort envoyé.
# La fiche ne parle pas de température ; l'API réelle refuse 0.7 sur les
# quatre identifiants (17/12/2026) : « temperature is controlled by
# reasoning_effort for this model; omit it or use 1.0. » On l'omet.
# Ces modèles raisonnent sans qu'on le demande, et leur plafond de sortie
# couvre la réflexion et le texte. Essai réel du 18/12/2026 (tâche en
# plusieurs étapes, 59 réponses) : à 4 096 jetons, 12 finissaient en
# « length », dont 8 avec 4 095 jetons de réflexion et aucun texte. Le
# plafond par défaut suit celui des autres modèles qui raisonnent d'office.
PREVERSIONS_MISTRAL = ("mistral-5-0-flash", "mistral-5-flash", "mistral-5-0-nano", "mistral-5-nano")
_MISTRAL_5 = FicheModele(
    max_tokens_recommande=65_536,
    context_window=1_000_000,
    limite_sortie_fournisseur=256_000,
    temperature_refusee=True,
)

_FICHE_INKLING_SYNTHETIC = FicheModele(
    effort={"low": "low", "medium": "medium", "xhigh": "xhigh", "max": "xhigh"},
    max_tokens_recommande=_sortie_recommandee_synthetic(1_024_000),
    context_window=1_024_000,
    limite_sortie_fournisseur=_SORTIE_SYNTHETIC,
)

# Relevé de /openai/v1/models du 16/12/2026. Les niveaux d'effort des
# deux modèles ne sont pas documentés dans ce relevé.
_FLASH_1214_SYNTHETIC = "hf:deepseek-ai/DeepSeek-V4.1-Flash-1214"
_ERGO_SYNTHETIC = "hf:Amazon-FMR/Ergo"
_FICHE_SYNTHETIC_524K = FicheModele(
    max_tokens_recommande=_sortie_recommandee_synthetic(524_288),
    context_window=524_288,
    limite_sortie_fournisseur=_SORTIE_SYNTHETIC,
)
_LIBELLES_SYNTHETIC = {
    "syn:large:text": "Grand modèle texte (Synthetic)",
    "syn:small:text": "Petit modèle texte (Synthetic)",
    "syn:large:vision": "Grand modèle vision (Synthetic)",
    "syn:small:vision": "Petit modèle vision (Synthetic)",
    # Le formatage courant enlève les dates et confond les deux versions.
    "hf:deepseek-ai/DeepSeek-V4.1-Flash-1017": "DeepSeek V4.1 Flash (1017)",
    _FLASH_1214_SYNTHETIC: "DeepSeek V4.1 Flash (1214)",
}

CATALOGUE: dict[str, FicheFournisseur] = {
    "anthropic": FicheFournisseur(
        provider=LLMProvider.ANTHROPIC,
        env_vars=("ANTHROPIC_API_KEY",),
        context_window=200000,
        modeles=(
            # P-122 (Ludo, 25/09/2026) : « start with Claude Opus 5.5 for most
            # workloads » (platform.claude.com, relevé le 25/09/2026).
            "claude-opus-5-5",               # Le plus polyvalent (recommandé)
            "claude-fable-5-2",              # Puissance maximale
            "claude-fable-5-1",              # Génération précédente, toujours servie
            "claude-fable-5",                # Génération précédente, toujours servie
            "claude-opus-5",                 # Génération précédente
            "claude-sonnet-5-5",             # Équilibre vitesse/intelligence
            "claude-sonnet-5",               # Génération précédente
            "claude-haiku-5-5",              # Le plus rapide
            "claude-haiku-4-5-20251001",     # Génération précédente
            "claude-opus-4-8",               # Génération précédente
            "claude-opus-4-7",
            "claude-opus-4-6",
            "claude-sonnet-4-6",
        ),
        fiches={
            # Opus 5.5 : cinq niveaux, défaut medium, réflexion toujours active
            # (max_tokens couvre réflexion + texte), contexte 1 M, sortie 128 k.
            "claude-opus-5-5": FicheModele(
                effort=_EFFORT_ANTHROPIC_OPUS_55,
                max_tokens_recommande=64000,
                context_window=1_000_000,
            ),
            # Effort vérifié (ex-_EFFORT_PREFIXES d'anthropic.py + opus-5,
            # doc effort du 25/08 : opus-5 accepte low..max, défaut high).
            "claude-opus-5": FicheModele(
                effort=_EFFORT_ANTHROPIC, max_tokens_recommande=64000
            ),
            # Fable 5.1, Sonnet 5.5, Haiku 5.5 (09/10/2026) : cinq niveaux,
            # contexte 1 M, sortie synchrone 128 k. Le défaut documenté
            # (high, high, medium) n'est pas forcé : Auto n'envoie rien.
            "claude-fable-5-2": FicheModele(
                effort=_EFFORT_ANTHROPIC_OPUS_55,
                max_tokens_recommande=128_000,
                limite_sortie_fournisseur=128_000,
                context_window=1_000_000,
            ),
            "claude-fable-5-1": FicheModele(
                effort=_EFFORT_ANTHROPIC_OPUS_55,
                max_tokens_recommande=128_000,
                limite_sortie_fournisseur=128_000,
                context_window=1_000_000,
            ),
            "claude-sonnet-5-5": FicheModele(
                effort=_EFFORT_ANTHROPIC_OPUS_55,
                max_tokens_recommande=128_000,
                limite_sortie_fournisseur=128_000,
                context_window=1_000_000,
            ),
            "claude-haiku-5-5": FicheModele(
                effort=_EFFORT_ANTHROPIC_OPUS_55,
                max_tokens_recommande=128_000,
                limite_sortie_fournisseur=128_000,
                context_window=1_000_000,
            ),
            "claude-fable-5": _ANTHROPIC_EFFORT_OK,
            "claude-sonnet-5": _ANTHROPIC_EFFORT_OK,
            "claude-sonnet-4-6": _ANTHROPIC_EFFORT_OK,
            "claude-opus-4-8": _ANTHROPIC_EFFORT_OK,
            "claude-opus-4-7": _ANTHROPIC_EFFORT_OK,
            "claude-opus-4-6": _ANTHROPIC_EFFORT_OK,
            # haiku : pas d'effort (contrat 0.31 conservé).
        },
    ),
    "openai": FicheFournisseur(
        provider=LLMProvider.OPENAI,
        env_vars=("OPENAI_API_KEY",),
        context_window=200000,
        modeles=(
            "gpt-6.2-sol",       # Défaut OpenAI confirmé par Ludo le 25/11/2026
            "gpt-6.2-astra",     # Tâches complexes
            "gpt-6-sol",         # Choix historique P-122
            "gpt-6-astra",       # Puissance maximale, plus cher (P-057, Ludo 09/09/2026 ; contexte 1 050 000, sortie 128 000)
            "gpt-6-luna",        # Le plus économique de la génération 6
            # P-c18-m2 (09/10/2026) : après la tête. Les outils exigent Responses.
            "gpt-6.1-sol",
            # 26/10/2026 (Ludo) : remplace gpt-5.6-terra chez OpenAI.
            "gpt-6.1-terra",     # Équilibre intelligence/coût, génération 6.1
            "gpt-5.6-sol",       # Génération précédente
            "gpt-5.6-terra",     # Équilibre intelligence/coût
            "gpt-5.6-luna",      # Le plus économique de la génération 5.6
            "gpt-5.5",           # Génération précédente
            "gpt-5.5-pro",       # Réflexion longue
            "gpt-5.4-mini",      # Petit, rapide, bon marché
        ),
        fiches={
            # Pour Auto, THÉRÈSE laisse l'API choisir l'effort. Les GPT-6.2
            # refusent « none » (fiche OpenAI relue le 25/11/2026).
            "gpt-6.2-astra": _GPT_62,
            "gpt-6.2-sol": _GPT_62,
            # gpt-6-astra (doc du 10/09/2026) : reasoning.effort low/medium/high/
            # xhigh/max ; « none » n'est pas documenté, donc jamais envoyé.
            "gpt-6-astra": FicheModele(effort=_EFFORT_GPT6, context_window=1_050_000),
            # gpt-6-sol / gpt-6-luna : none, low, medium, high, xhigh, max
            # documentés (25/09/2026) : transmis tels quels.
            "gpt-6-sol": FicheModele(effort=TEL_QUEL, context_window=1_050_000),
            "gpt-6-luna": FicheModele(effort=TEL_QUEL, context_window=1_050_000),
            # gpt-6.1-sol (fiche du 09/10/2026) : low, medium, high, xhigh, max.
            # none et minimal sont refusés : absents de la table, donc jamais émis.
            "gpt-6.1-sol": FicheModele(
                effort=_EFFORT_GPT6,
                context_window=1_050_000,
                limite_sortie_fournisseur=128_000,
            ),
            # gpt-6.1-terra (fiche developers.openai.com du 26/10/2026) :
            # none, low, medium (défaut), high, xhigh, max : transmis tels quels.
            # Contexte 1 050 000 (entrée 922 000), sortie 128 000.
            "gpt-6.1-terra": FicheModele(
                effort=TEL_QUEL,
                context_window=1_050_000,
                limite_sortie_fournisseur=128_000,
            ),
            # Fiches 5.6 : none/low/medium/high/xhigh/max, transmis tel quel.
            "gpt-5.6-sol": FicheModele(effort=TEL_QUEL),
            "gpt-5.6-terra": FicheModele(effort=TEL_QUEL),
            "gpt-5.6-luna": FicheModele(effort=TEL_QUEL),
            # 5.5/5.4 : support non vérifié - RIEN n'est envoyé (contrat
            # 0.31, verrouillé par test_provider_effort).
        },
    ),
    "gemini": FicheFournisseur(
        provider=LLMProvider.GEMINI,
        env_vars=("GEMINI_API_KEY", "GOOGLE_API_KEY"),
        context_window=1000000,
        modeles=(
            "gemini-3.8-flash",           # Défaut dont les capacités sont chiffrées ici
            "gemini-4-hydrogen",
            "gemini-4-neon",
            "gemini-4-carbon",
            # Journal officiel API Gemini du 13/10/2026, vérifié par Syn.
            "gemini-4-argon",             # Ajout proposé, sans changer le défaut
            "gemini-3.7-flash",           # Génération précédente
            "gemini-3.1-pro-preview",     # Le seul Pro récent
            "gemini-3.6-flash",
            "gemini-3.5-flash",
            "gemini-3.5-flash-lite",      # Le plus économique
            "gemini-2.5-pro",             # Ancienne génération
            "gemini-2.5-flash",
        ),
        fiches={
            "gemini-4-hydrogen": _GEMINI_4_XHIGH,
            "gemini-4-neon": _GEMINI_4_XHIGH,
            "gemini-4-carbon": _GEMINI_4,
            "gemini-4-argon": _GEMINI_4,
            # thinkingLevel : Gemini 3+ seulement (erreur API sur les 2.x),
            # MAJUSCULES sur generateContent, pas de xhigh sur 3.7-flash.
            # 3.8 (09/10/2026) : low/medium/high, minimal = erreur, sortie 65 536,
            # contexte 1 048 576. max logique -> HIGH, jamais MINIMAL.
            "gemini-3.8-flash": FicheModele(
                effort=_EFFORT_GEMINI_3,
                max_tokens_recommande=65_536,
                limite_sortie_fournisseur=65_536,
                context_window=1_048_576,
            ),
            "gemini-3.7-flash": FicheModele(effort=_EFFORT_GEMINI_3),
            "gemini-3.6-flash": FicheModele(effort=_EFFORT_GEMINI_3),
            "gemini-3.5-flash": FicheModele(effort=_EFFORT_GEMINI_3),
            "gemini-3.5-flash-lite": FicheModele(effort=_EFFORT_GEMINI_3),
            "gemini-3.1-pro-preview": FicheModele(effort=_EFFORT_GEMINI_3),
            # 2.x : rien (thinkingConfig sur modèle sans thinking = erreur).
        },
    ),
    "mistral": FicheFournisseur(
        provider=LLMProvider.MISTRAL,
        env_vars=("MISTRAL_API_KEY",),
        context_window=256000,
        modeles=(
            # ID ÉPINGLÉ en tête : un alias -latest bouge silencieusement
            # et aveuglerait la sonde de dérive (design 0.48).
            # 17/12/2026 : Mistral 5 Flash devient le défaut. La fiche affiche
            # « v 5.0 » et deux identifiants sans dire lequel est l'alias ;
            # la tête est celui qui porte le numéro de version, comme
            # mistral-large-4-0 et mistral-medium-3-5 avant lui.
            "mistral-5-0-flash",      # Préversion publique, version 5.0 (recommandée)
            "mistral-5-flash",        # Préversion publique, même fiche
            "mistral-5-0-nano",       # Préversion publique, version 5.0, petit modèle
            "mistral-5-nano",         # Préversion publique, même fiche
            "mistral-large-4-0",      # Version épinglée, défaut jusqu'à la 0.92
            "mistral-medium-3-5",     # Déprécié, conservé pour les préférences
            "mistral-medium-latest",  # Pointeur perpétuel (choix utilisateur)
            "mistral-large-latest",   # Grand modèle, pointeur à jour
            "mistral-large-2512",     # Déprécié par Mistral, retrait le 30/04/2027
            "mistral-small-2603",     # Petit modèle
            # codestral-2508 : retiré par Mistral le 31/12/2026, voir MODELES_RETIRES.
            "ministral-8b-2512",      # Léger
            "ministral-3b-2512",      # Le plus petit
        ),
        fiches={
            **{
                modele: _MISTRAL_5
                for modele in PREVERSIONS_MISTRAL
            },
            "mistral-large-4-0": FicheModele(
                effort={"low": "low", "medium": "medium", "high": "high", "max": "high"},
                context_window=1_000_000,
                omettre_max_tokens=True,
            ),
            # Page Reasoning : seuls high/none documentés pour medium-3-5.
            "mistral-medium-3-5": FicheModele(effort=_EFFORT_MISTRAL_MEDIUM),
            "mistral-medium-latest": FicheModele(effort=_EFFORT_MISTRAL_MEDIUM),
            # Large 4 : contexte 1 M. La page raisonnement cite
            # mistral-large-4-0, pas cet identifiant : aucun effort envoyé.
            # Sortie non chiffrée : on n'invente pas de plafond fournisseur.
            # Chat Completions accepte l'absence de max_tokens.
            "mistral-large-4": FicheModele(
                context_window=1_000_000, omettre_max_tokens=True,
            ),
        },
    ),
    "grok": FicheFournisseur(
        provider=LLMProvider.GROK,
        env_vars=("XAI_API_KEY",),
        context_window=131072,
        modeles=(
            "grok-4.7",                      # Tête xAI, 09/10/2026
            "grok-4.6",                      # Génération précédente
            "grok-4.5",                      # Génération précédente
            "grok-4.3",                      # Économique, très grand contexte
            "grok-4.20-0309-reasoning",      # Raisonnement long
            "grok-4.20-0309-non-reasoning",  # Réponse directe
        ),
        fiches={
            # xhigh disponible depuis 4.6 (high = DÉFAUT, pas le max).
            "grok-4.6": FicheModele(effort=_EFFORT_GROK_46),
            # 4.7 : low/medium/high/xhigh. Pas de valeur API « max ».
            # Sortie « No text output limit » : aucun plafond fournisseur.
            # Chat Completions accepte l'absence de max_tokens.
            # Contexte 500 000. Fast hors API publique, non ajouté.
            "grok-4.7": FicheModele(
                effort=_EFFORT_GROK_46,
                context_window=500_000,
                omettre_max_tokens=True,
            ),
            # Plafond high sur 4.5 (contrat 0.31 conservé).
            "grok-4.5": FicheModele(effort=_EFFORT_GROK_45),
        },
    ),
    "glm": FicheFournisseur(
        provider=LLMProvider.GLM,
        env_vars=("GLM_API_KEY",),
        context_window=200000,
        modeles=(
            "glm-5.3", "glm-5.3-flash", "glm-5.3-flashx", "glm-5.2", "glm-5.1", "glm-5",
            "glm-5-turbo", "glm-4.7", "glm-4.7-flashx", "glm-4.7-flash",
        ),
        fiches={
            "glm-5.3": FicheModele(context_window=1_000_000, limite_sortie_fournisseur=128_000),
            "glm-5.2": FicheModele(context_window=1_000_000, limite_sortie_fournisseur=128_000),
            "glm-5.3-flash": _GLM_53_FLASH,
            "glm-5.3-flashx": _GLM_53_FLASH,
        },
    ),
    "kimi": FicheFournisseur(
        provider=LLMProvider.KIMI,
        env_vars=("KIMI_API_KEY",),
        context_window=1000000,
        modeles=(
            "kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed",
            "kimi-k2.7-code", "kimi-k2.7-code-highspeed", "kimi-k2.6", "kimi-k2.5",
        ),
        fiches={modele: _KIMI_K3 for modele in ("kimi-k3", "kimi-k3.1-pro", "kimi-k3.1-pro-highspeed")},
    ),
    "qwen": FicheFournisseur(
        provider=LLMProvider.QWEN,
        env_vars=("QWEN_API_KEY",),
        context_window=1000000,
        modeles=("qwen3.8-max", "qwen4-max", "qwen3.8-flash", "qwen3.7-plus", "qwen3.7-flash", "qwen3-coder-plus"),
        fiches={
            "qwen4-max": FicheModele(
                effort={"low": "low", "medium": "high", "high": "high", "xhigh": "xhigh", "max": "xhigh"},
                # Le fournisseur active la réflexion pour ce modèle.
                limite_sortie_fournisseur=262_144,
            ),
            "qwen3.8-flash": FicheModele(limite_sortie_fournisseur=128_000),
        },
    ),
    "minimax": FicheFournisseur(
        provider=LLMProvider.MINIMAX,
        env_vars=("MINIMAX_API_KEY",),
        context_window=200000,
        modeles=(
            "MiniMax-M3", "MiniMax-M3.1-Flash", "MiniMax-M2.7", "MiniMax-M2.7-highspeed",
            "MiniMax-M2.5", "MiniMax-M2.5-highspeed",
        ),
        fiches={
            "MiniMax-M3": FicheModele(context_window=1_000_000),
            "MiniMax-M3.1-Flash": FicheModele(effort=_EFFORT_GPT6, context_window=1_000_000),
        },
    ),
    "deepseek": FicheFournisseur(
        provider=LLMProvider.DEEPSEEK,
        env_vars=("DEEPSEEK_API_KEY",),
        context_window=128000,
        modeles=("deepseek-v4-pro", "deepseek-flash", "deepseek-v4-flash"),
        fiches={
            "deepseek-v4-pro": _DEEPSEEK_V4,
            "deepseek-flash": _DEEPSEEK_V4,
            "deepseek-v4-flash": _DEEPSEEK_V4,
        },
    ),
    # Revue 0.48 F1 : Infomaniak avait disparu du catalogue (l'enum, le
    # provider et l'API le proposaient toujours) - au redémarrage, la
    # préférence n'était plus reconnue et retombait sur Ollama.
    "infomaniak": FicheFournisseur(
        provider=LLMProvider.INFOMANIAK,
        env_vars=("INFOMANIAK_API_KEY",),
        context_window=128000,
        modeles=("mix",),
    ),
    "synthetic": FicheFournisseur(
        provider=LLMProvider.SYNTHETIC,
        env_vars=("SYNTHETIC_API_KEY",),
        context_window=131_072,
        modeles=(
            "syn:large:text",
            _INKLING_SYNTHETIC,
            "syn:small:text",
            "syn:large:vision",
            "syn:small:vision",
            "hf:moonshotai/Kimi-K3.1-Pro",
            "hf:deepseek-ai/DeepSeek-V4.1-Flash-1017",
            _FLASH_1214_SYNTHETIC,
            _ERGO_SYNTHETIC,
            "hf:zai-org/GLM-5.3",
            "hf:zai-org/GLM-5.3-Flash",
            "hf:Qwen/Qwen3.8-27B",
            "hf:openai/gpt-oss-120b",
            "hf:zai-org/GLM-4.7-Flash",
        ),
        fiches={
            **{
                modele: FicheModele(
                    effort={"low": "low", "medium": "medium", "high": "high", "max": "high"},
                    max_tokens_recommande=_sortie_recommandee_synthetic(contexte),
                    context_window=contexte,
                    limite_sortie_fournisseur=_SORTIE_SYNTHETIC,
                )
                for modele, contexte in _CONTEXTES_SYNTHETIC.items()
            },
            _INKLING_SYNTHETIC: _FICHE_INKLING_SYNTHETIC,
            "syn:small:vision": _FICHE_INKLING_SYNTHETIC,
            _FLASH_1214_SYNTHETIC: _FICHE_SYNTHETIC_524K,
            _ERGO_SYNTHETIC: _FICHE_SYNTHETIC_524K,
        },
    ),
    "perplexity": FicheFournisseur(
        provider=LLMProvider.PERPLEXITY,
        env_vars=("PERPLEXITY_API_KEY",),
        context_window=200000,
        modeles=("sonar-pro",),
    ),
    "openrouter": FicheFournisseur(
        provider=LLMProvider.OPENROUTER,
        env_vars=("OPENROUTER_API_KEY",),
        context_window=200000,
        # Découverte dynamique - cette liste n'est que le repli.
        modeles=(
            "anthropic/claude-sonnet-4.6", "stepfun/step-5", "inclusionai/lingsante-3.1-air-vl",
            "upstage/solar-mini-4-5",
            "anthropic/claude-opus-4.8",
            "openai/gpt-5.5", "google/gemini-3.1-pro-preview",
            "google/gemini-3.5-flash", "meta-llama/llama-4-maverick",
        ),
        fiches={
            # https://openrouter.ai/stepfun/step-5, 30/11/2026.
            "stepfun/step-5": FicheModele(
                context_window=1_000_000, limite_sortie_fournisseur=64_000,
            ),
            "inclusionai/lingsante-3.1-air-vl": FicheModele(
                context_window=131_072, limite_sortie_fournisseur=32_768,
            ),
            # https://openrouter.ai/upstage/solar-mini-4-5, 26/11/2026.
            "upstage/solar-mini-4-5": FicheModele(
                context_window=524_288, limite_sortie_fournisseur=131_072,
            ),
        },
    ),
    "ollama": FicheFournisseur(
        provider=LLMProvider.OLLAMA,
        env_vars=(),
        context_window=32000,
        # Découverte dynamique - tête = repli historique.
        modeles=("mistral-nemo",),
    ),
}

_FICHES_PAR_MODELE: dict[str, FicheModele] = {
    modele: fiche
    for fournisseur in CATALOGUE.values()
    for modele, fiche in fournisseur.fiches.items()
}

_FOURNISSEUR_PAR_MODELE: dict[str, str] = {
    modele: nom
    for nom, fournisseur in CATALOGUE.items()
    for modele in fournisseur.modeles
}


def frontier(fournisseur: str) -> str | None:
    """La tête de liste - le modèle recommandé du fournisseur."""
    fiche = CATALOGUE.get(fournisseur)
    return fiche.modeles[0] if fiche and fiche.modeles else None


# 0.91 (plan, point 3) : un modèle que le fournisseur retire sort du
# catalogue, et la préférence qui le visait bascule sur un modèle en service
# du même fournisseur (`reporter_les_modeles_retires` au démarrage, et à la
# lecture par `modele_en_service`). Le prix reste dans `token_tracker` pour
# l'historique.
MODELES_RETIRES: dict[str, str] = {
    # Retiré par Mistral le 31/12/2026. Le report choisi en 0.91 reste sur
    # Large 4.0 : le défaut Mistral 5 Flash est une préversion.
    "codestral-2508": "mistral-large-4-0",
}


def modele_en_service(modele: str | None, fournisseur: str | None = None) -> str | None:
    """Le modèle à utiliser : son remplaçant s'il est retiré, sinon lui-même."""
    if modele is None:
        return None
    # Deux noms chez Mistral pour la même version définitive. Ne pas
    # renommer un modèle local homonyme ni réécrire les profils sur disque.
    if modele == "mistral-large-4" and fournisseur in (None, "mistral"):
        return "mistral-large-4-0"
    return MODELES_RETIRES.get(modele, modele)


def modeles_ordonnes(fournisseur: str) -> list[str]:
    fiche = CATALOGUE.get(fournisseur)
    return list(fiche.modeles) if fiche else []


def resoudre_effort(
    modele: str,
    effort_demande: str | None,
    fournisseur: str | None = None,
) -> str | None:
    """LE résolveur unique : la valeur d'effort à émettre, ou None.

    Appelé par TOUTE création de LLMConfig (design 0.48) - les providers
    émettent le résultat dans leur syntaxe, sans table locale.
    """
    if not effort_demande:
        return None
    fiche = _FICHES_PAR_MODELE.get(modele)
    if fiche is None:
        if modele in _FOURNISSEUR_PAR_MODELE:
            # Modèle CONNU du catalogue mais sans politique vérifiée.
            return None
        origine = fournisseur or _FOURNISSEUR_PAR_MODELE.get(modele)
        if origine is None or origine in _FOURNISSEURS_DYNAMIQUES:
            # Inconnu et dynamique (Ollama) : transmis tel quel, le
            # provider garde sa dégradation gracieuse.
            return effort_demande
        return None
    if fiche.effort is None:
        return None
    if not isinstance(fiche.effort, dict):  # TEL_QUEL
        return effort_demande
    return fiche.effort.get(effort_demande)


def max_tokens_recommande(modele: str) -> int | None:
    fiche = _FICHES_PAR_MODELE.get(modele)
    return fiche.max_tokens_recommande if fiche else None


def limite_sortie_fournisseur(modele: str) -> int | None:
    """Plafond de sortie publié par le fournisseur, ou None s'il n'est pas chiffré."""
    fiche = _FICHES_PAR_MODELE.get(modele)
    if fiche is None:
        return None
    return fiche.limite_sortie_fournisseur


def temperature_refusee(modele: str) -> bool:
    """Vrai quand l'API du fournisseur refuse la température pour ce modèle."""
    fiche = _FICHES_PAR_MODELE.get(modele)
    return fiche is not None and fiche.temperature_refusee


def omettre_plafond_par_defaut(modele: str) -> bool:
    """Vrai quand l'API accepte d'omettre max_tokens et qu'aucun plafond n'est sourcé."""
    fiche = _FICHES_PAR_MODELE.get(modele)
    if fiche is None or fiche.limite_sortie_fournisseur is not None:
        return False
    return fiche.omettre_max_tokens


def fenetre_de_contexte(provider: str, model: str | None) -> int:
    """La fenêtre de contexte du modèle, sinon celle de son fournisseur.

    Revue Grok 0.70.0 : `prepare_context` coupait à la fenêtre du fournisseur
    (200 000 pour OpenAI) alors que gpt-6-astra en accepte 1 050 000."""
    fournisseur = CATALOGUE[provider]
    fiche = fournisseur.fiches.get(model or "")
    return fiche.context_window if fiche and fiche.context_window else fournisseur.context_window


def libelle_modele(modele: str) -> str:
    """Nom lisible dérivé de l'identifiant, partagé par les trois sélecteurs."""
    if modele in _LIBELLES_SYNTHETIC:
        return _LIBELLES_SYNTHETIC[modele]
    if modele.startswith("hf:"):
        # Un préfixe Synthetic transporte le fournisseur, pas le nom affiché.
        return libelle_modele(modele.removeprefix("hf:").split("/", 1)[-1])
    # Les espaces de noms connus ne font pas partie du nom. Un fournisseur
    # inconnu reste indiqué pour distinguer deux modèles natifs homonymes.
    prefixe, separateur, natif = modele.rpartition("/")
    espaces_connus = set(CATALOGUE) | {
        m.split("/", 1)[0] for fiche in CATALOGUE.values() for m in fiche.modeles if "/" in m
    }
    repere = f" ({prefixe})" if separateur and prefixe not in espaces_connus else ""
    # Les dates d'identifiant ne sont pas des décimales de version.
    texte = re.sub(r"-(?:\d{8}|\d{4})(?=-|$)", "", natif)
    texte = re.sub(r"(\d)-(\d+)(?=-|$)", r"\1.\2", texte)
    morceaux = texte.replace("-", " ").split()
    marques = {"kimi": "Kimi", "gpt": "GPT", "glm": "GLM", "qwen": "Qwen", "grok": "Grok",
               "minimax": "MiniMax", "deepseek": "DeepSeek"}
    rendu = " ".join(
        m.upper() if re.fullmatch(r"\d+(?:\.\d+)?b", m, re.IGNORECASE)
        else marques.get(m.lower(), m.capitalize()) for m in morceaux
    )
    nom = rendu.replace("GPT ", "GPT-", 1) if natif.startswith("gpt-") else rendu
    return nom + repere


def catalogue_pour_interface() -> dict[str, list[dict[str, str]]]:
    """Snapshot hors ligne régénérable : aucune seconde liste maintenue à la main."""
    return {nom: [{"id": modele, "name": libelle_modele(modele)} for modele in fiche.modeles]
            for nom, fiche in CATALOGUE.items() if nom != "ollama"}
