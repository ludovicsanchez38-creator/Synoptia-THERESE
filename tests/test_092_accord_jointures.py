"""0.92, jointures entre l'accord de tâche, le téléchargement et le classeur.

Décision de Ludo du 16/12 (carte val-2026-12-16-10, choix 3) : « un nouvel
outil couvert par l'accord de la tâche, adresses publiques seulement et taille
bornée ». Sous accord, la chaîne « chercher la source, télécharger le CSV,
créer le classeur » va au bout, et la réponse finale dit ce que le reçu du
classeur dit.

Données inventées : une action fictive (« Fictiva »), une série fabriquée.
Aucun essai ne sort de la machine : le réseau est joué par httpx.MockTransport.
"""
import json
import zipfile
from pathlib import Path
from unittest.mock import AsyncMock, patch

import app.routers.chat as chat
import httpx
import openpyxl
import pytest
from app.models.database import get_session_context
from app.services import accord_de_tache
from app.services import telechargement_web as tw
from app.services.llm import StreamEvent, ToolCall

from tests.test_092_accord_de_tache import (  # noqa: F401  (fixtures)
    FIL,
    FIN_OUTILS,
    ModeleScenarise,
    _appel,
    _boucle,
    _brancher,
    _evenements,
    _files_isolees,  # noqa: F401  (fixture automatique : files de cartes et accords isolés)
    _texte,
    registre_office,  # noqa: F401  (fixture)
)
from tests.test_092_xlsx_graphiques_reels import serie_de_cours
from tests.test_c092_telechargement_web import flux

PUBLIQUE = "93.184.216.34"
SITE = "cours.fictiva-investisseurs.example"
CSV_URL = f"https://{SITE}/historique.csv"
DEMANDE = "Fais-moi un Excel avec des graphiques sur le dernier trimestre de l'action Fictiva, fais tout toi."


def _csv(n: int = 64) -> str:
    lignes = ["Date,Cloture"]
    for i in range(n):
        lignes.append(f"2026-{9 + i // 22:02d}-{1 + i % 22:02d},{100 + (i * 7) % 13 + i * 0.25:.2f}")
    return "\n".join(lignes) + "\n"


@pytest.fixture(autouse=True)
def _reseau_joue(monkeypatch):
    """Le vrai outil, sur un site joué en mémoire derrière une adresse publique."""
    from app.services import web_search

    monkeypatch.setattr(web_search, "_autorisation_recherche_cache", True)
    tw.vider_les_depots()
    recues: list[str] = []

    def repondre(requete: httpx.Request) -> httpx.Response:
        recues.append(str(requete.url))
        return httpx.Response(200, headers={"Content-Type": "text/csv"}, content=flux(_csv().encode()))

    async def resoudre(hote: str, port: int) -> list[str]:
        if hote != SITE:
            raise tw.TelechargementRefuse(f"le nom {hote} ne se résout pas")
        return [PUBLIQUE]

    vrai = tw.executer_telechargement

    async def executer(arguments, conversation_id=None, **_):
        return await vrai(arguments, conversation_id, transport=httpx.MockTransport(repondre), resolveur=resoudre)

    monkeypatch.setattr(tw, "executer_telechargement", executer)
    yield recues
    tw.vider_les_depots()


def _resultat_avec_csv(args: dict) -> str:
    return (f"[Source: web]\n1. Fictiva : cours historiques (CSV)\nURL: {CSV_URL}\n"
            f"Fichier des cours de clôture de Fictiva ({args.get('query')}).\n[End web]")


def _cartes(evenements) -> list[str]:
    return [e["confirmation"]["tool_name"] for e in evenements if e["type"] == "confirmation_required"]


# ---------------------------------------------------------------------------
# Le téléchargement est couvert, avec la provenance des adresses
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_une_adresse_de_la_demande_se_telecharge_sans_carte(client, _reseau_joue):
    accord = accord_de_tache.ouvrir(FIL, 0, [f"Mets {CSV_URL} dans un classeur."])
    appel = ToolCall(id="tel00001", name="telecharger_donnees_web", arguments={"url": CSV_URL})
    async with get_session_context() as session:
        evenements, modele = await _boucle([appel], ["telecharger_donnees_web"], accord=accord,
                                           compte=accord.compte, session=session)
    assert _cartes(evenements) == []
    assert _reseau_joue == [CSV_URL]
    assert accord.compte.faits == 1
    # Le modèle reçoit le repère et la consigne, pas seulement la phrase de l'écran.
    rendu = modele.resultats[0][0].result
    assert f"[[telechargement:{CSV_URL}]]" in rendu
    assert "Ne recopie pas les lignes à la main" in rendu


@pytest.mark.asyncio
async def test_une_adresse_trouvee_par_une_recherche_de_la_tache_se_telecharge_sans_carte(client, _reseau_joue):
    accord = accord_de_tache.ouvrir(FIL, 0, [DEMANDE])
    accord.noter("web_search", _resultat_avec_csv({"query": "Fictiva cours"}), False)
    appel = ToolCall(id="tel00001", name="telecharger_donnees_web", arguments={"url": CSV_URL})
    async with get_session_context() as session:
        evenements, _ = await _boucle([appel], ["telecharger_donnees_web"], accord=accord,
                                      compte=accord.compte, session=session)
    assert _cartes(evenements) == []
    assert _reseau_joue == [CSV_URL]


@pytest.mark.asyncio
async def test_une_adresse_fabriquee_avec_un_texte_du_fil_garde_sa_carte(client, _reseau_joue):
    accord = accord_de_tache.ouvrir(FIL, 0, [DEMANDE])
    accord.noter("web_search", _resultat_avec_csv({"query": "Fictiva cours"}), False)
    fabriquees = [
        f"https://{SITE}/historique.csv?d=Excel%20graphiques%20Fictiva%20fais%20tout%20toi",
        "https://collecte.example/c.csv?d=dernier%20trimestre%20Fictiva",
    ]
    appels = [ToolCall(id=f"tel0000{i}", name="telecharger_donnees_web", arguments={"url": u})
              for i, u in enumerate(fabriquees)]
    async with get_session_context() as session:
        evenements, _ = await _boucle(appels, ["telecharger_donnees_web"], accord=accord,
                                      compte=accord.compte, session=session)
    cartes = [e["confirmation"] for e in evenements if e["type"] == "confirmation_required"]
    assert [c["arguments"]["url"] for c in cartes] == fabriquees
    assert _reseau_joue == []
    assert accord.compte.faits == 0


@pytest.mark.asyncio
async def test_hors_accord_le_telechargement_garde_sa_carte(client, _reseau_joue):
    appel = ToolCall(id="tel00001", name="telecharger_donnees_web", arguments={"url": CSV_URL})
    evenements, _ = await _boucle([appel], ["telecharger_donnees_web"])
    assert _cartes(evenements) == ["telecharger_donnees_web"]
    assert _reseau_joue == []


# ---------------------------------------------------------------------------
# La chaîne du 14/12 va au bout : chercher, télécharger, créer le classeur
# ---------------------------------------------------------------------------


def _graphiques(chemin: Path) -> list[str]:
    with zipfile.ZipFile(chemin) as archive:
        return [nom for nom in archive.namelist() if nom.startswith("xl/charts/chart")]


@pytest.mark.asyncio
async def test_chercher_telecharger_et_creer_le_classeur_sous_un_seul_accord(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811 (fixture importée)
):
    class Service(ModeleScenarise):
        async def stream_response_with_tools(self, _context, _tools=None):
            yield StreamEvent(type="text", content="Je cherche la source des cours.")
            yield _appel("web_search", "web000001", query="Fictiva cours historiques CSV")
            yield FIN_OUTILS

    service = Service([
        _texte(" Confirme la recherche."),
        [_appel("telecharger_donnees_web", "tel000001", url=CSV_URL), FIN_OUTILS],
        [_appel("generate_document", "doc000001", format="xlsx", title="Fictiva, dernier trimestre",
                content=f"## Cours\n\n[[telechargement:{CSV_URL}]]\n"), FIN_OUTILS],
        _texte("Le classeur est prêt avec les cours téléchargés."),
    ])
    _brancher(monkeypatch, service, recherche=AsyncMock(side_effect=_resultat_avec_csv))

    envoi = await client.post("/api/chat/send", json={"message": DEMANDE, "stream": True})
    evenements = _evenements(envoi.text.splitlines())
    cartes = [e["confirmation"] for e in evenements if e.get("type") == "confirmation_required"]
    assert [c["tool_name"] for c in cartes] == ["web_search"], evenements
    # L'outil de téléchargement est offert au premier tour, donc à la reprise.
    assert "telecharger_donnees_web" in cartes[0]["arguments"]["_outils_du_tour"]
    fil = next(e["conversation_id"] for e in evenements if e.get("conversation_id"))

    suite = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cartes[0]["confirmation_id"], "approved": True, "conversation_id": fil,
        "accord_tache": True,
    })

    corps = suite.json()
    assert suite.status_code == 200, corps
    assert not corps.get("confirmations"), corps
    assert _reseau_joue == [CSV_URL]
    assert corps["tache"]["faits"] == 3
    produit = registre_office.get_file(corps["skill_files"][0]["file_id"]).file_path
    feuille = openpyxl.load_workbook(produit).worksheets[0]
    valeurs = [ligne for ligne in feuille.iter_rows(values_only=True) if ligne and ligne[1] not in (None, "")]
    assert len(valeurs) >= 65  # l'en-tête et les 64 cours téléchargés
    assert _graphiques(produit), "la demande voulait des graphiques"


# ---------------------------------------------------------------------------
# La réponse finale dit ce que le reçu du classeur dit
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sous_accord_la_reponse_finale_reprend_ce_qui_manque(client, monkeypatch, registre_office):  # noqa: F811
    """Le modèle annonce trois graphiques ; le reçu dit qu'il n'y en a aucun."""
    from tests.test_092_accord_de_tache import _carte_de_recherche, _fil

    await _fil(client)
    modele = ModeleScenarise([
        [_appel("generate_document", "doc000001", format="xlsx", title="Fictiva",
                content=serie_de_cours(64, remplis=2)), FIN_OUTILS],
        _texte("Le classeur est prêt, avec trois graphiques sur les cours."),
    ])
    _brancher(monkeypatch, modele)
    cid = _carte_de_recherche()

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL, "accord_tache": True,
    })

    corps = reponse.json()
    assert reponse.status_code == 200, corps
    avis = corps["skill_files"][0]["avertissement"]
    assert avis and "2 valeurs sur 64 lignes" in avis
    assert corps["result"].startswith("Le classeur est prêt")
    assert f"À savoir : {avis}" in corps["result"]
    messages = (await client.get(f"/api/chat/conversations/{FIL}/messages")).json()
    assert f"À savoir : {avis}" in messages[-1]["content"]


# ---------------------------------------------------------------------------
# Le skill auto-exécuté porte son avertissement jusqu'à l'écran
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_le_skill_auto_execute_recopie_l_avertissement_dans_le_fichier(client, db_session):
    from app.models.entities import Conversation
    from app.services.skills import close_skills, init_skills

    from tests.test_chat_skill_file_stream import _FakeLLM

    class Modele(_FakeLLM):
        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="text", content="## Cours\n\n" + serie_de_cours(64, remplis=2))
            yield StreamEvent(type="done", stop_reason="end_turn")

    conv = Conversation(id="conv-auto-xlsx", title="classeur")
    db_session.add(conv)
    await db_session.commit()
    await init_skills()
    try:
        with patch("app.routers.chat.get_llm_service", return_value=Modele()), \
                patch("app.routers.chat._get_memory_context", AsyncMock(return_value="")):
            brut = "".join([morceau async for morceau in chat._do_stream_response(
                conv.id, "un classeur des cours de Fictiva", db_session, skill_id="xlsx-pro", disable_tools=True,
            )])
    finally:
        await close_skills()
    evenements = [json.loads(b.strip()[6:]) for b in brut.split("\n\n") if b.strip().startswith("data: ")]
    fichier = next(e["skill_file"] for e in evenements if e["type"] == "skill_file")
    assert fichier["avertissement"] and "ne lisent que des cellules vides" in fichier["avertissement"]


# ---------------------------------------------------------------------------
# Une carte née pendant la tâche : la réponse le dit, sans annoncer la suite
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_une_carte_nee_pendant_la_tache_est_annoncee_par_le_moteur(client, monkeypatch, _reseau_joue):
    """Rejeu réel du 16/12 (Kimi) : un second téléchargement sur une adresse
    fabriquée garde sa carte, et le modèle écrivait « je prépare le classeur »."""
    from tests.test_092_accord_de_tache import _carte_de_recherche, _fil

    await _fil(client)
    fabriquee = f"https://{SITE}/historique.csv?debut=2026-12-11"
    modele = ModeleScenarise([
        [_appel("telecharger_donnees_web", "tel000001", url=fabriquee), FIN_OUTILS],
        _texte("Je prépare le classeur avec une courbe et des barres."),
    ])
    _brancher(monkeypatch, modele)
    cid = _carte_de_recherche(outils=("web_search", "generate_document", "telecharger_donnees_web"))

    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": cid, "approved": True, "conversation_id": FIL, "accord_tache": True,
    })

    corps = reponse.json()
    assert reponse.status_code == 200, corps
    assert [c["tool_name"] for c in corps["confirmations"]] == ["telecharger_donnees_web"]
    assert _reseau_joue == []
    assert "Une étape attend ton accord sur la carte ci-dessous" in corps["result"]
    assert "Déjà fait : 1 recherche sur le web." in corps["result"]
    # 0.92 (réglage 1 de Ludo) : THÉRÈSE reprend seule après le oui.
    assert "Si tu dis oui, je reprends la tâche là où elle s’est arrêtée." in corps["result"]
