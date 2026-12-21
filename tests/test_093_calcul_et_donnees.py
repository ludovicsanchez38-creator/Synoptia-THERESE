"""0.93, décisions du 17/12 : un calcul se refait, un fichier reçu se réutilise.

- D-09 : le modèle validait « 2 200 + 340 = 2 450 » de tête en relisant un devis.
- D-05 : trente relevés téléchargés, le modèle ne voyait que huit lignes de chacun.
- N-03 : « refais le classeur en corrigeant… » redemandait trente accords.
"""
import json
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from app.models.entities import Conversation
from app.routers.chat import _do_stream_response
from app.services import calcul_exact as calcul
from app.services import telechargement_web as web
from app.services.context import ContextWindow
from app.services.providers.base import Message, StreamEvent
from app.services.tool_confirmations import requires_confirmation

URL_A, URL_B = "https://donnees.gouv.test/magasin-a.csv", "https://donnees.gouv.test/magasin-b.csv"


@pytest.fixture(autouse=True)
def depots():
    web.vider_les_depots()
    web.garder("fil", [URL_A], web.Tableau(["Mois", "Ventes (€)"], [["Janvier", "1 200,50"], ["Février", "980,00"]], "csv"), URL_A)
    web.garder("fil", [URL_B], web.Tableau(["Mois", "Ventes (€)"], [["Janvier", "300"], ["Février", "n/d"]], "csv"), URL_B)
    web.garder("autre", ["https://donnees.gouv.test/secret.csv"], web.Tableau(["Ventes (€)"], [["9999"]], "csv"), "x")
    yield
    web.vider_les_depots()


@pytest.mark.parametrize(("expression", "attendu"), [
    ("14 * 65", "910"), ("2 200 + 340", "2540"), ("0,1 + 0,2", "0.3"), ("1.250,50 + 1", "1251.5"), ("1,250.50 + 1", "1251.5"),
    ("5370 * 10%", "537"), ("(380 + 2450) x 1,1", "3113"), ("-5 + 3", "-2"), ("5 907,00 € TTC × 30 %", "1772.1"), ("= 12/4", "3"),
])
def test_les_calculs_sont_exacts(expression, attendu):
    assert calcul.evaluer(expression, []) == Decimal(attendu)


@pytest.mark.parametrize("expression", [
    "", "import os", "__import__('os')", "1/0", "2 +", "(3", "3)", "#4", "a+b", "2**9", "1;2", "x" * 600,
])
def test_rien_d_autre_ne_s_evalue(expression):
    with pytest.raises((calcul.CalculIllisible, ArithmeticError)):
        calcul.evaluer(expression, [])


def test_un_devis_relu_montre_ses_ecarts():
    rendu = json.loads(calcul.executer_calcul({"operations": [
        {"libelle": "Carrelage", "calcul": "14 * 65", "annonce": "910,00 €"},
        {"libelle": "Sous-total", "calcul": "2200 + 340", "annonce": "2 450 €"},
        {"libelle": "TVA", "calcul": "#2 * 10%", "annonce": "254"},
    ]}))
    assert [ligne["juste"] for ligne in rendu["operations"]] == [True, False, True]
    assert rendu["ecarts"] == ["Sous-total : le document dit 2\u00a0450, le calcul donne 2\u00a0540"]


def test_les_totaux_portent_sur_toutes_les_lignes_du_fil():
    rendu = json.loads(calcul.executer_totaux({"colonne": "Ventes"}, "fil"))
    assert rendu["total_general"] == "2\u00a0480,50" and rendu["nombres_additionnes"] == 3
    assert [f["total"] for f in rendu["fichiers"]] == ["2\u00a0180,50", "300"]
    assert rendu["fichiers"][1]["sans_nombre"] == 1, "« n/d » n'est pas zéro, et c'est dit"
    par = json.loads(calcul.executer_totaux({"colonne": "Ventes", "par": "Mois"}, "fil"))["par"]
    assert {p["valeur"]: p["total"] for p in par} == {"Janvier": "1\u00a0500,50", "Février": "980"}


def test_les_totaux_ne_lisent_ni_un_autre_fil_ni_une_adresse_inconnue():
    assert "error" in json.loads(calcul.executer_totaux({"colonne": "Ventes"}, "vide"))
    inconnue = json.loads(calcul.executer_totaux({"colonne": "Ventes", "adresses": ["https://donnees.gouv.test/secret.csv"]}, "fil"))
    assert "error" in inconnue and "secret" not in json.dumps(inconnue["disponibles"])
    assert "error" in json.loads(calcul.executer_totaux({"colonne": "Marge"}, "fil"))


def test_les_nombres_anglais_d_une_colonne():
    assert calcul._nombres_de_la_colonne(["1,234", "12,345.60", "7"]) == [Decimal(1234), Decimal("12345.60"), Decimal(7)]
    assert calcul._nombres_de_la_colonne(["1,5", "2", "(3)"]) == [Decimal("1.5"), Decimal(2), Decimal(-3)]


def test_lecture_seule_et_offerts_au_besoin():
    assert not requires_confirmation(calcul.CALCULER) and not requires_confirmation(calcul.TOTAUX)
    noms = lambda m, fil=None: [o["function"]["name"] for o in calcul.outils_de_calcul([m], fil)]  # noqa: E731
    assert noms("vérifie ce devis") == [calcul.CALCULER]
    assert noms("bonjour, comment vas-tu") == []
    assert noms("continue", "fil") == [calcul.TOTAUX], "des données attendent dans ce fil"
    assert noms("télécharge ce CSV et donne le total") == [calcul.CALCULER, calcul.TOTAUX]


def test_un_fichier_deja_recu_se_reutilise_sauf_demande_de_fraicheur():
    recu = json.loads(web.reponse_du_depot({"url": URL_A}, "fil", "refais le classeur en corrigeant le total"))
    assert recu["success"] and "sans nouveau téléchargement" in recu["message"] and recu["reference"] == web.reference(URL_A)
    assert web.reponse_du_depot({"url": URL_A}, "fil", "actualise les données") is None
    assert web.reponse_du_depot({"url": URL_A}, "autre", "refais") is None
    assert web.reponse_du_depot({"url": "https://ailleurs.test/x.csv"}, "fil", "refais") is None


class _Modele:
    config = SimpleNamespace(provider=SimpleNamespace(value="mistral"), model="mistral-large-4-0")

    def __init__(self, nom: str, arguments: dict, demande: str):
        self.nom, self.arguments, self.demande = nom, arguments, demande
        self.consigne, self.outils, self.resultats = "", [], []

    def prepare_context(self, messages, memory_context=None):
        return ContextWindow(messages=[Message(role="user", content=self.demande)], system_prompt="")

    async def stream_response_with_tools(self, context, tools=None):
        self.consigne = context.system_prompt
        self.outils = [o["function"]["name"] for o in tools or []]
        yield StreamEvent(type="tool_call", tool_call=SimpleNamespace(id="c1", name=self.nom, arguments=dict(self.arguments)))
        yield StreamEvent(type="done", stop_reason="tool_calls")

    async def continue_with_tool_results(self, context, contenu, appels, resultats, *a, **k):
        self.resultats += [r.result for r in resultats]
        yield StreamEvent(type="text", content="C'est fait.")
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _jouer(db_session, modele) -> list[dict]:
    if await db_session.get(Conversation, "fil") is None:
        db_session.add(Conversation(id="fil", title="ventes"))
        await db_session.commit()
    brut = ""
    with patch("app.routers.chat.get_llm_service", return_value=modele), \
         patch("app.routers.chat._get_memory_context", AsyncMock(return_value="")):
        async for morceau in _do_stream_response("fil", modele.demande, db_session):
            brut += morceau
    return [json.loads(b.strip()[6:]) for b in brut.split("\n\n") if b.strip().startswith("data: ")]


@pytest.mark.asyncio
async def test_au_message_suivant_ni_carte_ni_reseau(db_session):
    modele = _Modele("telecharger_donnees_web", {"url": URL_A}, "Refais le classeur en corrigeant le total de février")
    with patch.object(web, "telecharger", AsyncMock(side_effect=AssertionError("aucun appel réseau"))):
        evenements = await _jouer(db_session, modele)
    assert not [e for e in evenements if e.get("type") == "confirmation_required"]
    assert "sans nouveau téléchargement" in modele.resultats[0]
    assert URL_A in modele.consigne and URL_B in modele.consigne and "secret.csv" not in modele.consigne


@pytest.mark.asyncio
async def test_des_donnees_fraiches_gardent_leur_carte(db_session):
    modele = _Modele("telecharger_donnees_web", {"url": URL_A}, "Actualise ces données depuis https://donnees.gouv.test/magasin-a.csv")
    evenements = await _jouer(db_session, modele)
    assert [e["confirmation"]["tool_name"] for e in evenements if e.get("type") == "confirmation_required"] == ["telecharger_donnees_web"]


@pytest.mark.asyncio
async def test_le_calcul_s_execute_dans_la_conversation(db_session):
    modele = _Modele("calculer", {"operations": [{"calcul": "2200 + 340", "annonce": "2450"}]}, "Vérifie le total de ce devis")
    await _jouer(db_session, modele)
    assert "calculer" in modele.outils and "le calcul donne 2\u00a0540" in modele.resultats[0]
