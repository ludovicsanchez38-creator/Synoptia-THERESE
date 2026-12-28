"""0.94, retour d'un testeur du 28/12 (gestion de l'eau). Un refus dit quel mot l'a causé, et une fiche se range par le nom du projet.

« Sinon on devine » : une fiche sur un syndicat mixte était refusée sans dire que « syndicat » en était la cause. Et pour ranger une
fiche, le modèle recopiait l'identifiant interne du projet, que la garde prenait pour un secret. Données inventées."""

import json
from uuid import uuid4

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Conversation, MemoryCard, Message, Project
from app.services.memory_card_security import message_refus, motif_sensible
from app.services.memory_card_tools import conditions_de_relecture, executer_outil, texte_resultat
from sqlmodel import select

# --- Ce qu'un artisan demande de retenir ------------------------------------------------------------


@pytest.mark.parametrize("phrase", [
    "Le syndicat mixte du bassin est mon client", "Le syndicat départemental d'énergie paie à 45 jours", "Le syndicat des copropriétaires du 12 rue Grande a signé",
    "Envoyer les factures au syndic", "Mme Dupond est présidente du conseil syndical", "L'assemblée a voté le ravalement", "Le vote des travaux a lieu le 12 mars",
    "M. Martin est parti à la retraite", "Le livreur est déjà parti", "Tirer parti de la pente du terrain", "Prendre le parti de tout refaire en chêne",
    "Le mur d'enceinte fait 40 mètres", "Louer une enceinte pour la fête", "Rex, race berger allemand, est un chien craintif",
    "Politique tarifaire : pas de remise sous 500 €", "Politique d'annulation : 48 h avant",
])
def test_une_phrase_de_metier_se_retient(phrase):
    assert message_refus(phrase) is None


@pytest.mark.parametrize(("phrase", "mot"), [
    ("Le syndicat se réunit demain", "syndicat"), ("Paul est délégué syndical", "syndical"), ("Mme Roy suit un traitement", "traitement"), ("Zoé est enceinte de six mois", "enceinte"),
    ("Mme Petit est diabétique", "diabétique"), ("M. Roche est handicapé", "handicapé"), ("Il est membre d'un parti", "parti"), ("Paul est parti rejoindre le parti socialiste", "parti"),
    ("M. Petit vote à gauche", "vote"), ("Elle est de race noire, comme son chien", "race"), ("Paul va au centre médical chaque semaine", "médical"),
    ("Le diagnostic amiante est fait", "diagnostic"), ("Il va à la messe", "messe"), ("Lucas est adhérent à la CGT", "CGT"),
    ("Traitement du bois de la charpente", "Traitement"), ("Mme Roy a une place handicapée", "handicapée"), ("Paul est au centre de santé", "santé"),
    ("Elle est de race peule. Son chien est vieux", "race"),
])
def test_le_refus_nomme_le_mot_et_dit_quoi_faire(phrase, mot):
    refus = message_refus(phrase)
    assert f"à cause du mot « {mot} »" in refus and "redis ta phrase sans lui" in refus
    assert phrase not in refus


@pytest.mark.parametrize(("phrase", "secret", "annonce"), [
    ("Le mot de passe du portail est Soleil!2026", "Soleil", "« mot de passe »"), ("smtp_passwd = Factice83", "Factice83", "password"), ("clé api : zx81-factice", "zx81", "« cle api »"),
    ("sk-factice1234567890", "factice1234567890", "longue suite"), ("Bearer jetonFictif0123456789012345", "jetonFictif", "« bearer »"),
    ("FR76 3000 6000 0112 3456 7890 189", "3000 6000", "numéro de compte ou de carte"), ("4111 1111 1111 1111", "4111", "numéro de compte ou de carte"),
    ("Série abcd1234efgh5678ijkl9012mnop", "abcd1234", "longue suite"),
])
def test_un_secret_ne_se_cite_jamais(phrase, secret, annonce):
    refus = message_refus(phrase)
    assert refus and annonce in refus and secret not in refus


def test_un_refus_garde_son_motif():
    assert motif_sensible("Le syndicat se réunit demain") == "une appartenance syndicale"


# --- Ranger par le nom -------------------------------------------------------------------------------


@pytest.fixture
async def eau(client):
    projets = {"bassin": Project(name="Bassin de la Durance"), "nord": Project(name="Réseau nord"), "sud": Project(name="Réseau sud")}
    delorme = Contact(first_name="Martine", last_name="Delorme")
    async with get_session_context() as session:
        session.add_all([*projets.values(), delorme])
        await session.commit()
        return {nom: p.id for nom, p in projets.items()} | {"delorme": delorme.id}


async def _retenir(phrase, projet=None, **arguments):
    async with get_session_context() as session:
        fil = Conversation(title="Fil", project_id=projet)
        session.add(fil)
        await session.flush()
        session.add(Message(conversation_id=fil.id, role="user", content=phrase))
        await session.commit()
        cle = fil.id
    rendu = await executer_outil({"kind": "fait", "subject": "vanne", "title": "Vanne 12", "content": "La vanne 12 est à changer", **arguments},
                                 scope="project" if projet else "global", scope_id=projet, conversation_id=cle, contient_documents=False)
    async with get_session_context() as session:
        return rendu, (await session.execute(select(MemoryCard))).scalars().all()


PHRASE = "Note dans le projet Bassin de la Durance que la vanne 12 est à changer"


@pytest.mark.parametrize("facon", ["nom", "nom court", "avec le mot projet", "identifiant", "identifiant dans le texte", "identifiant dans la raison et le titre"])
async def test_la_fiche_se_range_dans_le_projet_nomme(eau, facon):
    cle = eau["bassin"]
    rendu, [fiche] = await _retenir(PHRASE, **{
        "nom": {"project_id": "Bassin de la Durance"}, "nom court": {"project_id": "bassin"}, "avec le mot projet": {"project_id": "Projet Bassin de la Durance"},
        "identifiant": {"project_id": cle}, "identifiant dans le texte": {"content": f"La vanne 12 est à changer (projet {cle})"},
        "identifiant dans la raison et le titre": {"project_id": cle, "title": f"Vanne 12 - projet {cle}", "reason": f"project_id: {cle}"},
    }[facon])
    assert rendu["success"], rendu
    assert (fiche.project_id, fiche.content) == (cle, "La vanne 12 est à changer") and cle not in f"{fiche.title}{fiche.reason}{fiche.subject}"
    assert rendu["projet"] == "Bassin de la Durance"
    texte = texte_resultat(rendu)
    assert "dans le projet « Bassin de la Durance »" in json.loads(texte)["confirmation"]
    assert "elle est relue dans les conversations de ce projet" in conditions_de_relecture([texte])
    assert "quand une conversation porte sur ce sujet" not in texte


@pytest.mark.parametrize(("phrase", "projet", "dit"), [
    ("Range dans le projet Fontaine que la vanne 12 est à changer", "Fontaine", "Je ne trouve pas de projet « Fontaine »"),
    ("Range dans le projet Réseau que la vanne 12 est à changer", "Réseau", "Plusieurs projets correspondent à « Réseau »"),
])
async def test_au_doute_l_application_demande_et_n_ecrit_rien(eau, phrase, projet, dit):
    rendu, fiches = await _retenir(phrase, project_id=projet)
    assert rendu["success"] is False and dit in rendu["message"] and "n’est pas encore enregistrée" in rendu["message"] and not fiches


async def test_sans_projet_nomme_la_fiche_reste_generale(eau):
    """Rangée dans un projet que la personne n'a pas dit, elle ne se relirait plus ici."""
    rendu, [fiche] = await _retenir("Note que la vanne 12 est à changer", project_id=eau["bassin"])
    assert rendu["success"] and fiche.project_id is None and "projet" not in rendu


async def test_depuis_un_projet_la_cloison_tient(eau):
    async with get_session_context() as session:
        prive = Project(name="Affaire confidentielle", scope="project", scope_id=str(uuid4()))
        session.add(prive)
        await session.commit()
        cle = prive.id
    for vise in ("Affaire confidentielle", cle):
        rendu, fiches = await _retenir("Note dans le projet Affaire confidentielle que la vanne 12 est à changer", projet=eau["bassin"], project_id=vise)
        assert rendu["success"] is False and cle not in rendu["message"] and not fiches


@pytest.mark.parametrize(("vise", "liee"), [("Mme Delorme", True), ("Martine Delorme", True), ("M. Inconnu", False)])
async def test_la_personne_aussi_se_dit_par_son_nom(eau, vise, liee):
    rendu, [fiche] = await _retenir("Note que chez Mme Delorme la vanne 12 est à changer", contact_id=vise)
    assert rendu["success"], rendu
    assert fiche.contact_id == (eau["delorme"] if liee else None)


async def test_un_identifiant_dicte_par_la_personne_reste(eau):
    cle = eau["bassin"]
    rendu, [fiche] = await _retenir(f"Retiens que le projet {cle} attend la vanne 12", content=f"Le projet {cle} attend la vanne 12")
    assert rendu["success"], rendu
    assert cle in fiche.content
