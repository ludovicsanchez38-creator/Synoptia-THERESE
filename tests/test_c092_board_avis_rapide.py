"""Avis rapide, D4 et D5. De la route 0.91 aux adaptateurs des fournisseurs."""

import json
from contextlib import AsyncExitStack
from unittest.mock import AsyncMock, Mock

import pytest
import pytest_asyncio
from app.services import board, token_tracker
from app.services.consentements import TEXT_VERSION, enregistrer_accord
from app.services.llm import LLMConfig, LLMProvider, LLMService
from app.services.token_tracker import CHEMIN_DES_LIMITES, TokenLimits, TokenTracker
from app.services.web_search import SearchResponse, SearchResult

from tests.doubles_board import AVIS, CHER, HORS_GRILLE, SYNTHESE, VIDE_LENGTH, DoubleBoard

pytestmark = pytest.mark.asyncio
QUESTION = "Proposer un atelier le samedi matin ?"
DEMANDE = {"question": QUESTION, "advisors": ["analyst"]}
MODELE = "mistral-large-latest"
TEMOIN = "essai-transport-plafonds"


@pytest.fixture
def traceur(monkeypatch):
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.set_limits(TokenLimits())
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    return compteur


@pytest_asyncio.fixture
async def preparer(client, monkeypatch, traceur, caplog):
    """Le transport HTTP est celui de la phase 0. L'accord reste obligatoire."""
    async with AsyncExitStack() as pile:
        async def installer(*reponses, local=False, synthese=MODELE, recherche=None):
            double = DoubleBoard(*reponses)
            transport = await pile.enter_async_context(double.client())
            monkeypatch.setattr("app.services.http_client.get_http_client", AsyncMock(return_value=transport))
            fournisseur = LLMProvider.OLLAMA if local else LLMProvider.MISTRAL
            if not local:
                enregistrer_accord("llm", "board", True, TEXT_VERSION, [
                    "question", "contexte utile", "profil local utile", "résultats web",
                ])
            principal = LLMService(LLMConfig(
                provider=fournisseur, model="local:8b" if local else synthese,
                api_key=None if local else TEMOIN,
            ))
            monkeypatch.setattr(board, "get_llm_service", lambda: principal)
            monkeypatch.setattr("app.services.llm._get_api_key_from_db", lambda nom: TEMOIN if nom == "mistral" else None)
            monkeypatch.setattr(board, "fournisseurs_avec_cle", lambda: [] if local else ["mistral"])
            monkeypatch.setattr(board, "modeles_du_board", AsyncMock(return_value=[MODELE, HORS_GRILLE]))
            if recherche is None:
                monkeypatch.setattr(board.BoardService, "_search_web_for_context", AsyncMock(return_value=""))
            else:
                monkeypatch.setattr(board, "get_web_search_service", lambda: Mock(search=recherche))
            return double
        yield installer
    assert TEMOIN not in caplog.text


async def _lancer(client, **options):
    rep = await client.post("/api/board/deliberate", json={**DEMANDE, **options})
    assert rep.status_code == 200
    assert TEMOIN not in rep.text
    return [json.loads(ligne[6:]) for ligne in rep.text.splitlines() if ligne.startswith("data: ")]


async def _relire(client, fil):
    assert fil[-1]["type"] == "done", fil[-1]
    rep = await client.get("/api/board/decisions/" + fil[-1]["content"])
    assert rep.status_code == 200
    assert TEMOIN not in rep.text
    return rep.json()


@pytest.mark.parametrize(("cas", "annonce"), [
    ("indisponible", "La recherche web est indisponible."),
    ("exception", "La recherche web est indisponible."),
    ("vide", "La recherche web n’a donné aucun résultat."),
    ("illisible", "Impossible de transmettre les résultats web aux conseillers."),
    ("inutilisable", "Impossible de transmettre les résultats web aux conseillers."),
])
async def test_recherche_web_sans_source_n_empeche_pas_les_avis(
    client, preparer, monkeypatch, cas, annonce,
):
    detail = "panne-technique-temoin"
    resultats = []
    if cas in ("illisible", "inutilisable"):
        from app.services.prompt_security import get_prompt_security

        resultats = [SearchResult("Atelier", "https://exemple.test", detail)]
        filtrer = Mock(side_effect=ValueError(detail)) if cas == "illisible" else Mock(return_value=" ")
        monkeypatch.setattr(get_prompt_security(), "sanitize_for_context", filtrer)
    recherche = AsyncMock(return_value=SearchResponse(
        QUESTION, resultats, len(resultats), indisponible=cas == "indisponible", raison=detail,
    ))
    if cas == "exception":
        recherche.side_effect = TimeoutError(detail)
    double = await preparer(AVIS, SYNTHESE, recherche=recherche)
    fil = await _lancer(client)
    decision = await _relire(client, fil)
    recherche.assert_awaited_once_with(QUESTION, max_results=5)
    assert len(double.appels) == 2 and len(decision["opinions"]) == 1
    assert [e["content"] for e in fil if e["type"] == "web_search_done"] == [annonce]
    assert decision["web_sources"] == []
    assert detail not in str((fil, decision, double.appels))
    assert annonce not in str(double.appels)


async def test_recherche_web_avec_source_transmise_puis_relue(client, preparer):
    source = SearchResult("Atelier", "https://exemple.test", "Ouvert le samedi matin.")
    recherche = AsyncMock(return_value=SearchResponse(QUESTION, [source], 1))
    double = await preparer(AVIS, SYNTHESE, recherche=recherche)
    fil = await _lancer(client)
    decision = await _relire(client, fil)
    fin, = [e for e in fil if e["type"] == "web_search_done"]
    assert "caractères de contexte web" in fin["content"]
    assert source.snippet in str(double.appels[0].messages)
    assert decision["web_sources"] == [
        {"title": source.title, "url": source.url, "snippet": source.snippet},
    ]


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
async def test_plafond_avant_toute_requete(client, preparer, traceur, champ, motif):
    double = await preparer(AVIS, SYNTHESE)
    traceur.set_limits(TokenLimits(**{champ: 0.01}))
    traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    fil = await _lancer(client)
    assert not double.journal
    assert not board.BoardService._search_web_for_context.called
    assert fil[-1]["type"] == "error"
    assert motif in fil[-1]["content"] and CHEMIN_DES_LIMITES in fil[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("conseillers", [["analyst"], ["analyst", "strategist", "devil", "visionary"]])
async def test_avis_cher_ni_synthese_ni_nouvelle_vague_ni_partiel(client, preparer, traceur, conseillers):
    # Le plafond se règle sous le prix d'un seul avis cher, quel que soit le
    # modèle de la place Mistral : avec Mistral 5 Flash, cet avis coûte environ
    # 0,03 USD, et un plafond à 0,05 laissait partir une seconde requête.
    double = await preparer(CHER, CHER, AVIS, AVIS, SYNTHESE)
    traceur.set_limits(TokenLimits(daily_budget_usd=0.02))
    fil = await _lancer(client, advisors=conseillers)
    assert 1 <= len(double.appels) <= min(2, len(conseillers))
    assert traceur.get_daily_usage()["cost_eur"] >= 0.02
    assert fil[-1]["type"] == "error" and "Plafond du jour atteint" in fil[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []


async def test_hors_grille_averti_avant_puis_retrouve_sans_faux_zero(client, preparer):
    double = await preparer(AVIS, SYNTHESE, synthese=HORS_GRILLE)
    carte = (await client.get("/api/board/fournisseurs")).json()
    assert not double.journal
    assert carte["synthese_modele"] == HORS_GRILLE and carte["synthese_tarif_connu"] is False
    fournisseur, = carte["disponibles"]
    assert fournisseur["tarif_connu"] is True
    assert {m["id"]: m["tarif_connu"] for m in fournisseur["modeles"]} == {MODELE: True, HORS_GRILLE: False}
    fil = await _lancer(client, modeles={"analyst": HORS_GRILLE})
    decision = await _relire(client, fil)
    assert [r.modele for r in double.appels] == [HORS_GRILLE, HORS_GRILLE]
    for evenement in (e for e in fil if e["type"] in ("advisor_done", "synthesis_chunk")):
        assert evenement["cost_eur"] is None and evenement["tarif_connu"] is False
    for usage in (decision["opinions"][0], decision["synthesis_usage"]):
        assert usage["tarif_connu"] is False
        assert usage["cost_eur"] is None
        assert usage["input_tokens"] == AVIS.entree


async def test_panne_du_releve_conserve_l_avis_et_la_synthese(client, preparer, monkeypatch):
    double = await preparer(AVIS, SYNTHESE)
    monkeypatch.setattr(board.BoardService, "_track_usage", Mock(side_effect=RuntimeError("panne")))
    decision = await _relire(client, await _lancer(client))
    assert len(double.appels) == 2
    assert decision["opinions"][0]["content"] == AVIS.texte
    for usage in (decision["opinions"][0], decision["synthesis_usage"]):
        assert usage["cost_eur"] is None and usage["tarif_connu"] is False


@pytest.mark.parametrize("local", [True, False])
async def test_un_controle_par_envoi_y_compris_la_synthese(client, preparer, traceur, monkeypatch, local):
    double = await preparer(AVIS, SYNTHESE, local=local)
    controle = Mock(wraps=traceur.check_limits)
    monkeypatch.setattr(traceur, "check_limits", controle)
    mode = "sovereign" if local else "cloud"
    fil = await _lancer(client, mode=mode)
    decision = await _relire(client, fil)
    avis, synthese = [e for e in fil if e["type"] in ("advisor_done", "synthesis_chunk")]
    for evenement, mesure in [(avis, decision["opinions"][0]), (synthese, decision["synthesis_usage"])]:
        assert evenement["cost_eur"] == mesure["cost_eur"]
        assert evenement["tarif_connu"] is True
    assert len(double.appels) == 2
    envois = [c.kwargs for c in controle.call_args_list if c.kwargs.get("model")]
    assert [(c["model"], c["local"]) for c in envois] == [(r.modele, local) for r in double.appels]
    for usage in (decision["opinions"][0], decision["synthesis_usage"]):
        assert usage["tarif_connu"] is True
        assert usage["cost_eur"] == (0 if local else traceur.estimate_cost(usage["model"], AVIS.entree, AVIS.sortie))
    assert len(traceur.get_usage_history(conversation_id="board")) == 2


async def test_pas_de_seconde_chance_sur_un_avis_vide_mais_paye(client, preparer, traceur):
    double = await preparer(VIDE_LENGTH)
    fil = await _lancer(client)
    assert len(double.appels) == 1
    assert "La délibération est incomplète" in fil[-1]["content"]
    assert traceur.get_daily_usage()["output_tokens"] == VIDE_LENGTH.sortie
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("source", ["historique", "export", "compteur"])
@pytest.mark.parametrize("conseiller,animatrice", [
    (HORS_GRILLE, HORS_GRILLE), (HORS_GRILLE, MODELE), (MODELE, HORS_GRILLE),
])
async def test_tarifs_retrouves(client, preparer, source, conseiller, animatrice):
    double = await preparer(AVIS, SYNTHESE, synthese=animatrice)
    fil = await _lancer(client, modeles={"analyst": conseiller})
    assert fil[-1]["type"] == "done"
    identifiant = fil[-1]["content"]
    if source == "compteur":
        reponse = await client.get("/api/escalation/usage/history?conversation_id=board")
        assert reponse.status_code == 200 and reponse.json()["count"] == 2
        mesures = reponse.json()["history"]
    else:
        if source == "historique":
            ligne, = (await client.get("/api/board/decisions")).json()
            assert ligne["id"] == identifiant
            reponse = await client.get("/api/board/decisions/" + ligne["id"])
            decision = reponse.json()
        else:
            reponse = await client.get("/api/data/export")
            decision, = reponse.json()["board_decisions"]
        assert reponse.status_code == 200 and decision["id"] == identifiant
        avis, = decision["opinions"]
        synthese = decision["synthesis_usage"]
        # La colonne synthesis_usage est encore du JSON texte dans l’export 0.91.
        mesures = [avis, json.loads(synthese) if isinstance(synthese, str) else synthese]
    assert TEMOIN not in reponse.text
    assert len(double.appels) == len(mesures) == 2
    assert sorted(m["model"] for m in mesures) == sorted(r.modele for r in double.appels)
    assert sum(m["model"] == HORS_GRILLE for m in mesures) == [conseiller, animatrice].count(HORS_GRILLE)
    for mesure in mesures:
        if mesure["model"] == HORS_GRILLE:
            assert mesure["cost_eur"] is None
            assert mesure["tarif_connu"] is False
        else:
            assert mesure["cost_eur"] > 0
            assert mesure["tarif_connu"] is True


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
async def test_dix_centimes_deja_payes_bloquent_aussi_le_hors_grille(client, preparer, traceur, champ, motif):
    double = await preparer(AVIS, SYNTHESE, synthese=HORS_GRILLE)
    traceur.set_limits(TokenLimits(**{champ: 0.10}))
    for _ in range(10):
        traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    fil = await _lancer(client, modeles={"analyst": HORS_GRILLE})
    assert not double.journal
    assert not board.BoardService._search_web_for_context.called
    assert fil[-1]["type"] == "error"
    assert motif in fil[-1]["content"] and CHEMIN_DES_LIMITES in fil[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
async def test_plafonds_illisibles_pas_de_depart_avec_les_defauts(client, preparer, monkeypatch, champ):
    """Le profil est ouvert, mais son budget ne peut pas être relu au premier geste."""
    from sqlalchemy.exc import OperationalError

    double = await preparer(AVIS, SYNTHESE)
    limites = TokenLimits(**{champ: 0.01})
    assert (await client.post("/api/escalation/limits", json=limites.to_dict())).status_code == 200
    compteur = object.__new__(TokenTracker)
    compteur._initialized = False
    compteur.__init__()
    compteur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    with monkeypatch.context() as panne:
        verrou = OperationalError("lecture", {}, RuntimeError("base occupée"))
        panne.setattr("app.models.database.get_sync_connection", Mock(side_effect=verrou))
        fil = await _lancer(client)
    assert not double.journal
    assert not board.BoardService._search_web_for_context.called
    assert fil[-1]["type"] == "error" and CHEMIN_DES_LIMITES in fil[-1]["content"]
    assert "base occupée" not in fil[-1]["content"]
    # À la demande suivante, le plafond choisi doit reprendre la main.
    suite = await _lancer(client)
    assert not double.journal
    assert suite[-1]["type"] == "error" and CHEMIN_DES_LIMITES in suite[-1]["content"]
    assert compteur.get_limits() == limites
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("place", ["principal", "conseiller"])
async def test_chatgpt_reste_au_chat_meme_avec_une_autre_cle(client, preparer, monkeypatch, local, place):
    """R7. Même des modèles Ollama tous précisés ne valent pas changement de service."""
    from types import SimpleNamespace

    double = await preparer(AVIS, SYNTHESE)
    options = {}
    if local:
        options.update(mode="sovereign", ollama_models={"analyst": "local:8b", "synthesis": "local:8b"})
    if place == "principal":
        config = SimpleNamespace(provider=SimpleNamespace(value="chatgpt"), model="essai")
        monkeypatch.setattr(board, "get_llm_service", lambda: SimpleNamespace(config=config))
        options["fournisseurs"] = {"analyst": "mistral"}
    else:
        options["fournisseurs"] = {"analyst": "chatgpt"}
    fil = await _lancer(client, **options)
    assert not double.journal
    assert not board.BoardService._search_web_for_context.called
    assert not board.modeles_du_board.called
    assert [e["type"] for e in fil] == ["task", "error"]
    assert fil[-1]["content"] == (
        "L’abonnement ChatGPT est réservé au chat, choisis un service avec clé "
        "ou Ollama comme service principal pour utiliser le Board."
    )
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
async def test_cumul_illisible_au_redemarrage_ne_vaut_pas_zero(
    client, preparer, monkeypatch, tmp_path, champ, motif,
):
    """Le profil reste lisible. C'est la dépense déjà engagée qui manque."""
    from pathlib import Path

    double = await preparer(AVIS, SYNTHESE)
    limites = TokenLimits(**{champ: 0.01})
    assert (await client.post("/api/escalation/limits", json=limites.to_dict())).status_code == 200
    fichier = tmp_path / "usage.json"
    monkeypatch.setattr(TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
    monkeypatch.setattr(TokenTracker, "_instance", None)
    TokenTracker().record_usage("fil", MODELE, "mistral", 5_000, 0)
    avant = fichier.read_bytes()
    monkeypatch.setattr(TokenTracker, "_instance", None)
    lire = Path.read_text

    def incident(chemin, *args, **kwargs):
        if chemin == fichier:
            raise OSError("incident de lecture simulé")
        return lire(chemin, *args, **kwargs)

    with monkeypatch.context() as panne:
        panne.setattr(Path, "read_text", incident)
        compteur = TokenTracker()
        monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
        fil = await _lancer(client)
        assert not double.journal
        assert not board.BoardService._search_web_for_context.called
        assert fil[-1]["type"] == "error" and "dépenses" in fil[-1]["content"]
        assert "Réessaie" in fil[-1]["content"] and "simulé" not in fil[-1]["content"]
        assert fichier.read_bytes() == avant
    suite = await _lancer(client)
    assert not double.journal
    assert motif in suite[-1]["content"] and CHEMIN_DES_LIMITES in suite[-1]["content"]
    assert compteur.get_daily_usage()["cost_eur"] == pytest.approx(0.01)
    assert compteur.get_monthly_usage()["cost_eur"] == pytest.approx(0.01)
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("incident", ["champ", "montant"])
async def test_local_pendant_la_panne_puis_reprise_sans_perte_ni_double_compte(
    client, preparer, monkeypatch, tmp_path, incident,
):
    """Le dernier champ illisible ne doit pas faire compter le jour deux fois."""
    fichier = tmp_path / "usage.json"
    monkeypatch.setattr(TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
    monkeypatch.setattr(TokenTracker, "_instance", None)
    TokenTracker().record_usage("fil", MODELE, "mistral", 5_000, 0)
    avant = fichier.read_text(encoding="utf-8")
    illisible = json.loads(avant)
    illisible["month_cost"] = "incomplet" if incident == "champ" else "NaN"
    panne = json.dumps(illisible)
    fichier.write_text(panne, encoding="utf-8")
    monkeypatch.setattr(TokenTracker, "_instance", None)
    compteur = TokenTracker()
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    double = await preparer(AVIS, SYNTHESE, local=True)
    fil = await _lancer(client, mode="sovereign")
    assert fil[-1]["type"] == "done" and len(double.appels) == 2
    assert fichier.read_text(encoding="utf-8") == panne
    assert not compteur.check_limits(1, board=True)["allowed"]
    fichier.write_text(avant, encoding="utf-8")
    assert compteur.check_limits(1, board=True)["allowed"]
    assert compteur.check_limits(1, board=True)["allowed"]
    monkeypatch.setattr(TokenTracker, "_instance", None)
    for suivi in (compteur, TokenTracker()):
        for cumul in (suivi.get_daily_usage(), suivi.get_monthly_usage()):
            assert cumul["cost_eur"] == pytest.approx(0.01)
            assert cumul["input_tokens"] == 5_000 + AVIS.entree + SYNTHESE.entree
            assert cumul["output_tokens"] == AVIS.sortie + SYNTHESE.sortie


@pytest.mark.parametrize("etape", ["avis", "synthese"])
@pytest.mark.parametrize("service", ["cloud", "hors_grille", "local"])
async def test_coupure_apres_les_premiers_mots_comptee_sans_decision_partielle(
    client, preparer, traceur, monkeypatch, etape, service,
):
    """Le dernier bloc avec les jetons manque. Garder au moins le texte reçu pour l’estimation."""
    import httpx
    from app.services.circuit_breaker import CircuitBreakerManager

    # Les pannes de deux scénarios distincts ne doivent pas ouvrir le circuit du suivant.
    monkeypatch.setattr(CircuitBreakerManager, "_instance", None)
    local = service == "local"
    modele = HORS_GRILLE if service == "hors_grille" else MODELE
    double = await preparer(AVIS, SYNTHESE, local=local, synthese=modele)
    numero = 1 if etape == "avis" else 2
    lire = httpx.Response.aiter_lines
    coupure = []

    async def interrompre(reponse):
        async for ligne in lire(reponse):
            yield ligne
            if len(double.appels) == numero and ligne:
                coupure.append(numero)
                raise httpx.ReadError("Flux interrompu après le premier morceau")

    monkeypatch.setattr(httpx.Response, "aiter_lines", interrompre)
    options = {"mode": "sovereign"} if local else {"modeles": {"analyst": modele}}
    fil = await _lancer(client, **options)
    assert coupure == [numero] and len(double.appels) == numero
    assert fil[-1]["type"] == "error"
    if etape == "avis":
        assert any(e.get("content") == AVIS.texte for e in fil if e["type"] == "advisor_chunk")
    assert (await client.get("/api/board/decisions")).json() == []
    historique = traceur.get_usage_history(conversation_id="board")
    assert len(historique) == numero
    dernier = historique[0]
    assert dernier["input_tokens"] > 0
    assert dernier["output_tokens"] == len((AVIS if etape == "avis" else SYNTHESE).texte.split()) * 2
    assert dernier["tarif_connu"] is (service != "hors_grille")
    if service == "cloud":
        assert dernier["cost_eur"] > 0
    else:
        assert dernier["cost_eur"] == (0 if local else None)
    for cumul in (traceur.get_daily_usage(), traceur.get_monthly_usage()):
        assert cumul["cost_eur"] == pytest.approx(sum(h["cost_eur"] or 0 for h in historique))
        assert cumul["total_tokens"] == sum(h["input_tokens"] + h["output_tokens"] for h in historique)


async def test_requete_recue_puis_erreur_http_sans_texte_ni_jetons(client, preparer, traceur, monkeypatch):
    from app.services.circuit_breaker import CircuitBreakerManager

    from tests.doubles_board import PANNE

    monkeypatch.setattr(CircuitBreakerManager, "_instance", None)
    double = await preparer(PANNE)
    fil = await _lancer(client)
    assert len(double.appels) == 1
    assert fil[-1]["type"] == "error" and "La délibération est incomplète" in fil[-1]["content"]
    # La demande est partie. Le fournisseur ne donne pas sa consommation.
    releve, = traceur.get_usage_history(conversation_id="board")
    assert releve["input_tokens"] > 0 and releve["output_tokens"] == 0
    assert releve["model"] == double.appels[0].modele
    montant = traceur.estimate_cost(double.appels[0].modele, releve["input_tokens"], 0)
    assert montant > 0 and releve["cost_eur"] == montant
    assert traceur.get_daily_usage()["cost_eur"] == traceur.get_monthly_usage()["cost_eur"] == montant
    assert fil[-1]["releves"]["analyst"]["cost_eur"] == montant


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize(("deja", "attendus"), [
    (AVIS.sortie, 0), (0, 1),
])
async def test_plafond_du_jour_en_sortie_avant_le_premier_avis_ou_la_synthese(
    client, preparer, traceur, local, deja, attendus,
):
    """Le fournisseur n’annonce le nombre de jetons qu’à la fin de chaque réponse."""
    double = await preparer(AVIS, SYNTHESE, local=local)
    traceur.set_limits(TokenLimits(daily_output_limit=AVIS.sortie))
    if deja:
        traceur.record_usage("fil", MODELE, "mistral", 1, deja)
    fil = await _lancer(client, mode="sovereign" if local else "cloud")
    assert len(double.appels) == attendus
    if not attendus or local:
        board.BoardService._search_web_for_context.assert_not_awaited()
    assert traceur.get_daily_usage()["output_tokens"] == AVIS.sortie
    assert fil[-1]["type"] == "error"
    assert "sortie" in fil[-1]["content"] and CHEMIN_DES_LIMITES in fil[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
@pytest.mark.parametrize(("montant", "jetons", "affiche"), [
    (0.001, 500, "0,001 $"),
    (0.015, 7_500, "0,015 $"),
    (0.000002, 1, "0,000002 $"),
])
async def test_le_refus_garde_les_decimales_du_plafond(
    client, preparer, traceur, champ, motif, montant, jetons, affiche,
):
    double = await preparer(AVIS, SYNTHESE)
    limites = TokenLimits(**{champ: montant})
    assert (await client.post("/api/escalation/limits", json=limites.to_dict())).status_code == 200
    traceur.record_usage("fil", MODELE, "mistral", jetons, 0)
    fil = await _lancer(client)
    assert not double.journal and not board.BoardService._search_web_for_context.called
    assert fil[-1]["type"] == "error"
    refus = fil[-1]["content"]
    assert motif in refus and CHEMIN_DES_LIMITES in refus
    assert refus.count(affiche) == 2, refus


@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
async def test_avis_rapide_cloud_avec_synthese_locale_garde_le_plafond(
    client, preparer, traceur, monkeypatch, champ,
):
    double = await preparer(AVIS, SYNTHESE)
    principal = LLMService(LLMConfig(provider=LLMProvider.OLLAMA, model="local:8b"))
    monkeypatch.setattr(board, "get_llm_service", lambda: principal)
    traceur.set_limits(TokenLimits(**{champ: 0.01}))
    traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
    fil = await _lancer(client, fournisseurs={"analyst": "mistral"})
    assert not double.journal and not board.BoardService._search_web_for_context.called
    assert fil[-1]["type"] == "error" and CHEMIN_DES_LIMITES in fil[-1]["content"]


@pytest.mark.parametrize(("champ", "motif"), [
    ("daily_budget_usd", "Plafond du jour atteint"),
    ("monthly_budget_eur", "Budget mensuel atteint"),
])
@pytest.mark.parametrize("solde", [0.0, 0.01])
async def test_synthese_locale_apres_les_cinq_avis_cloud(
    client, preparer, traceur, monkeypatch, champ, motif, solde,
):
    """Le dernier des cinq avis peut épuiser le budget avant la synthèse."""
    double = await preparer(AVIS, AVIS, AVIS, AVIS, CHER, SYNTHESE)
    principal = LLMService(LLMConfig(provider=LLMProvider.OLLAMA, model="local:8b"))
    monkeypatch.setattr(board, "get_llm_service", lambda: principal)
    cout = sum(traceur.estimate_cost(MODELE, r.entree, r.sortie) for r in [AVIS] * 4 + [CHER])
    traceur.set_limits(TokenLimits(**{champ: cout + solde}))
    roles = [role.value for role in board.AdvisorRole]
    fil = await _lancer(
        client, advisors=roles, fournisseurs=dict.fromkeys(roles, "mistral"), modeles=dict.fromkeys(roles, MODELE),
    )
    assert sum(e["type"] == "advisor_done" for e in fil) == 5
    assert traceur.get_daily_usage()["cost_eur"] == pytest.approx(cout)
    assert traceur.get_monthly_usage()["cost_eur"] == pytest.approx(cout)
    if solde:
        decision = await _relire(client, fil)
        assert [r.modele for r in double.appels] == [MODELE] * 5 + ["local:8b"]
        assert decision["synthesis_usage"]["cost_eur"] == 0
        assert decision["synthesis_usage"]["tarif_connu"] is True
    else:
        assert [r.modele for r in double.appels] == [MODELE] * 5
        assert fil[-1]["type"] == "error"
        assert motif in fil[-1]["content"] and CHEMIN_DES_LIMITES in fil[-1]["content"]
        assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
async def test_plafond_atteint_pendant_la_sonde_avant_recherche(
    client, preparer, traceur, monkeypatch, champ,
):
    """Une autre conversation peut finir pendant la vérification du catalogue."""
    double = await preparer(AVIS, SYNTHESE)
    traceur.set_limits(TokenLimits(**{champ: 0.01}))

    async def sonder():
        traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)

    monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "on")
    monkeypatch.setattr(board, "sonder_catalogue", sonder)
    fil = await _lancer(client)
    assert fil[-1]["type"] == "error" and CHEMIN_DES_LIMITES in fil[-1]["content"]
    assert traceur.get_daily_usage()["cost_eur"] == pytest.approx(0.01)
    assert not double.journal
    board.BoardService._search_web_for_context.assert_not_awaited()
    assert not any(e["type"].startswith("web_search") for e in fil)


@pytest.mark.parametrize("champ", ["daily_budget_usd", "monthly_budget_eur"])
async def test_plafond_atteint_pendant_la_lecture_des_modeles(
    client, preparer, traceur, monkeypatch, champ,
):
    double = await preparer(AVIS, SYNTHESE)
    traceur.set_limits(TokenLimits(**{champ: 0.01}))

    async def lister(fournisseur):
        traceur.record_usage("fil", MODELE, "mistral", 5_000, 0)
        return [HORS_GRILLE]

    monkeypatch.setenv("THERESE_SONDE_CATALOGUE", "on")
    monkeypatch.setattr(board, "modeles_du_board", lister)
    monkeypatch.setattr(board, "sonder_catalogue", AsyncMock())
    fil = await _lancer(client, modeles={"analyst": HORS_GRILLE})
    assert fil[-1]["type"] == "error" and CHEMIN_DES_LIMITES in fil[-1]["content"]
    assert traceur.get_monthly_usage()["cost_eur"] == pytest.approx(0.01)
    assert not double.journal
    board.sonder_catalogue.assert_not_awaited()
    board.BoardService._search_web_for_context.assert_not_awaited()


@pytest.mark.parametrize("service", ["cloud", "hors_grille", "mixte", "local"])
async def test_origine_du_cout_de_synthese_en_direct_et_en_relecture(
    client, preparer, monkeypatch, service,
):
    """Le mode Cloud n'exclut pas une synthèse locale par Ollama."""
    local = service == "local"
    ollama = local or service == "mixte"
    modele = HORS_GRILLE if service == "hors_grille" else MODELE
    double = await preparer(AVIS, SYNTHESE, local=local, synthese=modele)
    if service == "mixte":
        principal = LLMService(LLMConfig(provider=LLMProvider.OLLAMA, model="local:8b"))
        monkeypatch.setattr(board, "get_llm_service", lambda: principal)
    fil = await _lancer(client, mode="sovereign" if local else "cloud")
    decision = await _relire(client, fil)
    assert len(double.appels) == 2
    synthese, = [e for e in fil if e["type"] == "synthesis_chunk"]
    for mesure in (decision["synthesis_usage"], synthese):
        assert mesure["provider"] == ("ollama" if ollama else "mistral")
        assert mesure["local"] is ollama
        assert mesure["model"] == double.appels[-1].modele
        assert mesure["tarif_connu"] is (service != "hors_grille")
        if ollama:
            assert mesure["cost_eur"] == 0
        elif service == "hors_grille":
            assert mesure["cost_eur"] is None
        else:
            assert mesure["cost_eur"] > 0


@pytest.mark.parametrize(("modele", "adresse"), [
    ("qwen3:cloud", "http://127.0.0.1:11434"),
    ("qwen3:8b", "http://serveur-essai.invalid:11434"),
])
async def test_synthese_ollama_hors_du_poste_ne_vaut_pas_zero_en_cloud(
    client, preparer, traceur, monkeypatch, modele, adresse,
):
    """Le nom du fournisseur seul ne suffit pas à reconnaître un modèle local."""
    double = await preparer(AVIS, SYNTHESE)
    config = LLMConfig(provider=LLMProvider.OLLAMA, model=modele, base_url=adresse)
    monkeypatch.setattr(board, "get_llm_service", lambda: LLMService(config))
    carte = (await client.get("/api/board/fournisseurs")).json()
    assert not double.appels
    fil = await _lancer(client, modeles={"analyst": MODELE})
    decision = await _relire(client, fil)
    assert [r.modele for r in double.appels] == [MODELE, modele]
    assert carte["synthese_tarif_connu"] is False
    synthese, = [e for e in fil if e["type"] == "synthesis_chunk"]
    for mesure in (decision["synthesis_usage"], synthese):
        assert mesure["provider"] == "ollama" and mesure["model"] == modele
        assert mesure["local"] is False
        assert mesure["tarif_connu"] is False and mesure["cost_eur"] is None
    historique = traceur.get_usage_history(conversation_id="board")
    assert len(historique) == 2 and historique[0]["cost_eur"] is None
    assert historique[0]["tarif_connu"] is False
    assert adresse not in str((fil, decision, historique))


@pytest.mark.parametrize("accord_anterieur", [False, True])
async def test_avis_souverain_refuse_un_serveur_ollama_distant_avant_toute_requete(
    client, preparer, monkeypatch, accord_anterieur,
):
    from app.config import settings

    double = await preparer(AVIS, SYNTHESE, local=True)
    if accord_anterieur:
        enregistrer_accord("llm", "board", True, TEXT_VERSION, [
            "question", "contexte utile", "profil local utile", "résultats web",
        ])
    adresse = "http://serveur-essai.invalid:11434"
    monkeypatch.setattr(settings, "ollama_base_url", adresse)
    fil = await _lancer(client, mode="sovereign", ollama_models={"analyst": "local:8b", "synthesis": "local:8b"})
    assert not double.journal
    assert [e["type"] for e in fil] == ["task", "error"]
    assert "Ollama" in fil[-1]["content"] and "cet ordinateur" in fil[-1]["content"]
    assert adresse not in str(fil)
    assert (await client.get("/api/board/decisions")).json() == []


@pytest.mark.parametrize("place", ["avis", "synthese"])
async def test_avis_souverain_verifie_le_service_obtenu_pour_chaque_appel(
    client, preparer, monkeypatch, place,
):
    """Un changement de serveur après le choix du mode n'autorise aucun transfert."""
    double = await preparer(AVIS, SYNTHESE, local=True)
    enregistrer_accord("llm", "board", True, TEXT_VERSION, [
        "question", "contexte utile", "profil local utile", "résultats web",
    ])
    obtenir = board.get_llm_service_for_provider

    def service(nom, *, model_override):
        instance = obtenir(nom, model_override=model_override)
        if model_override == place:
            instance.config.base_url = "http://serveur-essai.invalid:11434"
        return instance

    monkeypatch.setattr(board, "get_llm_service_for_provider", service)
    fil = await _lancer(client, mode="sovereign", ollama_models={"analyst": "avis", "synthesis": "synthese"})
    assert not any(r.hote == "serveur-essai.invalid" for r in double.journal)
    assert [r.modele for r in double.appels] == ([] if place == "avis" else ["avis"])
    assert fil[-1]["type"] == "error" and "cet ordinateur" in fil[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []


async def test_avis_souverain_sans_modele_ne_sonde_pas_un_serveur_distant(
    client, preparer, monkeypatch,
):
    from app.config import settings

    double = await preparer(AVIS, SYNTHESE)
    monkeypatch.setattr(settings, "ollama_base_url", "https://serveur-essai.invalid")
    detection = Mock(return_value="local:8b")
    monkeypatch.setattr("app.services.llm.detect_default_ollama_model", detection)
    fil = await _lancer(client, mode="sovereign")
    detection.assert_not_called()
    assert not double.journal
    assert fil[-1]["type"] == "error" and "cet ordinateur" in fil[-1]["content"]


@pytest.mark.parametrize("adresse", ["http://localhost:11434", "http://127.0.0.1:11434", "http://[::1]:11434"])
async def test_avis_souverain_sur_le_poste_sans_accord_cloud(client, preparer, monkeypatch, adresse):
    from app.config import settings

    double = await preparer(AVIS, SYNTHESE, local=True)
    monkeypatch.setattr(settings, "ollama_base_url", adresse)
    fil = await _lancer(client, mode="sovereign")
    decision = await _relire(client, fil)
    assert len(double.appels) == 2
    assert all(r.hote in ("localhost", "127.0.0.1", "::1") for r in double.journal)
    assert decision["synthesis_usage"]["local"] is True
    board.BoardService._search_web_for_context.assert_not_awaited()


@pytest.mark.parametrize("synthese", [HORS_GRILLE, MODELE])
async def test_total_hors_grille_dans_les_reglages_apres_redemarrage(
    client, preparer, monkeypatch, tmp_path, synthese,
):
    """La part chiffrée sert aux plafonds, sans donner un faux total à l'écran."""
    double = await preparer(AVIS, SYNTHESE, synthese=synthese)
    fichier = tmp_path / "usage.json"
    monkeypatch.setattr(TokenTracker, "_fichier_usage", staticmethod(lambda: fichier))
    monkeypatch.setattr(TokenTracker, "_instance", None)
    compteur = TokenTracker()
    monkeypatch.setattr(token_tracker, "_token_tracker", compteur)
    decision = await _relire(client, await _lancer(client, modeles={"analyst": HORS_GRILLE}))
    assert [r.modele for r in double.appels] == [HORS_GRILLE, synthese]
    assert decision["opinions"][0]["cost_eur"] is None
    montant = 0.0 if synthese == HORS_GRILLE else compteur.estimate_cost(MODELE, SYNTHESE.entree, SYNTHESE.sortie)

    for relance in (False, True):
        if relance:
            monkeypatch.setattr(TokenTracker, "_instance", None)
            monkeypatch.setattr(token_tracker, "_token_tracker", TokenTracker())
        statut = (await client.get("/api/escalation/status")).json()
        for periode in ("daily", "monthly"):
            cumul = (await client.get("/api/escalation/usage/" + periode)).json()
            assert cumul == statut[periode + "_usage"]
            assert cumul["cost_usd"] == pytest.approx(montant)
            assert cumul["input_tokens"] == AVIS.entree + SYNTHESE.entree
            assert cumul.get("tarif_inconnu_board") is True


@pytest.mark.parametrize("local", [False, True])
@pytest.mark.parametrize("incident", ["releve", "compteur", "apres_ecriture"])
async def test_panne_du_prix_les_jetons_recus_arretent_la_synthese(
    client, preparer, traceur, monkeypatch, local, incident,
):
    """A5.6. Une perte du prix n’annule pas les jetons annoncés par le fournisseur."""
    double = await preparer(AVIS, SYNTHESE, local=local)
    traceur.set_limits(TokenLimits(daily_output_limit=AVIS.sortie))
    enregistrer = traceur.record_usage

    def panne(*args, **kwargs):
        if incident == "apres_ecriture":
            enregistrer(*args, **kwargs)
        raise RuntimeError("relevé indisponible")

    if incident == "releve":
        monkeypatch.setattr(board.BoardService, "_track_usage", panne)
    else:
        monkeypatch.setattr(traceur, "record_usage", panne)
    fil = await _lancer(client, mode="sovereign" if local else "cloud")
    assert len(double.appels) == 1
    assert fil[-1]["type"] == "error" and "sortie" in fil[-1]["content"]
    assert (await client.get("/api/board/decisions")).json() == []
    releve, = traceur.get_usage_history(conversation_id="board")
    assert releve["input_tokens"] == AVIS.entree and releve["output_tokens"] == AVIS.sortie
    if local:
        assert releve["cost_eur"] == 0 and releve["tarif_connu"] is True
    elif incident == "apres_ecriture":
        assert releve["cost_eur"] == traceur.estimate_cost(releve["model"], AVIS.entree, AVIS.sortie)
    else:
        assert releve["cost_eur"] is None and releve["tarif_connu"] is False
    statut = (await client.get("/api/escalation/status")).json()
    for periode in ("daily_usage", "monthly_usage"):
        cumul = statut[periode]
        assert cumul["output_tokens"] == AVIS.sortie
        assert cumul["tarif_inconnu_board"] is (not local and incident != "apres_ecriture")
