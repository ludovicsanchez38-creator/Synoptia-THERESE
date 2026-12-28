"""Une note du reçu recopiée ne remplace ni une réponse ni une carte de révision."""


from uuid import uuid4

import pytest
from app.models.database import get_session_context
from app.models.entities import Conversation, Message
from app.routers import chat
from app.services.providers.base import LLMProvider
from app.services.recu_du_document import extra_du_recu
from app.services.tool_confirmations import arguments_en_attente

from tests.test_092_relance_annoncee_sans_outil import _jouer, flux_texte
from tests.test_chat_contact_puis_tache import flux_outils

ORIGINE = "## Le marché\n- Samedi\n\n---\n\n## Lieu\n- Le port\n\n---\n\n## Prix\n- 15 €\n\n---\n\n## Pluie\n- Sous la halle\n\n---\n\n## Retour\n- Dimanche"
VERSION = ORIGINE.replace("## Pluie\n- Sous la halle\n\n---\n\n", "")
NOTE = ("Je prépare la nouvelle version. Tu confirmes la carte.\n\n"
        "[Où l'utilisateur retrouve ce fichier : sur sa carte « Fichier généré » dans cette conversation.]\n"
        "[Contenu transmis pour cette version :]\n" + VERSION)


async def _suite(client, monkeypatch, demande, note=NOTE, *, outil=True, contenu=VERSION):
    fil = str(uuid4())
    fichiers = [{"file_name": "Marché.pptx", "format": "pptx", "file_id": "diapo"}]
    async with get_session_context() as session:
        session.add(Conversation(id=fil, title="Le marché du port"))
        await session.flush()
        recu = Message(conversation_id=fil, role="assistant", model=chat.MODELE_RECU_CONFIRME,
                       content="Document PPTX créé : Marché.pptx.", extra_data=extra_du_recu(fichiers, {"content": ORIGINE}))
        chat.memoriser_provenance(recu, False)
        session.add(recu)

    poster = client.post

    async def dans_le_fil(chemin, **options):
        if chemin == "/api/chat/send":
            options["json"]["conversation_id"] = fil
        return await poster(chemin, **options)

    monkeypatch.setattr(client, "post", dans_le_fil)
    appel = flux_outils(LLMProvider.SYNTHETIC, [("generate_document", {
        "format": "pptx", "title": "Le marché", "content": contenu,
    })])
    reponses = [flux_texte(note), appel if outil else flux_texte("D’accord."), flux_texte("Vérifie les quatre diapositives.")]
    appels, cartes, texte = await _jouer(client, monkeypatch, demande, reponses)
    historique = (await client.get(f"/api/chat/conversations/{fil}/messages")).json()
    return appels, cartes, texte, historique[-1]["content"]


async def test_ne_pas_imprimer_le_recu_et_retrouver_la_carte(client, monkeypatch):
    appels, cartes, texte, garde = await _suite(client, monkeypatch, "supprime la 4")
    assert "Où l'utilisateur" not in texte and "Contenu transmis" not in texte
    assert "Je prépare" in texte and "## Retour" in texte and texte == garde
    assert set(cartes) == {"generate_document"}
    assert len(appels) == 3
    assert [t["function"]["name"] for t in appels[1]["tools"]] == ["generate_document"]
    cle = cartes["generate_document"]["confirmation"]["confirmation_id"]
    assert arguments_en_attente(cle, fil=cartes["generate_document"]["conversation_id"])["content"] == VERSION
    assert "## Pluie" not in texte


async def test_si_la_relance_echoue_la_personne_le_sait(client, monkeypatch):
    appels, cartes, texte, garde = await _suite(client, monkeypatch, "supprime la 4", outil=False)
    assert len(appels) == 2 and not cartes
    assert "Redemande-la moi" in texte and "Contenu transmis" not in texte
    assert garde == texte


def test_relecture_et_decoupe_des_notes_du_recu():
    from app.services.notes_du_logiciel import FiltreNotesDuLogiciel, retirer_notes_du_logiciel
    from app.services.recu_du_document import OU_RETROUVER_LE_FICHIER

    debut = "La version est à vérifier.\n"
    fin = "Voici les nouvelles pages [à revoir]."
    for note in [OU_RETROUVER_LE_FICHIER.strip(), "[Contenu transmis pour cette version :]",
                 "[Contenu que tu as transmis pour créer ce fichier, tel quel :]", "[Où l’utilisateur retrouve ce fichier : sur la carte.]"]:
        phrase = debut + note + "\n" + fin
        assert retirer_notes_du_logiciel(phrase) == debut + fin
        filtre = FiltreNotesDuLogiciel()
        assert "".join(filtre.pousser(c) for c in phrase) + filtre.vider() == debut + fin
    assert retirer_notes_du_logiciel("[Contenu transmis au client]") == "[Contenu transmis au client]"


@pytest.mark.parametrize("demande", [
    "Sans la page sur la pluie, s’il te plaît.",
    "La quatrième ne me sert plus, enlève-la.",
    "On passe directement des prix au retour.",
])
async def test_le_recu_est_reconnu_quels_que_soient_les_mots(client, monkeypatch, demande):
    appels, cartes, texte, garde = await _suite(client, monkeypatch, demande)
    assert "Où l'utilisateur" not in texte and "Contenu transmis" not in texte
    assert len(appels) == 3 and set(cartes) == {"generate_document"}
    assert "## Retour" in texte and texte == garde


async def test_une_seule_note_de_localisation_ne_demande_pas_de_creation(client, monkeypatch):
    reponse = "Regarde dans le fil.\n[Où l’utilisateur retrouve ce fichier : sur sa carte.]"
    appels, cartes, texte, garde = await _suite(client, monkeypatch, "Où est-il ?", reponse)
    assert len(appels) == 1 and not cartes
    assert "Regarde dans le fil." in texte and "Où l’utilisateur" not in texte and texte == garde
