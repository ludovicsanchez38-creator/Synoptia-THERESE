"""Les mots courts de la dictée doivent être corroborés. Rien n'est fait sans accord."""
import pytest
from app.models.entities import Task
from app.services.taches_evoquees import evoque

from tests.test_092_relance_annoncee_sans_outil import _jouer, _noms_offerts, flux_texte
from tests.test_093_changer_depuis_la_conversation import outils, ranger, relire

CAS = [
    ("Réparer la selle de course", "la sele jé réparé", "La selle, je l’ai réparée."),
    ("Préparer la pâte à pain", "jé préparé la pate", "J’ai préparé la pâte."),
    ("Emballer la robe en lin", "la robe cé fé jé embalé", "La robe, c'est fait, je l'ai emballée."),
]


@pytest.mark.parametrize(("titre", "message", "lecture"), CAS)
async def test_la_seconde_lecture_rappelle_la_tache_sans_la_terminer(client, monkeypatch, titre, message, lecture):
    await ranger(Task(id="unique", title=titre))
    demande = {"quoi": "tache", "geste": "terminer", "cible": titre}
    appels, cartes, _ = await _jouer(client, monkeypatch, message, [
        flux_texte(f"Je comprends « {lecture} » Merci."),
        outils(("modifier_ou_annuler", demande)), flux_texte("Vérifiez.")])
    assert "modifier_ou_annuler" in cartes
    assert _noms_offerts(appels[1]) == {"modifier_ou_annuler"}
    assert titre in appels[1]["messages"][0]["content"]
    carte = cartes["modifier_ou_annuler"]
    assert carte["confirmation"]["arguments"]["geste"] == "terminer"
    assert (await relire(Task, "unique")).status == "todo"
    oui = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation"]["confirmation_id"], "approved": True, "conversation_id": carte["conversation_id"]})
    assert oui.json()["status"] == "executed"
    assert (await relire(Task, "unique")).status == "done"


@pytest.mark.parametrize(("titre", "message", "_lecture"), CAS)
def test_le_verbe_et_un_nom_court_se_confirment(titre, message, _lecture):
    assert evoque(message, titre)
    assert not evoque(message, "Envoyer le devis")
    assert not evoque("jé terminé", titre)


@pytest.mark.parametrize(("message", "lecture"), [
    ("jé pa réparé la sele", "Je n’ai pas réparé la selle."),
    ("la sele jé réparé ?", "J'ai réparé la selle ?"),
    ("jé réparé la roue", "J'ai réparé la selle."),
    ("jé réparé la sele, devis pour Lina", "J'ai réparé la selle, devis pour Lina."),
])
async def test_pas_de_relance_si_le_sens_ou_le_sujet_manque(client, monkeypatch, message, lecture):
    await ranger(Task(id="unique", title=CAS[0][0]))
    appels, cartes, _ = await _jouer(client, monkeypatch, message, [flux_texte(f"Je comprends « {lecture} »")])
    assert len(appels) == 1 and not cartes


async def test_la_relance_ne_peut_pas_annuler_une_tache(client, monkeypatch):
    titre, message, lecture = CAS[0]
    await ranger(Task(id="unique", title=titre))
    _, cartes, texte = await _jouer(client, monkeypatch, message, [
        flux_texte(f"Je comprends « {lecture} »"),
        outils(("modifier_ou_annuler", {"quoi": "tache", "geste": "annuler", "cible": titre}))])
    assert not cartes and "reste ouverte" in texte
    assert (await relire(Task, "unique")).status == "todo"
