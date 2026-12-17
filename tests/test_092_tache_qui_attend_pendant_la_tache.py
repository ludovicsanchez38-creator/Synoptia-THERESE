"""0.92, seconde vague de personas (défaut N-02) : une tâche née au même tour
qu'un téléchargement faisait encore dire « je n'ai pas d'outil pour créer une
tâche », avec un rendez-vous préparé à la place.

Constat (Mistral, DeepSeek) : après « Autoriser toute la tâche » sur le
téléchargement, la reprise ne rendait au modèle que les étapes faites. Son
propre appel à create_task n'y figurait plus, l'outil était retiré tant que
la carte attendait, et create_calendar_event restait offert : le modèle
concluait que l'outil manquait et proposait un rendez-vous en double, malgré
la consigne. Le moteur garantit désormais lui-même ce que la consigne
demandait.

Garanties de l'accord inchangées : la tâche garde sa carte, rien n'est créé
sans le clic de la personne.

Données inventées.
"""
import pytest
from app.services.tool_confirmations import cartes_du_fil, register_pending

from tests.test_092_accord_cartes_soeurs import _adresse, _demande
from tests.test_092_accord_de_tache import (
    FIL,
    FIN_OUTILS,
    _appel,
    _brancher,
    _fil,
    _files_isolees,  # noqa: F401  (fixture automatique)
    _texte,
    registre_office,  # noqa: F401  (fixture)
)
from tests.test_092_accord_jointures import _reseau_joue  # noqa: F401  (fixture)
from tests.test_092_accord_reglages import ModeleQuiLit, _confirmer

OUTILS_DU_TOUR = ["generate_document", "create_task", "create_calendar_event", "telecharger_donnees_web"]
DEMENTI = "Je n'ai pas d'outil pour créer une tâche dans le module Tâches : tu pourras la saisir directement."


def _modele_qui_substitue():
    """Fait comme les deux modèles de la vague : rendez-vous à la place, sinon démenti."""
    modele = None

    def decider(appels, resultats, n):
        dernier = appels[-1].name
        if dernier == "telecharger_donnees_web":
            return [_appel("generate_document", "doc000001", format="xlsx", title="Relevés",
                           content="| Jour | Cours |\n| --- | --- |\n| 1 | 10 |\n| 2 | 11 |\n"), FIN_OUTILS]
        offerts = {o["function"]["name"] for o in (modele.appels[-1]["tools"] or [])}
        if dernier == "generate_document" and "create_calendar_event" in offerts:
            return [_appel("create_calendar_event", "rdv000001", summary="Regarder les relevés",
                           start="2026-12-18T09:00:00", end="2026-12-18T09:30:00"), FIN_OUTILS]
        return _texte("Le classeur est prêt. " + DEMENTI)

    modele = ModeleQuiLit(decider)
    return modele


def _carte(nom: str, messages: list[dict], **arguments) -> str:
    return register_pending(nom, {
        **arguments, "_provenance_documents": "sans_document",
        "_web_messages": messages, "_outils_du_tour": OUTILS_DU_TOUR,
    }, FIL)


def _cartes(messages, *, tache: bool):
    telechargement = _carte("telecharger_donnees_web", messages, url=_adresse(1))
    if tache:
        _carte("create_task", messages, title="Regarder les relevés", due_date="2026-12-18")
    return telechargement


@pytest.mark.asyncio
async def test_la_tache_qui_attend_n_est_ni_dementie_ni_remplacee_par_un_rendez_vous(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = _modele_qui_substitue()
    _brancher(monkeypatch, modele)
    telechargement = _cartes(_demande(1), tache=True)

    corps = await _confirmer(client, telechargement, accord_tache=True)

    # Aucun rendez-vous en double : seule la carte de tâche reste.
    assert [c["tool_name"] for c in cartes_du_fil(FIL)] == ["create_task"]
    assert not corps.get("confirmations"), corps
    # La reprise rend au modèle son propre appel à create_task, en attente.
    reprise = modele.appels[0]
    attente = [(a, r) for a, r in zip(reprise["tool_calls"], reprise["tool_results"], strict=True)
               if a.name == "create_task"]
    assert len(attente) == 1, reprise["tool_calls"]
    assert attente[0][0].arguments.get("title") == "Regarder les relevés"
    assert "en attente de confirmation utilisateur" in attente[0][1].result
    assert all(not k.startswith("_") for k in attente[0][0].arguments)
    # Le démenti ne s'affiche pas ; le moteur dit que la tâche attend sa carte.
    assert "pas d'outil" not in corps["result"]
    assert "la saisir directement" not in corps["result"]
    assert "Le classeur est prêt." in corps["result"]
    assert "Une carte affichée plus haut attend encore ta validation" in corps["result"]


@pytest.mark.asyncio
async def test_sans_carte_de_tache_le_rendez_vous_reste_offert_et_le_texte_intact(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    """Témoin : sans carte qui attend, rien n'est retiré ni effacé."""
    await _fil(client)
    modele = _modele_qui_substitue()
    _brancher(monkeypatch, modele)
    telechargement = _cartes(_demande(1), tache=False)

    await _confirmer(client, telechargement, accord_tache=True)

    offerts = {o["function"]["name"] for o in (modele.appels[1]["tools"] or [])}
    assert "create_calendar_event" in offerts
    # Le rendez-vous garde sa carte (hors de l'accord).
    assert [c["tool_name"] for c in cartes_du_fil(FIL)] == ["create_calendar_event"]


def test_le_dementi_est_retire_et_le_reste_garde():
    from app.routers.chat import sans_dementi_des_cartes

    texte = ("Le classeur est prêt, avec 64 cours.\n\n" + DEMENTI
             + " Je n'ai pas de fonction pour créer une tâche (je peux seulement les lire).\n\n"
             "Les cours vont du 14/09 au 10/12.")
    nettoye = sans_dementi_des_cartes(texte, ["create_task"])
    assert "pas d'outil" not in nettoye and "pas de fonction" not in nettoye
    assert "Le classeur est prêt, avec 64 cours." in nettoye
    assert "Les cours vont du 14/09 au 10/12." in nettoye
    # Une phrase sur un autre sujet, ou sans carte qui attend, ne bouge pas.
    autre = "Je n'ai pas d'outil pour lire tes mails."
    assert sans_dementi_des_cartes(autre, ["create_task"]) == autre
    assert sans_dementi_des_cartes(DEMENTI, []) == DEMENTI
