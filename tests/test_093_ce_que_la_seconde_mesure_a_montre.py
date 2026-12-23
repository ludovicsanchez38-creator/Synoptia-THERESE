"""0.93 (Plateau, passe 11) : ce que la mesure chez un menuisier a montré, hors des documents. Des clients « nouvo » rangés en simples contacts, « le pintre » qui
n'était pas le peintre, une carte annoncée après une lecture et jamais posée, des clés du moteur relues par le modèle, une base occupée une seconde de trop."""
import json

import httpx
import pytest
from app.services import action_journal
from app.services.civilite_contact import CLIENT, noter_l_etape
from app.services.llm import LLMProvider
from app.services.oreille import cle_sonore
from app.services.providers.base import ToolCall
from app.services.taches_evoquees import evoque
from sqlalchemy.exc import OperationalError

from tests.test_093_panne_et_annonce_sans_suite import enregistrer_accord, evenements, preparer


@pytest.mark.parametrize(("dit", "client"), [
    ("sé dé nouvo clien de la foire, met lé dan mon carné", True), ("met lé dan mé clien", True), ("ajoute-les à mon carnet", False), ("un clien potentiel, note le", False),
    ("sé un prospec, met le dan mé contact", False),
])
def test_l_etape_s_entend(dit, client):
    assert (noter_l_etape({"last_name": "Vial"}, dit).get("etape") == CLIENT) is client


def test_le_pintre_est_le_peintre():
    assert cle_sonore("pintre") == cle_sonore("peintre") and cle_sonore("pain") == cle_sonore("pin") and cle_sonore("peine") != cle_sonore("pin")
    assert evoque("jé vu le pintre cé réglé", "Appeler le peintre pour les volets") and not evoque("jé vu le film", "Appeler le peintre pour les volets")


def test_le_modele_ne_relit_pas_les_cles_du_moteur():
    appel = ToolCall(id="a", name="send_email", arguments={"to": "x@y.test", "_ai_provenance": {"ia_generee": "oui"}})
    assert appel.arguments_relus == {"to": "x@y.test"} and "_ai_provenance" in appel.arguments


class _Occupee:
    def __init__(self, fois, motif="database is locked"):
        self.fois, self.motif, self.rendus = fois, motif, 0

    async def execute(self, _):
        if self.fois:
            self.fois -= 1
            raise OperationalError("BEGIN IMMEDIATE", {}, Exception(self.motif))

    async def rollback(self):
        self.rendus += 1


async def test_une_base_occupee_s_attend_avant_d_agir():
    session = _Occupee(2)
    await action_journal._prendre_la_main(session)
    assert session.rendus == 2
    with pytest.raises(OperationalError):
        await action_journal._prendre_la_main(_Occupee(3))
    autre = _Occupee(1, "disk I/O error")
    with pytest.raises(OperationalError):
        await action_journal._prendre_la_main(autre)
    assert autre.rendus == 0


ANNONCE = ("Je prépare l'envoi de ce mail à contact@treille.test :\n\n> **Objet : Rappel aimable**\n>\n> Bonjour Sandrine, votre facture d'octobre reste due.\n\n"
           "Valide la carte pour que je l'envoie.")


async def _jouer(client, monkeypatch, suite):
    from tests.test_092_relance_annoncee_sans_outil import flux_texte
    from tests.test_chat_contact_puis_tache import flux_outils

    enregistrer_accord("llm", "openai", True, "3", [])
    reponses = [flux_outils(LLMProvider.SYNTHETIC, [("list_tasks", {})]), *suite(flux_texte, flux_outils)]
    demandes = []

    async def transport(requete):
        demandes.append(json.loads(requete.content))
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=reponses[len(demandes) - 1] if len(demandes) <= len(reponses) else flux_texte("À valider."))

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        preparer(monkeypatch, http)
        flux = evenements(await client.post("/api/chat/send", json={"message": "Sandrine Aubert me doit ses portes, il faut bien que je le lui rappelle", "stream": True}))
    return [e["confirmation"]["tool_name"] for e in flux if e["type"] == "confirmation_required"], demandes, "".join(e.get("content") or "" for e in flux if e["type"] == "text")


async def test_une_carte_annoncee_apres_une_lecture_arrive(client, monkeypatch):
    tache = ("create_task", {"title": "Rappeler la facture à Sandrine Aubert"})
    cartes, demandes, _ = await _jouer(client, monkeypatch, lambda texte, outils: [texte(ANNONCE), outils(LLMProvider.SYNTHETIC, [tache])])
    assert cartes == ["create_task"]
    offerts = {o["function"]["name"] for o in demandes[2]["tools"]}
    assert "list_tasks" not in offerts and "create_task" in offerts and "Rappel aimable" in json.dumps(demandes[2], ensure_ascii=False)


async def test_sans_carte_apres_la_reprise_la_reponse_le_dit(client, monkeypatch):
    cartes, demandes, texte = await _jouer(client, monkeypatch, lambda t, _: [t(ANNONCE), t("Voilà.")])
    assert cartes == [] and len(demandes) == 3 and "Je n'ai pas pu préparer cette action" in texte


async def test_une_vraie_reponse_apres_une_lecture_ne_relance_rien(client, monkeypatch):
    cartes, demandes, _ = await _jouer(client, monkeypatch, lambda t, _: [t("Tu n'as aucune tâche en retard.")])
    assert cartes == [] and len(demandes) == 2
