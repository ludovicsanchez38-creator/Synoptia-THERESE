"""0.93 (Plateau, passe 1) : « fais un devis pour Mme Rolland », qui n'a pas de fiche.

Quatre fois sur quatre avec un vrai modèle : la carte de la fiche, « après
confirmation, je préparerai le devis », puis « Contact créé », et rien. Le
brouillon attend maintenant avec la fiche. Données inventées.
"""

import pytest
from app.routers import chat
from app.services import devis_du_contact
from app.services.providers.base import LLMProvider

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

DEMANDE = "Fais un devis pour Mme Rolland, 8 rue de la Mairie à Peipin : chauffe-eau 690 €, main d’œuvre 5 heures à 52 €. TVA 10 %."
FICHE = {"last_name": "Rolland", "address": "8 rue de la Mairie, Peipin"}
DEVIS = {"document_type": "devis", "lier_au_contact_en_attente": True, "lines": [
    {"description": "Chauffe-eau 200 litres", "quantity": 1, "unit_price_ht": 690, "tva_rate": 10},
    {"description": "Main d'œuvre", "quantity": 5, "unit_price_ht": 52, "tva_rate": 10},
]}


def _outils(*appels):
    return flux_outils(LLMProvider.SYNTHETIC, list(appels))


async def _confirmer(client, carte, fil):
    reponse = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": carte["confirmation_id"], "approved": True, "conversation_id": fil})
    assert reponse.status_code == 200, reponse.text
    return reponse.json()


@pytest.mark.parametrize("tours", [
    pytest.param([_outils(("create_contact", FICHE), ("create_invoice", DEVIS)), flux_texte("Tout est prêt.")], id="meme-tour"),
    pytest.param([_outils(("create_invoice", DEVIS), ("create_contact", FICHE)), flux_texte("Tout est prêt.")], id="devis-d-abord"),
    pytest.param([_outils(("create_contact", FICHE)), _outils(("create_invoice", DEVIS))], id="tour-suivant"),
    pytest.param([_outils(("create_contact", FICHE)), flux_texte("Après confirmation, je préparerai le devis."),
                  _outils(("create_invoice", DEVIS))], id="annonce-sans-appel"),
])
async def test_le_devis_suit_la_fiche(client, monkeypatch, tours):
    _, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, tours)
    assert set(cartes) == {"create_contact"}, "une seule carte à la fois"
    assert "Le devis te sera proposé juste après ton accord" in texte
    fil = cartes["create_contact"]["conversation_id"]
    suite, = (await _confirmer(client, cartes["create_contact"]["confirmation"], fil))["confirmations"]
    assert suite["tool_name"] == "create_invoice" and "Rolland" in suite["arguments"]["_contact_ecran"]
    assert (await client.get("/api/invoices/")).json() == [], "rien sans le second accord"
    await _confirmer(client, suite, fil)
    devis, = (await client.get("/api/invoices/")).json()
    contact, = (await client.get("/api/memory/contacts")).json()
    assert (devis["document_type"], devis["contact_id"], devis["status"]) == ("devis", contact["id"], "draft")
    assert devis["total_ttc"] == pytest.approx(1045.0)


async def test_la_limite_du_jour_ne_perd_ni_le_devis_ni_le_rappel(client, monkeypatch):
    """Fiche, devis et rappel préparés d'un coup, puis la limite de jetons : les trois cartes arrivent quand même."""
    controle = chat._controle_du_prompt
    passages = []

    def limite(*args, **kwargs):
        passages.append(1)
        verdict = controle(*args, **kwargs)
        return verdict if len(passages) == 1 else {**verdict, "allowed": False, "errors": ["La limite quotidienne est atteinte."]}

    monkeypatch.setattr(chat, "_controle_du_prompt", limite)
    tache = {"title": "Relancer Mme Rolland", "due_date": "2027-01-04", "lier_au_contact_en_attente": True}
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE + " Et rappelle-moi de la relancer lundi 4 janvier.", [
        _outils(("create_contact", FICHE), ("create_invoice", DEVIS), ("create_task", tache))])
    assert len(appels) == 1 and set(cartes) == {"create_contact"}
    oui = await _confirmer(client, cartes["create_contact"]["confirmation"], cartes["create_contact"]["conversation_id"])
    assert oui["confirmation"]["tool_name"] == "create_task"
    assert [c["tool_name"] for c in oui["confirmations"]] == ["create_invoice"]


@pytest.mark.parametrize("ordre", ["fiche-d-abord", "suites-d-abord"])
async def test_le_client_deja_fiche_a_ses_cartes_tout_de_suite(client, monkeypatch, ordre):
    """Le modèle recrée une fiche qui existe : le devis et le rappel ne se perdent pas avec elle."""
    contact = (await client.post("/api/memory/contacts", json=FICHE)).json()
    tache = {"title": "Relancer Mme Rolland", "due_date": "2027-01-04", "lier_au_contact_en_attente": True}
    appels_du_modele = [("create_contact", FICHE), ("create_invoice", DEVIS), ("create_task", tache)]
    if ordre == "suites-d-abord":
        appels_du_modele.reverse()
    appels, cartes, _ = await _jouer(client, monkeypatch, DEMANDE + " Et rappelle-moi de la relancer lundi 4 janvier.",
                                     [_outils(*appels_du_modele), flux_texte("C'est prêt.")])
    assert set(cartes) == {"create_invoice", "create_task"}
    assert "rattachée à la fiche existante" in str(appels[1])
    for carte in cartes.values():
        await _confirmer(client, carte["confirmation"], carte["conversation_id"])
    devis, = (await client.get("/api/invoices/")).json()
    rappel, = (await client.get("/api/tasks/")).json()
    assert devis["contact_id"] == rappel["contact_id"] == contact["id"]
    assert len((await client.get("/api/memory/contacts")).json()) == 1


async def test_sans_brouillon_obtenu_la_reponse_ne_promet_rien(client, monkeypatch):
    appels, cartes, texte = await _jouer(client, monkeypatch, DEMANDE, [
        _outils(("create_contact", FICHE)), flux_texte("Après confirmation, je préparerai le devis."), flux_texte("D'accord."),
    ])
    assert devis_du_contact.PHRASE_NON_PREPARE in texte and len(appels) == 3
    reponse = await _confirmer(client, cartes["create_contact"]["confirmation"], cartes["create_contact"]["conversation_id"])
    assert "confirmations" not in reponse


async def test_un_devis_sans_client_n_a_pas_de_carte(client, monkeypatch):
    """Le modèle oublie le client : la règle lui revient, aucune carte vouée à l'échec."""
    appels, cartes, _ = await _jouer(client, monkeypatch, "Fais un devis de 690 € HT, TVA 10 %.", [
        _outils(("create_invoice", {k: v for k, v in DEVIS.items() if k != "lier_au_contact_en_attente"})),
        flux_texte("Pour quel client ?"),
    ])
    assert not cartes and "n’a pas de client" in str(appels[1])


@pytest.mark.parametrize(("message", "attendu"), [
    (DEMANDE, True), ("Devis pour M. Teyssier : adoucisseur 980 €", True), ("Prépare la facture de la SCI Les Tilleuls", True),
    ("Il me faut un devis pour Mme Rolland", True), ("Facture-lui 3 heures de dépannage", True),
    ("Ajoute Mme Rolland, elle a signé le devis de mars", False), ("Fais-moi un devis en Word pour Mme Rolland", False),
    ("Crée la fiche de Mme Rolland", False), ("Fais un tableau Excel de mes factures", False),
])
def test_ce_qui_demande_un_devis(message, attendu):
    assert devis_du_contact.est_demande(message) is attendu
