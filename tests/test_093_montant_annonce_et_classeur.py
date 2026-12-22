"""0.93, réunion des trois chasses : « la TVA du repas devient 6,42 € », et 0,06 € dans le fichier.

La formule écrite par le modèle (`=ROUND(E6*20%/120,2)`) est juste pour Excel, fausse pour la personne, et
rien ne le disait. Un montant annoncé et absent du classeur retouché rend la main au modèle une fois, puis
se lit sur la carte, avant l'accord. Note de frais inventée."""
import json

import openpyxl
import pytest
from app.models.entities import Conversation, Message
from app.services.retouche import CLE_A_REVOIR, poser_la_retouche
from app.services.retouche.annonce import (
    MARQUE_A_REVOIR,
    avis_des_montants,
    montants,
    montants_absents,
)
from app.services.retouche.commun import Bilan
from app.services.retouche.geste import recu, retoucher

DEMANDE = "La TVA du repas est à 20 %, corrige"
ANNONCE = "Je garde le montant TTC du repas à 38,50 € : avec une TVA de 20 % incluse, la TVA devient 6,42 €."


def contenu(formule):
    return ("| Date | Objet | Montant TTC | TVA |\n| --- | --- | --- | --- |\n| 03/12/2026 | Déjeuner client | 38.50 | " + formule + " |\n"
            "| 10/12/2026 | Hôtel | 82.00 | 7.45 |\n| Total |  | =SUM(C2:C3) | =SUM(D2:D3) |")


FAUSSE, JUSTE = contenu("=ROUND(C2*20%/120,2)"), contenu("=ROUND(C2*20/120,2)")


@pytest.fixture
def frais(tmp_path):
    classeur = openpyxl.Workbook()
    feuille = classeur.active
    for ligne in (["Date", "Objet", "Montant TTC", "TVA"], ["03/12/2026", "Déjeuner client", 38.5, 3.5], ["10/12/2026", "Hôtel", 82, 7.45],
                  ["Total", None, "=SUM(C2:C3)", "=SUM(D2:D3)"]):
        feuille.append(ligne)
    for rangee in feuille.iter_rows(min_row=2, min_col=3, max_col=4):
        for case in rangee:
            case.number_format = '#,##0.00" €"'
    chemin = tmp_path / "frais.xlsx"
    classeur.save(chemin)
    return chemin


@pytest.fixture
async def fil(db_session, frais):
    conversation = Conversation(title="Frais")
    db_session.add(conversation)
    await db_session.flush()
    db_session.add(Message(conversation_id=conversation.id, role="user", content=DEMANDE,
                           extra_data=json.dumps({"attachments": [{"path": str(frais), "name": frais.name}]})))
    await db_session.commit()
    return conversation.id


async def preparer(session, fil, texte, annonce=ANNONCE):
    arguments = {"format": "xlsx", "title": "Frais", "content": texte}
    return arguments, await poser_la_retouche(arguments, session, fil, DEMANDE, annonce)


async def test_la_formule_fausse_se_lit_sur_la_carte_et_repart_au_modele(db_session, fil):
    arguments, note = await preparer(db_session, fil, FAUSSE)
    avis = arguments["_retouche_ecran"]["avis"][0]
    assert "6,42 €" in avis and "0,06 €" in avis and "Déjeuner client" in avis
    revoir = arguments[CLE_A_REVOIR]
    assert revoir.startswith(MARQUE_A_REVOIR) and "20%/120" in revoir and "0,06 €" in revoir
    assert "6,42 €" in note


async def test_la_formule_juste_ne_dit_rien(db_session, fil):
    arguments, note = await preparer(db_session, fil, JUSTE)
    assert CLE_A_REVOIR not in arguments and "avis" not in arguments["_retouche_ecran"]
    assert "6,42 €" in note, "le modèle apprend ce que le fichier calcule"


async def test_l_avis_suit_le_fichier_cree(frais, tmp_path):
    bilan = retoucher("xlsx", frais, FAUSSE, tmp_path / "copie.xlsx", message=DEMANDE)
    bilan.avis.append(avis_des_montants(montants_absents(ANNONCE, DEMANDE, bilan), bilan))
    assert "0,06 €" in recu("frais.xlsx", bilan)


async def test_un_nombre_pose_sur_une_formule_demande_la_formule(db_session, tmp_path):
    """La TVA du repas se calculait à 10 % : « 6.42 » écrit à la place laissait 3,50 €, sans que le modèle sache pourquoi."""
    classeur = openpyxl.Workbook()
    for ligne in (["Date", "Objet", "Montant TTC", "TVA"], ["03/12/2026", "Déjeuner client", 38.5, "=ROUND(C2-C2/1.1,2)"], ["10/12/2026", "Hôtel", 82, 7.45],
                  ["Total", None, "=SUM(C2:C3)", "=SUM(D2:D3)"]):
        classeur.active.append(ligne)
    chemin = tmp_path / "frais.xlsx"
    classeur.save(chemin)
    fil = Conversation(title="Frais")
    db_session.add(fil)
    await db_session.flush()
    db_session.add(Message(conversation_id=fil.id, role="user", content=DEMANDE, extra_data=json.dumps({"attachments": [{"path": str(chemin), "name": chemin.name}]})))
    await db_session.commit()
    arguments, _ = await preparer(db_session, fil.id, contenu("6.42"))
    revoir = arguments[CLE_A_REVOIR]
    assert "=ROUND(C2-C2/1.1,2)" in revoir and "6.42" in revoir and "identique" not in revoir


@pytest.mark.parametrize("annonce,absents", [
    ("La TVA passe de 3,50 € à 6,42 €, soit 2,92 € de plus.", []),
    ("Le total TTC reste à **120,50 €**.", []),
    ("Le total de TVA devient 13,87 €.", []),
    ("Le total de TVA devient 13,95 €.", ["13,95 €"]),
    ("Le total devient 1\u202f240 €.", ["1 240 €"]),
    ("Deux lignes changent, le 03/12/2026, à 20 %, avant 17 h 30.", []),
])
def test_seul_un_montant_absent_du_fichier_se_signale(frais, tmp_path, annonce, absents):
    bilan = retoucher("xlsx", frais, JUSTE, tmp_path / "copie.xlsx", message=DEMANDE)
    assert montants_absents(annonce, DEMANDE, bilan) == absents


def test_un_word_ou_une_copie_sans_changement_ne_se_compare_pas():
    assert montants_absents(ANNONCE, "", Bilan(modifies=[("a", "b")])) == []
    assert montants_absents(ANNONCE, "", Bilan(valeurs=[1.0])) == []


def test_ce_qui_se_lit_comme_un_montant():
    assert montants("12 volets à 45 €, total 1 240,50 €, 5,5 % de TVA, 2026, 06 12 34 56 78") == {"45 €": 45.0, "1 240,50 €": 1240.5}


async def test_un_classeur_sans_aucun_changement_repart_au_modele(db_session, fil):
    """Vu à l'écran : 6,42 € annoncés, puis « une copie sans aucun changement » après l'accord."""
    arguments, note = await preparer(db_session, fil, contenu("3.50"))
    assert arguments[CLE_A_REVOIR].startswith(MARQUE_A_REVOIR) and "identique" in arguments[CLE_A_REVOIR]
    assert "identique" in note, "au second passage, la carte le dit"


@pytest.mark.parametrize("essais,attendue", [
    ([FAUSSE, JUSTE], JUSTE), ([contenu("3.50"), JUSTE], JUSTE), ([contenu("3.50"), FAUSSE, JUSTE], JUSTE), ([FAUSSE, FAUSSE], FAUSSE),
], ids=["formule-fausse", "sans-changement", "deux-motifs", "le-modele-insiste"])
async def test_dans_la_conversation_une_seule_carte_se_pose(client, monkeypatch, frais, essais, attendue):
    import httpx
    from app.services.consentements import enregistrer_accord
    from app.services.providers.base import LLMProvider

    from tests.test_chat_contact_puis_tache import flux_outils
    from tests.test_t4_7_rfc import evenements
    from tests.test_t4_7_rfc import preparer as moteur

    enregistrer_accord("llm", "openai", True, "3", [])
    enregistrer_accord("documents", "openai", True, "3", ["documents"])
    recus = []

    def reponse(texte):
        annonce = {"choices": [{"delta": {"content": ANNONCE}}]}
        return f"data: {json.dumps(annonce)}\n\n" + flux_outils(LLMProvider.SYNTHETIC, [("generate_document", {"format": "xlsx", "title": "Frais", "content": texte})])

    async def transport(requete):
        recus.append(requete.content.decode())
        fin = {"choices": [{"delta": {"content": "À valider."}, "finish_reason": "stop"}]}
        corps = reponse(essais[len(recus) - 1]) if len(recus) <= len(essais) else f"data: {json.dumps(fin)}\n\ndata: [DONE]\n\n"
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=corps)

    monkeypatch.setattr("app.services.path_security.validate_file_path", lambda p, *a, **k: __import__("pathlib").Path(p))
    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        moteur(monkeypatch, http)
        flux = evenements(await client.post("/api/chat/send", json={"message": DEMANDE, "stream": True, "file_paths": [str(frais)]}))
    cartes = [e["confirmation"]["arguments"] for e in flux if e["type"] == "confirmation_required"]
    assert len(cartes) == 1 and cartes[0]["content"] == attendue, [(e["type"], str(e.get("content"))[:200]) for e in flux]
    assert ("avis" in cartes[0]["_retouche_ecran"]) is (attendue == FAUSSE) and CLE_A_REVOIR not in cartes[0]
