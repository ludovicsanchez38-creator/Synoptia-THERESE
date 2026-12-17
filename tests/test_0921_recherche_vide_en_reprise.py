"""0.92.1, vague de personas du 17/12 (D-15) : une tâche reprise s'arrêtait
sur une recherche de fichiers vide.

Constat (Mistral) : trente relevés téléchargés sous l'accord de tâche, la
carte « 25 étapes de plus », oui. Le modèle annonce « je vérifie si les
fichiers téléchargés sont lisibles », cherche dans les fichiers de
l'application, ne trouve rien, et la réponse s'arrête sur « Je n'ai trouvé
aucun fichier pour cette recherche. », sans classeur.

Cause établie ici : la boucle d'outils ne finit sur la phrase de recherche
vide que si aucun résultat exploitable n'a été obtenu dans la réponse. Une
reprise (après un oui sur une carte, après « 25 étapes de plus ») rend au
modèle les étapes déjà faites de la tâche, mais lançait la boucle avec un
compte de résultats vide : les téléchargements réussis ne comptaient pas,
et la première recherche vide fermait la tâche. La demande cite ses sources
(des adresses à télécharger) : ce n'est pas une création sans source, le
repli « crée avec des exemples » ne s'applique pas, et c'est voulu.

Données inventées.
"""
import json

import app.routers.chat as chat
import pytest
from app.services import accord_de_tache
from app.services.tool_confirmations import register_pending

from tests.test_092_accord_de_tache import (
    FIL,
    FIN_OUTILS,
    _appel,
    _brancher,
    _fil,
    _files_isolees,  # noqa: F401  (fixture automatique)
    _texte,
)
from tests.test_092_accord_jointures import (
    CSV_URL,
    _reseau_joue,  # noqa: F401  (fixture)
)
from tests.test_092_accord_reglages import ModeleQuiLit, _confirmer

DEMANDE = (
    "Voici les relevés de ventes de ma boutique. Télécharge-les et fais-moi un classeur "
    f"récapitulatif avec le total.\n{CSV_URL}"
)
OUTILS = ["telecharger_donnees_web", "search_files", "generate_document", "web_search"]
VIDE = chat._RECHERCHE_DE_FICHIERS_VIDE


def _carte(nom: str, **arguments) -> str:
    return register_pending(nom, {
        **arguments, "_provenance_documents": "sans_document",
        "_web_messages": [{"role": "user", "content": DEMANDE, "contient_documents": False}],
        "_outils_du_tour": OUTILS,
    }, FIL)


@pytest.fixture
def recherches_vides(monkeypatch):
    faites: list[dict] = []

    async def executer(nom, arguments, session, **_):
        assert nom == "search_files"
        faites.append(arguments)
        return json.dumps({"found": False, "total": 0, "documents": []})

    monkeypatch.setattr(chat, "execute_memory_tool", executer)
    return faites


def _chercher_puis_conclure(appels, resultats, n):
    if appels[-1].name == "search_files":
        return _texte("Le classeur récapitulatif est prêt.")
    return [_appel("search_files", f"fic{n:06d}", query="relevés de ventes"), FIN_OUTILS]


def test_la_demande_cite_ses_sources():
    """Le repli des créations sans source ne vaut pas ici, et c'est voulu."""
    from app.services.skills.intent_detector import demande_explicite_de_creation

    assert demande_explicite_de_creation(DEMANDE) is False


@pytest.mark.asyncio
async def test_apres_un_oui_une_recherche_vide_ne_clot_pas_la_tache(
    client, monkeypatch, recherches_vides, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = ModeleQuiLit(_chercher_puis_conclure)
    _brancher(monkeypatch, modele)

    corps = await _confirmer(client, _carte("telecharger_donnees_web", url=CSV_URL), accord_tache=True)

    assert _reseau_joue == [CSV_URL]
    assert len(recherches_vides) == 1
    assert VIDE not in corps["result"], corps["result"]
    # Le modèle a lu le résultat vide et a continué la tâche.
    assert len(modele.appels) == 2
    assert "Le classeur récapitulatif est prêt." in corps["result"]


@pytest.mark.asyncio
async def test_apres_25_etapes_de_plus_une_recherche_vide_ne_clot_pas_la_tache(
    client, monkeypatch, recherches_vides,
):
    """Le chemin de la trace : la limite, la carte de poursuite, puis la recherche vide."""
    await _fil(client)
    poursuivie: list[bool] = []

    def decider(appels, resultats, n):
        if appels[-1].name == "search_files":
            return _texte("Le classeur récapitulatif est prêt.")
        if poursuivie:
            return [_appel("search_files", f"fic{n:06d}", query="relevés de ventes"), FIN_OUTILS]
        return [_appel("web_search", f"web{n:05d}", query=f"ventes boutique relevé {n}"), FIN_OUTILS]

    modele = ModeleQuiLit(decider)
    _brancher(monkeypatch, modele)
    premiere = await _confirmer(client, register_pending("web_search", {
        "query": "ventes boutique", "_provenance_documents": "sans_document",
        "_web_messages": [{"role": "user", "content": DEMANDE, "contient_documents": False}],
        "_outils_du_tour": OUTILS,
    }, FIL), accord_tache=True)
    carte = premiere["confirmations"][-1]
    assert carte["tool_name"] == accord_de_tache.POURSUIVRE

    poursuivie.append(True)
    suite = await _confirmer(client, carte["confirmation_id"])

    assert len(recherches_vides) == 1
    assert VIDE not in suite["result"], suite["result"]
    assert "Le classeur récapitulatif est prêt." in suite["result"]


@pytest.mark.asyncio
async def test_sans_resultat_utile_la_recherche_vide_se_dit_encore(
    client, monkeypatch, recherches_vides, _reseau_joue,  # noqa: F811
):
    """Une reprise dont aucune étape n'a rien rapporté finit toujours sur la phrase."""
    from app.services import telechargement_web as tw

    async def echec(arguments, conversation_id=None, **_):
        return tw._refus("le serveur a répondu 404")

    monkeypatch.setattr(tw, "executer_telechargement", echec)
    await _fil(client)
    modele = ModeleQuiLit(_chercher_puis_conclure)
    _brancher(monkeypatch, modele)

    corps = await _confirmer(client, _carte("telecharger_donnees_web", url=CSV_URL), accord_tache=True)

    assert len(recherches_vides) == 1, corps
    assert len(modele.appels) == 1
    assert VIDE in corps["result"]
