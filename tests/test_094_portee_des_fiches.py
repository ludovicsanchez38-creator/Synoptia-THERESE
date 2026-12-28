"""Une règle de réservation ne doit pas se glisser dans une grille de tarifs (29)."""

import json

import pytest
from app.models.entities import Contact, Project
from app.services import memory_cards
from app.services.memory_card_tools import MEMORY_CARD_TOOL

from tests.test_r2_3_outil import fournisseur  # noqa: F401

REGLE = {
    "kind": "preference",
    "subject": "Réservations – Les Vélos de la Valleuse",
    "title": "Aucun réservation sans premier versement de 30 %",
    "content": "Je ne réserve rien tant que je n'ai pas touché un premier versement de 30 %, c'est ma règle.",
}
TARIFS = (
    "Chaque été mes saisonniers annoncent les prix au petit bonheur. Fais-moi une page Word bien claire, "
    "en TTC : 36 € la journée, 62 € le week-end, 180 € la semaine, et le casque est compris",
    "Zut, le tandem ! C'est 58 € la journée. Et écris les noms en bleu, ça rappellera la mer",
)


async def lues(demande, *args):
    return {f["id"] for f in await memory_cards.lire_pour_chat(demande, "global", None, *args)}


@pytest.mark.parametrize("genre", ["preference", "correction"])
@pytest.mark.parametrize("demande", [
    *TARIFS, "jé eu le garaje pour la camionète cé reglé", "Fais-moi une affiche : fermé du 11 janvier au 5 février", "",
])
async def test_sans_indication_la_regle_ne_vaut_que_pour_son_sujet(db_session, genre, demande):
    fiche = await memory_cards.ecrire(REGLE | {"kind": genre})
    assert fiche["id"] in await lues("Que faut-il pour confirmer une réservation ?")
    assert fiche["id"] not in await lues(demande)


async def test_de_la_facture_aux_deux_tours_de_la_page_word(client, fournisseur):  # noqa: F811
    fournisseur[1].append(REGLE | {"relecture": "sujet"})
    phrase = (
        "Bonne nouvelle, le CSE des Câbleries Roussel part avec nous, leur devis est revenu signé. "
        + REGLE["content"] + " Fais-moi la facture qui va avec"
    )
    reponse = await client.post("/api/chat/send", json={"message": phrase, "stream": True})
    assert reponse.status_code == 200
    fiche, = (await memory_cards.lister())["items"]
    assert fiche["relecture"] == "sujet"
    fil = {}
    for demande in TARIFS:
        avant = len(fournisseur[2])
        reponse = await client.post("/api/chat/send", json={"message": demande, "stream": False, **fil})
        assert reponse.status_code == 200 and len(fournisseur[2]) > avant
        fil = {"conversation_id": reponse.json()["conversation_id"]}
        charge = json.dumps(fournisseur[2][avant:], ensure_ascii=False)
        assert fiche["id"] not in charge and REGLE["content"] not in charge
    await client.post("/api/chat/send", json={"message": "Rappelle-moi la règle de réservation", "stream": True})
    assert fiche["id"] in fournisseur[2][-1]["system"] and REGLE["content"] in fournisseur[2][-1]["system"]


@pytest.mark.parametrize("portee", ["sujet", "reponses"])
async def test_la_portee_declaree_decide_a_texte_identique(db_session, portee):
    champ = MEMORY_CARD_TOOL["function"]["parameters"]["properties"]["relecture"]
    assert set(champ["enum"]) == {"sujet", "reponses"}
    fiche = await memory_cards.ecrire({
        "kind": "preference", "subject": "Synthèse", "title": "Aller à l’essentiel",
        "content": "Garde seulement les conclusions.", "relecture": portee,
    })
    assert (fiche["id"] in await lues("Où en sommes-nous ?")) is (portee == "reponses")
    assert fiche["id"] in await lues("Rédige ma synthèse")


@pytest.mark.parametrize("lien", ["contact", "projet", "fait", "decision"])
async def test_la_portee_ne_franchit_aucun_lien(db_session, lien):
    contact, projet = Contact(first_name="Gaël"), Project(name="Chantier")
    db_session.add_all([contact, projet])
    await db_session.commit()
    ajout = {
        "contact": {"contact_id": contact.id}, "projet": {"project_id": projet.id},
        "fait": {"kind": "fait"}, "decision": {"kind": "decision", "reason": "La saison est courte."},
    }[lien]
    fiche = await memory_cards.ecrire(REGLE | ajout | {"relecture": "reponses"})
    assert fiche["id"] not in await lues(TARIFS[0])


async def test_une_correction_de_fond_ne_recycle_pas_une_portee_generale(db_session):
    fiche = await memory_cards.ecrire({
        "kind": "preference", "subject": "Concision", "title": "Synthèses", "content": "Va droit au but.",
        "relecture": "reponses",
    })
    assert fiche["id"] in await lues("Parle-moi du marché.")
    await memory_cards.ecrire({"id": fiche["id"], "version": 1, **REGLE})
    assert fiche["id"] not in await lues(TARIFS[0])
    assert fiche["id"] in await lues("Premier versement ?")


@pytest.mark.parametrize("demande", [
    "Pour la vitrine, présente mes prix sur une feuille avec les intitulés en couleur.",
    "La location du tandem passe à 48 € la journée, complète le barème.",
    "Les saisonniers s’y perdent. Peux-tu classer les montants TTC du moins cher au plus cher ?",
    "Le garagiste m’a rappelée, c’est réglé pour la camionnette.",
    "Je suis passé pour rien, préviens la boutique.",
    "Le confrère veut un papier en règle pour le prêt.",
    "J’ai vendu trois vélos, fais le point sur le stock.",
])
async def test_un_mot_du_recit_ne_suffit_pas(db_session, demande):
    fiche = await memory_cards.ecrire(REGLE | {"relecture": "sujet"})
    assert fiche["id"] not in await lues(demande)


@pytest.mark.parametrize("demande", [
    "Une réservation sans avance est-elle possible ?",
    "Quel est le premier versement prévu ?",
    "Retrouve ce que je t’ai dit sur les réservations.",
])
async def test_on_retrouve_la_regle(db_session, demande):
    fiche = await memory_cards.ecrire(REGLE | {"relecture": "sujet"})
    assert fiche["id"] in await lues(demande)


async def test_l_origine_inconnue_ne_peut_pas_devenir_generale(db_session):
    from app.models.entities import MemoryCard

    fiche = MemoryCard(
        kind="preference", subject="style", title="Concision", content="Écris peu.", relecture="reponses",
        dedup_key="ancienne", provenance_documents="inconnue",
    )
    db_session.add(fiche)
    await db_session.commit()
    assert fiche.id not in await lues("Quel temps fait-il ?")
    assert fiche.id in await lues("Concision")


@pytest.mark.parametrize("valeur", ["globale", ["reponses"], True, 1, None])
async def test_un_champ_invalide_ne_donne_pas_de_portee(db_session, valeur):
    with pytest.raises(memory_cards.RefusMemoire):
        await memory_cards.ecrire(REGLE | {"relecture": valeur})
    assert (await memory_cards.lister())["total"] == 0


async def test_le_sujet_explicite_prime_sur_une_ancienne_rubrique(db_session):
    fiche = await memory_cards.ecrire(REGLE | {"subject": "Rédaction", "relecture": "sujet"})
    assert fiche["id"] not in await lues(TARIFS[0])
    assert fiche["id"] in await lues("Une réservation pour demain ?")


@pytest.mark.parametrize("rubrique", ["style", "ton", "rédaction"])
async def test_une_ancienne_valeur_chiffree_ne_devient_pas_une_facon_de_repondre(db_session, rubrique):
    fiche = await memory_cards.ecrire(REGLE | {"subject": rubrique})
    assert fiche["id"] not in await lues(TARIFS[0])
    assert fiche["id"] in await lues("Une réservation pour demain ?")


async def test_le_champ_des_reponses_est_durable_dans_un_autre_fil(client, fournisseur):  # noqa: F811
    contenu = "Réponds en 3 lignes."
    fournisseur[1].append({
        "kind": "preference", "subject": "Concision", "title": "Longueur",
        "content": contenu, "relecture": "reponses",
    })
    await client.post("/api/chat/send", json={"message": contenu, "stream": True})
    fiche, = (await memory_cards.lister())["items"]
    assert fiche["relecture"] == "reponses"
    await client.post("/api/chat/send", json={"message": "Quelle heure est-il ?", "stream": True})
    assert contenu in fournisseur[2][-1]["system"]
    await client.post("/api/chat/send", json={"message": "Et à Paris ?", "stream": True, "include_memory": False})
    assert contenu not in fournisseur[2][-1]["system"]
