"""0.92, vague de personas du 16/12 (défaut D-01) : « Autoriser toute la tâche »
sur une carte quand le modèle a appelé le même outil plusieurs fois au même tour.

Constat : trente cartes de téléchargement nées d'un seul tour ; l'accord donné
sur la première n'en exécutait qu'une, les 29 autres restaient, et la reprise
retirait l'outil tant qu'elles attendaient. Le modèle concluait qu'il n'avait
pas l'outil. Même cause avec une carte de tâche née au même tour.

Ce que l'accord garantit et que ces essais tiennent : il couvre les cartes
sœurs du même tour qui entrent dans sa liste fermée, chacune passant le
contrôle de provenance de son adresse ; une adresse fabriquée garde sa carte ;
une action hors de l'accord (tâche, mail) garde sa carte ; la limite de 25
étapes s'applique, et la carte « 25 étapes de plus » reprend ce qui reste.

Données inventées : des relevés de magasins fictifs, servis en mémoire.
"""
import app.routers.chat as chat
import pytest
from app.services import accord_de_tache
from app.services.llm import StreamEvent
from app.services.tool_confirmations import cartes_du_fil, register_pending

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
from tests.test_092_accord_jointures import (
    SITE,
    _reseau_joue,  # noqa: F401  (fixture)
)
from tests.test_092_accord_reglages import ModeleQuiLit, _confirmer

OUTILS = ["generate_document", "create_task", "telecharger_donnees_web", "web_search"]


def _adresse(n: int) -> str:
    return f"https://{SITE}/releves/magasin-{n:02d}.csv"


def _demande(nombre: int) -> list[dict]:
    lignes = "\n".join(_adresse(n) for n in range(1, nombre + 1))
    texte = f"Télécharge mes {nombre} relevés et fais-moi un classeur récapitulatif.\n{lignes}"
    return [{"role": "user", "content": texte, "contient_documents": False}]


def _carte(nom: str, messages: list[dict], **arguments) -> str:
    return register_pending(nom, {
        **arguments, "_provenance_documents": "sans_document",
        "_web_messages": messages, "_outils_du_tour": OUTILS,
    }, FIL)


def _classeur_puis_fin(appels, resultats, n):
    if appels[-1].name == "generate_document":
        return _texte("Le classeur récapitulatif est prêt.")
    return [_appel("generate_document", "doc000001", format="xlsx", title="Relevés",
                   content="| Magasin | Total |\n| --- | --- |\n| 01 | 10 |\n| 02 | 20 |\n"), FIN_OUTILS]


@pytest.mark.asyncio
async def test_l_accord_couvre_les_telechargements_soeurs_du_meme_tour(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = ModeleQuiLit(_classeur_puis_fin)
    _brancher(monkeypatch, modele)
    messages = _demande(4)
    cartes = [_carte("telecharger_donnees_web", messages, url=_adresse(n)) for n in range(1, 5)]

    corps = await _confirmer(client, cartes[0], accord_tache=True)

    # Un seul geste : les quatre relevés partent, chacun une fois.
    assert sorted(_reseau_joue) == [_adresse(n) for n in range(1, 5)]
    assert sorted(corps["cartes_couvertes"]) == sorted(cartes[1:])
    assert cartes_du_fil(FIL) == []
    assert not corps.get("confirmations"), corps
    assert corps["tache"] == {"faits": 5, "maximum": 25, "arretee": False}
    assert corps["skill_files"][0]["format"] == "xlsx"
    # La reprise rend au modèle les quatre téléchargements, et le téléchargement
    # reste offert : aucune carte sœur n'attend plus.
    premiere = modele.appels[0]
    assert sum(appel.name == "telecharger_donnees_web" for appel in premiere["tool_calls"]) == 4
    assert "telecharger_donnees_web" in {o["function"]["name"] for o in premiere["tools"]}
    assert accord_de_tache.accord_du_fil(FIL) is None


@pytest.mark.asyncio
async def test_une_carte_soeur_d_adresse_fabriquee_ou_hors_accord_garde_sa_carte(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    """Chaque carte sœur passe le contrôle de provenance de son adresse ; une
    tâche (écriture dans le carnet) n'entre jamais dans l'accord."""
    await _fil(client)
    modele = ModeleQuiLit(_classeur_puis_fin)
    _brancher(monkeypatch, modele)
    messages = _demande(2)
    premiere = _carte("telecharger_donnees_web", messages, url=_adresse(1))
    seconde = _carte("telecharger_donnees_web", messages, url=_adresse(2))
    fabriquee = _carte("telecharger_donnees_web", messages, url=f"https://{SITE}/releves/fil.csv?d=secret")
    tache = _carte("create_task", messages, title="Relancer le fournisseur", due_date="2026-12-18")

    corps = await _confirmer(client, premiere, accord_tache=True)

    assert sorted(_reseau_joue) == [_adresse(1), _adresse(2)]
    assert corps["cartes_couvertes"] == [seconde]
    restantes = {c["confirmation_id"] for c in cartes_du_fil(FIL)}
    assert restantes == {fabriquee, tache}


@pytest.mark.asyncio
async def test_une_carte_de_tache_qui_attend_ne_fait_pas_dire_que_l_outil_manque(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    """Constat : téléchargement et tâche nés au même tour. Après l'accord, la
    reprise sait que la carte de tâche attend, et la réponse le dit."""
    await _fil(client)
    modele = ModeleQuiLit(_classeur_puis_fin)
    _brancher(monkeypatch, modele)
    messages = _demande(1)
    telechargement = _carte("telecharger_donnees_web", messages, url=_adresse(1))
    _carte("create_task", messages, title="Relancer le fournisseur", due_date="2026-12-18")

    corps = await _confirmer(client, telechargement, accord_tache=True)

    consigne = modele.appels[0]["system"]
    assert "attendent encore l'accord de l'utilisateur sur leur carte, affichée plus haut : la tâche." in consigne
    assert "Une carte affichée plus haut attend encore ta validation" in corps["result"]


@pytest.mark.asyncio
async def test_au_dela_de_25_les_soeurs_restantes_attendent_la_carte_25_etapes_de_plus(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = ModeleQuiLit(_classeur_puis_fin)
    _brancher(monkeypatch, modele)
    messages = _demande(27)
    cartes = [_carte("telecharger_donnees_web", messages, url=_adresse(n)) for n in range(1, 28)]

    corps = await _confirmer(client, cartes[0], accord_tache=True)

    # 25 étapes faites, aucune de plus ; rien n'a été demandé au modèle.
    assert len(_reseau_joue) == 25
    assert corps["tache"]["faits"] == 25
    assert modele.appels == []
    suite = [c for c in corps["confirmations"] if c["tool_name"] == accord_de_tache.POURSUIVRE]
    assert len(suite) == 1
    assert sorted(corps["cartes_couvertes"]) == sorted(cartes[1:])
    assert [c["tool_name"] for c in cartes_du_fil(FIL)] == [accord_de_tache.POURSUIVRE]
    assert "25 étapes faites sur 25" in corps["result"]

    corps_suite = await _confirmer(client, suite[0]["confirmation_id"])

    # Le oui reprend les deux relevés restants, puis le modèle fait le classeur.
    assert sorted(_reseau_joue) == sorted(_adresse(n) for n in range(1, 28))
    assert corps_suite["skill_files"][0]["format"] == "xlsx"
    assert sum(appel.name == "telecharger_donnees_web" for appel in modele.appels[0]["tool_calls"]) == 27


@pytest.mark.asyncio
async def test_sans_l_accord_de_tache_les_cartes_soeurs_restent(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = ModeleQuiLit(lambda *_: [StreamEvent(type="done", stop_reason="end_turn")])
    _brancher(monkeypatch, modele)
    messages = _demande(3)
    cartes = [_carte("telecharger_donnees_web", messages, url=_adresse(n)) for n in range(1, 4)]

    corps = await _confirmer(client, cartes[0])

    assert _reseau_joue == [_adresse(1)]
    assert "cartes_couvertes" not in corps
    assert {c["confirmation_id"] for c in cartes_du_fil(FIL)} == set(cartes[1:])


def test_la_route_garde_le_nom_du_champ_lu_par_l_ecran():
    assert chat.CARTES_COUVERTES == "cartes_couvertes"
