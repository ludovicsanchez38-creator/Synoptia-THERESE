"""Relecture d'une dictée avant la carte et avant une réponse sans outil, 25 à 29."""
import json

import httpx
import pytest
from app.services.oreille import (
    MARQUE_LECTURE,
    lecture_a_revoir,
    mots_mal_lus,
    note_de_lecture,
)

from tests.test_t4_5_chemins_differes import texte_sse
from tests.test_t4_7_rfc import appel_outil, evenements, preparer

BON = "é an violé sa done koi"
TARIFS = "jé zapé le déplacement pour un devi, 35 euro. é mé lé non an bleu"
LU = "J'ai zappé le déplacement pour un devis, 35 euros. Et mets les {} en bleu"


@pytest.mark.parametrize(("demande", "lecture", "mot"), [
    (BON, "Et en voilà, ça donne quoi ?", "violé"),
    (TARIFS, LU.format("montants"), "non"),
])
def test_la_mauvaise_lecture_revient_avant_la_carte(demande, lecture, mot):
    assert mots_mal_lus(demande, lecture) == [mot]
    avis = lecture_a_revoir(demande, lecture)
    assert avis and avis.startswith(MARQUE_LECTURE) and f"« {mot} »" in avis


@pytest.mark.parametrize(("demande", "lecture"), [
    (BON, "Et en violet, ça donne quoi ?"),
    (TARIFS, LU.format("noms")),
    ("beurk, remé le come il été", "Beurk, remets-le comme il était."),
])
def test_la_lecture_fidele_passe_des_la_premiere_carte(demande, lecture):
    assert mots_mal_lus(demande, lecture) == []
    assert lecture_a_revoir(demande, lecture) is None


def test_la_palette_est_proposee_avant_meme_le_choix_de_l_outil():
    note = note_de_lecture([BON], document=True)
    assert "violet" in note and "voilà" not in note
    assert "violet" not in note_de_lecture(["beurk, remé le come il été", BON], document=True)
    assert "violet" not in note_de_lecture(["cé bon pour demain"], document=True)


@pytest.mark.parametrize(("demande", "lecture"), [
    ("é en violé tu peu me le montré", "Et en violet, tu peux me le montrer ?"),
    ("fé lé titres an violé", "Fais les titres en violet"),
    ("é si on le mété an violé", "Et si on le mettait en violet ?"),
])
def test_la_couleur_reste_une_possibilite(demande, lecture):
    assert "violet" in note_de_lecture([demande], document=True)
    assert "violet" not in note_de_lecture([demande])
    assert mots_mal_lus(demande, lecture) == []
    assert mots_mal_lus(demande, lecture.replace("violet", "voilà")) == ["violé"]


@pytest.mark.parametrize(("demande", "lecture"), [
    ("lé non en bleu stp", "Les noms en bleu stp"),
    ("mé du bleu sur lé non dé prestation", "Mets du bleu sur les noms des prestations"),
    ("é pour lé non tu peu lé passé en bleu", "Et pour les noms tu peux les passer en bleu"),
])
def test_une_nasale_finale_ne_change_pas_la_premiere_consonne(demande, lecture):
    assert mots_mal_lus(demande, lecture) == []
    assert mots_mal_lus(demande, lecture.replace("noms", "montants")) == ["non"]


@pytest.mark.parametrize(("demande", "lecture"), [
    ("remé lé couleur du débu", "Remets les couleurs du début"),
    ("cé pas ça, remé le come avan", "C’est pas ça, remets-le comme avant"),
    ("nan, jé préféré la version davan", "Non, j’ai préféré la version d’avant"),
])
def test_la_suite_ne_repropose_pas_la_couleur(demande, lecture):
    assert "violet" not in note_de_lecture([demande, BON], document=True)
    assert mots_mal_lus(demande, lecture) == []


@pytest.fixture
async def carte(client, monkeypatch):
    from app.services.consentements import enregistrer_accord

    for finalite in ("llm", "documents"):
        enregistrer_accord(finalite, "openai", True, "3", ["memory_cards_r2_v1"])
    envois, appels = [], []

    async def transport(req):
        envois.append(json.loads(req.content))
        i = len(envois) - 1
        texte = appel_outil("generate_document", appels[i]) if i < len(appels) else texte_sse("À vérifier.")
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, text=texte)

    async def demander(demande, propositions, **options):
        envois.clear()
        appels[:] = propositions
        reponse = await client.post("/api/chat/send", json={
            "message": demande, "include_memory": False, "stream": True, **options,
        })
        flux = evenements(reponse)
        cartes = [e for e in flux if e.get("type") == "confirmation_required"]
        assert len(cartes) == 1, [(e["type"], e.get("content")) for e in flux]
        if len(propositions) == 2:
            assert len(envois) >= 2 and MARQUE_LECTURE in json.dumps(envois[1], ensure_ascii=False)
        return cartes[0]["conversation_id"], cartes[0]["confirmation"], envois[0]["messages"][0]["content"]

    async with httpx.AsyncClient(transport=httpx.MockTransport(transport)) as http:
        preparer(monkeypatch, http)
        yield demander


async def valider(client, fil, proposition):
    from app.services.skills import get_skills_registry

    confirmation = await client.post("/api/chat/confirm-tool", json={
        "confirmation_id": proposition["confirmation_id"], "approved": True, "conversation_id": fil,
    })
    resultat = confirmation.json()
    assert resultat.get("status") == "executed" and resultat.get("skill_files"), resultat
    fichier, = resultat["skill_files"]
    return get_skills_registry().output_dir / fichier["file_name"]


async def verifier_bon(client, carte, source):
    from app.services.file_parser import extract_text
    from app.services.retouche.couleurs import couleur_principale, meme_teinte, palette
    from app.services.skills import init_skills

    await init_skills()
    avant = source.read_bytes()
    contenu = extract_text(source)
    base = {"format": "docx", "title": "Bon", "content": contenu, "reprise": "corriger"}
    erreur = base | {"lecture": "Et en voilà, ça donne quoi ?", "content": "Un résumé"}
    violet = base | {"lecture": "Et en violet, ça donne quoi ?", "couleur_generale": "violet"}
    fil, proposition, systeme = await carte(BON, [erreur, violet], file_paths=[str(source)])
    assert "violet" in systeme
    assert "violet" in proposition["arguments"]["_retouche_ecran"]["bilan"]
    copie = await valider(client, fil, proposition)
    assert meme_teinte(couleur_principale("docx", copie), "6D3FA8")
    assert extract_text(copie) == contenu
    retour = base | {"couleur_generale": "origine"}
    _, seconde, _ = await carte("beurk, remé le come il été", [retour], conversation_id=fil)
    rendu = await valider(client, fil, seconde)
    assert palette("docx", rendu) == palette("docx", source)
    assert extract_text(rendu) == contenu and source.read_bytes() == avant


async def test_le_bon_violet_et_le_retour_apres_accord(client, carte, tmp_path):
    from tests.test_093_la_couleur_d_apres import _ordre

    await verifier_bon(client, carte, _ordre(tmp_path))


async def verifier_tarifs(client, carte, contenu, noms, prix):
    from app.services.skills import init_skills
    from docx import Document

    await init_skills()
    base = {"format": "docx", "title": "Tarifs", "content": contenu, "une_page": True}

    def lire(lecture, zones):
        return base | {"lecture": LU.format(lecture), "a_colorer": [{"texte": t, "couleur": "bleu"} for t in zones]}

    fil, proposition, _ = await carte(TARIFS, [lire("montants", prix), lire("noms", noms)])
    touches = proposition["arguments"]["_style_demande"]["mots"]
    assert {t["texte"] for t in touches} == set(noms)
    chemin = await valider(client, fil, proposition)
    doc = Document(chemin)
    paragraphes = [*doc.paragraphs, *(p for t in doc.tables for ligne in t.rows for c in ligne.cells for p in c.paragraphs)]
    bleu = "".join(r.text for p in paragraphes for r in p.runs if str(r.font.color.rgb) == "1F5FBF")
    texte = " ".join(p.text for p in paragraphes)
    assert all(n in bleu for n in noms)
    assert all(m in texte and m not in bleu for m in prix)


async def test_le_bleu_sur_les_noms_seuls_dans_le_word(client, carte):
    await verifier_tarifs(
        client, carte, "# Tarifs\n\nPose : 58,00 €\n\nDéplacement : 35,00 €",
        ["Pose", "Déplacement"], ["58,00 €", "35,00 €"],
    )
