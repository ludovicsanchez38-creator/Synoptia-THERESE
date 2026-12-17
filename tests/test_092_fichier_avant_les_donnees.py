"""0.92, décision du 17/12 : la carte d'un fichier née au même tour que
des téléchargements.

Constat (passes de corrections du 16-17/12) : le modèle prépare au même tour
les téléchargements et le fichier demandé. La carte du fichier naît avant les
données : son contenu est vide ou deviné. L'accord de tâche ne la couvre pas
(une création préparée à vide n'entre pas dans l'accord), et pendant la
reprise l'outil de fichier était retiré tant que cette carte attendait : le
fichier n'était jamais refait avec les données téléchargées.

Décision du 17/12 : « La laisser et faire dire qu'il sera refait après ». La
carte reste affichée ; une phrase du moteur dit que le fichier sera refait
après les téléchargements ; à la reprise, l'outil de fichier reste offert et
le modèle apprend que le fichier est à refaire avec les données.

Données inventées : des relevés de magasins fictifs, servis en mémoire.
"""
import json

import app.routers.chat as chat
import pytest
from app.services import tool_confirmations
from app.services.context import ContextWindow
from app.services.llm import Message, ToolCall
from app.services.tool_confirmations import cartes_du_fil

from tests.test_092_accord_cartes_soeurs import (
    OUTILS,
    _adresse,
    _carte,
    _classeur_puis_fin,
    _demande,
)
from tests.test_092_accord_de_tache import (
    FIL,
    ModeleScenarise,
    _brancher,
    _evenements,
    _fil,
    _files_isolees,  # noqa: F401  (fixture automatique)
    _outil,
    _texte,
    registre_office,  # noqa: F401  (fixture)
)
from tests.test_092_accord_jointures import _reseau_joue  # noqa: F401  (fixture)
from tests.test_092_accord_reglages import ModeleQuiLit, _confirmer

PHRASE = "sera refait après les téléchargements"
#: La marque que le moteur pose sur la carte d'un fichier préparé avant ses données.
MARQUE = "_fichier_avant_les_donnees"
VIDE = "| Magasin | Total |\n| --- | --- |\n| 01 | ? |\n| 02 | ? |\n"


@pytest.mark.asyncio
async def test_la_carte_du_fichier_reste_et_le_moteur_dit_qu_il_sera_refait(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([_texte("Confirme les téléchargements et le classeur.")])
    _brancher(monkeypatch, modele)
    texte_demande = _demande(2)[0]["content"]
    contexte = ContextWindow(messages=[Message(role="user", content=texte_demande)], system_prompt="")
    appels = [
        ToolCall(id="tel000001", name="telecharger_donnees_web", arguments={"url": _adresse(1)}),
        ToolCall(id="tel000002", name="telecharger_donnees_web", arguments={"url": _adresse(2)}),
        ToolCall(id="doc000001", name="generate_document",
                 arguments={"format": "xlsx", "title": "Relevés", "content": VIDE}),
    ]
    evenements = _evenements([c async for c in chat._execute_tools_and_continue(
        modele, None, contexte, "", appels, [_outil(n) for n in OUTILS], FIL, 3,
    )])
    cartes = [e["confirmation"]["tool_name"] for e in evenements if e["type"] == "confirmation_required"]
    assert cartes.count("generate_document") == 1, cartes
    texte = "".join(e.get("content") or "" for e in evenements if e["type"] == "text")
    assert PHRASE in texte, texte
    fichiers = [c for c in cartes_du_fil(FIL) if c["tool_name"] == "generate_document"]
    assert len(fichiers) == 1


@pytest.mark.asyncio
async def test_sans_telechargement_au_meme_tour_aucune_phrase(client, monkeypatch):
    await _fil(client)
    modele = ModeleScenarise([_texte("Confirme le classeur.")])
    _brancher(monkeypatch, modele)
    contexte = ContextWindow(messages=[Message(role="user", content="Fais-moi un classeur.")], system_prompt="")
    appels = [ToolCall(id="doc000001", name="generate_document",
                       arguments={"format": "xlsx", "title": "Relevés", "content": VIDE})]
    evenements = _evenements([c async for c in chat._execute_tools_and_continue(
        modele, None, contexte, "", appels, [_outil(n) for n in OUTILS], FIL, 3,
    )])
    texte = "".join(e.get("content") or "" for e in evenements if e["type"] == "text")
    assert PHRASE not in texte


@pytest.mark.asyncio
async def test_sous_accord_le_fichier_est_refait_avec_les_donnees(
    client, monkeypatch, registre_office, _reseau_joue,  # noqa: F811
):
    await _fil(client)
    modele = ModeleQuiLit(_classeur_puis_fin)
    _brancher(monkeypatch, modele)
    messages = _demande(2)
    premiere = _carte("telecharger_donnees_web", messages, url=_adresse(1))
    seconde = _carte("telecharger_donnees_web", messages, url=_adresse(2))
    fichier = _carte("generate_document", messages, format="xlsx", title="Relevés", content=VIDE,
                     **{MARQUE: True})

    corps = await _confirmer(client, premiere, accord_tache=True)

    assert corps["cartes_couvertes"] == [seconde]
    # La reprise offre l'outil de fichier et dit que le fichier est à refaire.
    reprise = modele.appels[0]
    assert "generate_document" in {o["function"]["name"] for o in reprise["tools"]}
    assert "refais maintenant le fichier" in reprise["system"]
    assert "attendent encore l'accord de l'utilisateur sur leur carte" not in reprise["system"]
    # Le fichier refait sort sous l'accord ; la carte d'avant les données reste.
    assert corps["skill_files"][0]["format"] == "xlsx"
    assert [c["confirmation_id"] for c in cartes_du_fil(FIL)] == [fichier]
    assert json.dumps(corps, ensure_ascii=False).count("Relevés") >= 1
    assert getattr(tool_confirmations, "FICHIER_AVANT_LES_DONNEES", None) == MARQUE
    # La carte laissée reste utilisable : son oui crée le fichier, sans erreur.
    oui = await _confirmer(client, fichier)
    assert oui["skill_files"][0]["format"] == "xlsx", oui
