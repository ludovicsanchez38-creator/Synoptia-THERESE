"""0.92, réglages de l'accord de tâche tranchés par Ludo le 16/12 à 20 h 08
(carte val-2026-12-16-12) :

1. l'accord se propose aussi sur une page à lire ou un fichier à télécharger,
   et THÉRÈSE reprend seule après un oui donné en cours de tâche ;
2. un lien trouvé dans une page lue pendant la tâche se suit sans carte, à
   l'identique seulement ;
3. à 25 étapes, une carte propose 25 étapes de plus ;
(Réglage 5, les deux phrases d'échec : `test_092_phrases_d_echec.py`.)

Données inventées : une action fictive (« Fictiva »).
"""
import json

import app.routers.chat as chat
import pytest
from app.services import accord_de_tache
from app.services import workspace_tools as outils_de_travail
from app.services.llm import ToolCall
from app.services.tool_confirmations import cartes_du_fil, nouveau_tour, register_pending

from tests.test_092_accord_de_tache import (
    DEMANDE,
    FIL,
    FIN_OUTILS,
    MESSAGES_DIFFERES,
    TABLEAU,
    ModeleScenarise,
    _appel,
    _boucle,
    _brancher,
    _carte_de_recherche,
    _fil,
    _files_isolees,  # noqa: F401  (fixture automatique)
    _texte,
    registre_office,  # noqa: F401  (fixture)
)
from tests.test_092_accord_jointures import (
    CSV_URL,
    SITE,
    _reseau_joue,  # noqa: F401  (fixture)
)

OUTILS = ["generate_document", "send_email", "telecharger_donnees_web", "web_search", "browser_navigate"]


def _carte(nom: str, **arguments) -> str:
    return register_pending(nom, {
        **arguments, "_provenance_documents": "sans_document",
        "_web_messages": MESSAGES_DIFFERES, "_outils_du_tour": OUTILS,
    }, FIL)


async def _confirmer(client, cid: str, **en_plus) -> dict:
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL, **en_plus,
    })
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


class ModeleQuiLit(ModeleScenarise):
    """Décide de l'étape suivante d'après le dernier outil rendu."""

    def __init__(self, decider):
        super().__init__([])
        self.decider = decider

    async def continue_with_tool_results(self, context, *args, **kwargs):
        noms = ("assistant_content", "tool_calls", "tool_results", "tools")
        suite = {**dict(zip(noms[:len(args)], args, strict=False)), **kwargs}
        self.appels.append({"system": context.system_prompt, **suite})
        for evenement in self.decider(suite["tool_calls"], suite["tool_results"], len(self.appels)):
            yield evenement


# ---------------------------------------------------------------------------
# Réglage 1 : l'accord s'ouvre aussi sur une page ou un téléchargement
# ---------------------------------------------------------------------------


def test_les_cartes_de_page_et_de_telechargement_proposent_l_accord():
    _carte("telecharger_donnees_web", url=CSV_URL)
    _carte("browser_navigate", url=f"https://{SITE}/cours")
    register_pending("send_email", {"to": "a@exemple.fr", "subject": "s", "body": "b"}, FIL)
    cartes = {c["tool_name"]: c for c in cartes_du_fil(FIL)}
    assert cartes["telecharger_donnees_web"]["accord_tache_possible"] is True
    assert cartes["browser_navigate"]["accord_tache_possible"] is True
    assert "accord_tache_possible" not in cartes["send_email"]


@pytest.mark.asyncio
async def test_une_demande_qui_commence_par_un_telechargement_va_jusqu_au_classeur(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = ModeleQuiLit(lambda appels, resultats, n: (
        [_appel("generate_document", "doc000001", format="xlsx", title="Fictiva",
                content=f"## Cours\n\n[[telechargement:{CSV_URL}]]\n"), FIN_OUTILS]
        if appels[-1].name == "telecharger_donnees_web" else _texte("Le classeur est prêt.")))
    _brancher(monkeypatch, modele)
    cid = _carte("telecharger_donnees_web", url=CSV_URL)

    corps = await _confirmer(client, cid, accord_tache=True)

    assert _reseau_joue == [CSV_URL]
    assert not corps.get("confirmations"), corps
    assert corps["tache"] == {"faits": 2, "maximum": 25, "arretee": False}
    assert corps["skill_files"][0]["format"] == "xlsx"
    assert corps["result"].startswith("Le classeur est prêt.")
    # La reprise rend au modèle l'étape confirmée, avec le repère du téléchargement.
    assert f"[[telechargement:{CSV_URL}]]" in modele.appels[0]["tool_results"][0].result
    assert accord_de_tache.accord_du_fil(FIL) is None


@pytest.mark.asyncio
async def test_sans_l_accord_la_carte_de_telechargement_reste_celle_d_avant(client, monkeypatch, _reseau_joue):  # noqa: F811
    await _fil(client)
    modele = ModeleQuiLit(lambda *_: _texte("ne doit pas être appelé"))
    _brancher(monkeypatch, modele)
    corps = await _confirmer(client, _carte("telecharger_donnees_web", url=CSV_URL))
    assert _reseau_joue == [CSV_URL]
    assert modele.appels == []
    assert "tache" not in corps


def _decider_mail_puis_classeur(appels, resultats, n):
    dernier = appels[-1]
    if dernier.name == "generate_document":
        return _texte("Le classeur est prêt et le mail est parti.")
    if dernier.name == "send_email":
        if "Mail envoyé" in str(resultats[-1].result):
            return [_appel("generate_document", "doc000001", format="xlsx", title="Fictiva", content=TABLEAU),
                    FIN_OUTILS]
        return _texte("Je prépare le mail.")
    return [_appel("send_email", "mail00001", to="client@exemple.fr", subject="Cours", body="Voici."), FIN_OUTILS]


def _travail(monkeypatch, envoyes: list):
    vrai = outils_de_travail.execute_workspace_tool

    async def executer(nom, arguments, session, contexte=None, conversation_id=None):
        if nom == "send_email":
            envoyes.append(arguments)
            return json.dumps({"success": True, "message": "Mail envoyé."}, ensure_ascii=False)
        return await vrai(nom, arguments, session, contexte, conversation_id=conversation_id)

    monkeypatch.setattr(chat, "execute_workspace_tool", executer)

    async def tous_les_outils(session, outils):
        return list(outils)

    # Pas de compte de messagerie dans l'essai : l'outil de mail reste offert.
    monkeypatch.setattr(outils_de_travail, "outils_workspace_disponibles", tous_les_outils)


@pytest.mark.asyncio
async def test_apres_un_oui_en_cours_de_tache_therese_reprend_seule(client, monkeypatch, registre_office):  # noqa: F811
    await _fil(client)
    envoyes: list = []
    _travail(monkeypatch, envoyes)
    modele = ModeleQuiLit(_decider_mail_puis_classeur)
    _brancher(monkeypatch, modele)

    premiere = await _confirmer(client, _carte_de_recherche(outils=OUTILS), accord_tache=True)

    assert [c["tool_name"] for c in premiere["confirmations"]] == ["send_email"]
    assert envoyes == []  # le mail garde sa carte pendant la tâche
    assert "Si tu dis oui, je reprends la tâche" in premiere["result"]
    assert accord_de_tache.accord_du_fil(FIL) is None  # suspendue : rien ne tourne

    suite = await _confirmer(client, premiere["confirmations"][0]["confirmation_id"])

    assert len(envoyes) == 1
    assert not suite.get("confirmations"), suite
    assert suite["skill_files"][0]["format"] == "xlsx"  # créé sous le même accord, sans carte
    assert suite["tache"] == {"faits": 3, "maximum": 25, "arretee": False}
    assert "Le classeur est prêt et le mail est parti." in suite["result"]
    # La reprise rend toutes les étapes de la tâche : la recherche, puis le mail.
    assert [a.name for a in modele.appels[-2]["tool_calls"]] == ["web_search", "send_email"]
    assert accord_de_tache.accord_du_fil(FIL) is None


@pytest.mark.asyncio
async def test_la_reprise_n_elargit_rien(client, monkeypatch):
    await _fil(client)
    envoyes: list = []
    _travail(monkeypatch, envoyes)
    # Après le premier mail, le modèle en propose un second : il garde sa carte.
    modele = ModeleQuiLit(lambda appels, resultats, n: (
        [_appel("send_email", f"mail{n:05d}", to="autre@exemple.fr", subject="Encore", body="Re."), FIN_OUTILS]
        if appels[-1].name == "send_email" and "Mail envoyé" in str(resultats[-1].result)
        else _decider_mail_puis_classeur(appels, resultats, n)))
    _brancher(monkeypatch, modele)
    premiere = await _confirmer(client, _carte_de_recherche(outils=OUTILS), accord_tache=True)
    suite = await _confirmer(client, premiere["confirmations"][0]["confirmation_id"])
    assert len(envoyes) == 1
    assert [c["tool_name"] for c in suite["confirmations"]] == ["send_email"]


@pytest.mark.asyncio
async def test_un_non_en_cours_de_tache_la_clot(client, monkeypatch):
    await _fil(client)
    envoyes: list = []
    _travail(monkeypatch, envoyes)
    modele = ModeleQuiLit(_decider_mail_puis_classeur)
    _brancher(monkeypatch, modele)
    premiere = await _confirmer(client, _carte_de_recherche(outils=OUTILS), accord_tache=True)
    appels_avant = len(modele.appels)
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": premiere["confirmations"][0]["confirmation_id"], "approved": False,
        "conversation_id": FIL,
    })
    assert reponse.json()["status"] == "cancelled"
    assert envoyes == [] and len(modele.appels) == appels_avant
    assert accord_de_tache._suspendus == {}


@pytest.mark.asyncio
async def test_un_nouveau_message_empeche_la_reprise(client, monkeypatch):
    await _fil(client)
    envoyes: list = []
    _travail(monkeypatch, envoyes)
    modele = ModeleQuiLit(_decider_mail_puis_classeur)
    _brancher(monkeypatch, modele)
    nouveau_tour(FIL)
    premiere = await _confirmer(client, _carte_de_recherche(outils=OUTILS), accord_tache=True)
    appels_avant = len(modele.appels)
    nouveau_tour(FIL)  # la personne a écrit entre-temps
    suite = await _confirmer(client, premiere["confirmations"][0]["confirmation_id"])
    assert len(envoyes) == 1  # son oui envoie le mail, comme toute carte
    assert len(modele.appels) == appels_avant  # mais la tâche ne reprend pas
    assert "tache" not in suite


# ---------------------------------------------------------------------------
# Réglage 2 : un lien de page lue se suit sans carte, à l'identique seulement
# ---------------------------------------------------------------------------


PAGE = f"https://{SITE}/cours"
LIEN = f"https://{SITE}/exports/historique.csv"


@pytest.mark.asyncio
async def test_un_lien_d_une_page_lue_se_telecharge_sans_carte(client, _reseau_joue):  # noqa: F811
    from app.models.database import get_session_context

    accord = accord_de_tache.ouvrir(FIL, 0, [f"Lis {PAGE}"])
    accord.noter("browser_navigate", f"[Source: web]\nCours de Fictiva. Export : {LIEN}\n[End web]", False,
                 {"url": PAGE})
    async with get_session_context() as session:
        evenements, _ = await _boucle(
            [ToolCall(id="tel00001", name="telecharger_donnees_web", arguments={"url": LIEN})],
            ["telecharger_donnees_web"], accord=accord, compte=accord.compte, session=session)
    assert not [e for e in evenements if e["type"] == "confirmation_required"]
    assert _reseau_joue == [LIEN]


@pytest.mark.asyncio
async def test_un_lien_de_page_modifie_ou_hors_lecture_garde_sa_carte(client, _reseau_joue):  # noqa: F811
    accord = accord_de_tache.ouvrir(FIL, 0, [f"Lis {PAGE}"])
    accord.noter("browser_navigate", f"Export : {LIEN}", False, {"url": PAGE})
    appels = [
        ToolCall(id="tel00001", name="telecharger_donnees_web", arguments={"url": LIEN + "?d=Fictiva"}),
        ToolCall(id="nav00001", name="browser_navigate", arguments={"url": LIEN, "action": "fill",
                                                                    "selector": "#q", "value": "x"}),
        # Un lien de page ne sert pas une requête de recherche.
        ToolCall(id="web00001", name="web_search", arguments={"query": f"{LIEN} Fictiva"}),
    ]
    evenements, _ = await _boucle(appels, ["telecharger_donnees_web", "browser_navigate", "web_search"],
                                  accord=accord, compte=accord.compte)
    cartes = [e["confirmation"]["tool_name"] for e in evenements if e["type"] == "confirmation_required"]
    assert cartes == ["telecharger_donnees_web", "browser_navigate", "web_search"]
    assert _reseau_joue == []


def test_un_lien_d_un_fichier_telecharge_n_est_pas_un_lien_de_page():
    accord = accord_de_tache.ouvrir(FIL, 0, [DEMANDE])
    accord.noter("telecharger_donnees_web", f'{{"apercu": "{LIEN}"}}', False, {"url": CSV_URL})
    assert accord.motif_de_carte("telecharger_donnees_web", {"url": LIEN})


# ---------------------------------------------------------------------------
# Réglage 3 : à 25 étapes, une carte propose 25 étapes de plus
# ---------------------------------------------------------------------------


def _toujours_chercher(appels, resultats, n):
    return [_appel("web_search", f"web{n:05d}", query=f"Fictiva cours séance {n}"), FIN_OUTILS]


@pytest.mark.asyncio
async def test_a_25_etapes_une_carte_propose_25_de_plus(client, monkeypatch):
    await _fil(client)
    modele = ModeleQuiLit(_toujours_chercher)
    recherche = _brancher(monkeypatch, modele)

    premiere = await _confirmer(client, _carte_de_recherche(), accord_tache=True)

    assert recherche.await_count == 25
    carte = premiere["confirmations"][-1]
    assert carte["tool_name"] == accord_de_tache.POURSUIVRE
    assert carte["arguments"]["etapes"] == 25

    suite = await _confirmer(client, carte["confirmation_id"])

    assert recherche.await_count == 50  # le compte est reparti pour 25
    assert suite["tache"]["faits"] == 25
    assert suite["confirmations"][-1]["tool_name"] == accord_de_tache.POURSUIVRE
    assert "Déjà fait : 50 recherches sur le web." in suite["result"]


@pytest.mark.asyncio
async def test_non_a_25_de_plus_arrete_la_tache(client, monkeypatch):
    await _fil(client)
    modele = ModeleQuiLit(_toujours_chercher)
    recherche = _brancher(monkeypatch, modele)
    premiere = await _confirmer(client, _carte_de_recherche(), accord_tache=True)
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": premiere["confirmations"][-1]["confirmation_id"], "approved": False,
        "conversation_id": FIL,
    })
    assert reponse.json()["result"] == "La tâche s’arrête ici. Déjà fait : 25 recherches sur le web."
    assert recherche.await_count == 25


@pytest.mark.asyncio
async def test_la_poursuite_vient_d_un_geste_sur_la_carte_de_la_tache(client, monkeypatch):
    """Une carte de poursuite sans tâche suspendue (nouveau message entre-temps) ne relance rien."""
    await _fil(client)
    modele = ModeleQuiLit(_toujours_chercher)
    recherche = _brancher(monkeypatch, modele)
    premiere = await _confirmer(client, _carte_de_recherche(), accord_tache=True)
    nouveau_tour(FIL)
    suite = await _confirmer(client, premiere["confirmations"][-1]["confirmation_id"])
    assert suite["status"] == "cancelled"
    assert recherche.await_count == 25
