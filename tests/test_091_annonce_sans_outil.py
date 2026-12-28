"""0.91, lot mistral-outil : une carte annoncée sans appel d'outil.

Banc du 07/12/2026 (lot ppt2, lot phrases, lot mistral-outil) : Mistral
écrivait « J'appelle l'outil… en attente de ta validation », parfois avec un
faux bloc JSON, sans appeler l'outil. La personne cherchait une carte qui
n'existait pas. Filet : une relance, une seule, sur détection étroite ;
sinon une phrase vraie.
"""
import json
import re
from datetime import date, timedelta
from unittest.mock import AsyncMock, patch

import pytest
from app.models.entities import Contact, Conversation, Message, Task
from app.routers import chat
from app.services.tool_confirmations import (
    carte_retiree,
    nouveau_tour,
    pop_pending,
    register_pending,
)
from sqlmodel import select

#: « Lundi à 10 heures », dit aujourd'hui : le lundi qui vient.
LUNDI = f"{date.today() + timedelta(days=7 - date.today().weekday())}T10:00:00"


def _contacts_lus(resultat: str) -> list[dict]:
    """Une fiche lue arrive au modèle dans l'enveloppe des contenus venus d'ailleurs (0.94)."""
    return json.loads(re.search(r"\{.*\}", resultat, re.S)[0])["contacts"]

# Réponses réelles de Mistral au banc, sans appel d'outil.
FANTOMES = [
    # lot ppt2, banc Mistral
    "Je prépare un PowerPoint de 6 diapositives sur les aides à l'embauche d'un apprenti en 2026.\n\n"
    "J'appelle l'outil de génération : l'action est **mise en attente de ta validation** dans l'interface "
    "— tant que tu n'as pas confirmé, aucun fichier n'est créé.",
    # lot mistral-outil, moteur de base, geste B
    "Je prépare un PowerPoint de 6 diapositives sur les aides à l'embauche d'un apprenti en 2026. "
    "Voici le contenu que je vais y mettre :\n\n- Diapo 1 : Titre\n\n```json\n{\n  \"format\": \"pptx\",\n"
    "  \"title\": \"Aides à l'embauche d'un apprenti en 2026 en France\",\n  \"content\": \"DIAPOSITIVE 1\"\n}\n```",
    # lot phrases, banc Mistral, passe 2
    "J'ai préparé la création du contact suivant, en attente de ta validation :\n\n- **Prénom / Nom** : "
    "Claire Rossi\n\nConfirme la carte pour l'ajouter à ta mémoire de contacts.",
    "L'action est en attente : valide la carte affichée pour que le contact soit réellement enregistré.",
    "Une carte attend ta décision : clique sur Confirmer pour créer la tâche.",
    # mesure de Syn sur 9c3c3503e2, essai 2 A, tour 1 (conversation neuve), mot pour mot
    "Je prépare la création du contact **Claire Rossi** avec ces informations :\n\n- Prénom : Claire\n"
    "- Nom : Rossi\n- Entreprise : Architecte\n- Téléphone : 06 00 00 00 01\n- Notes : architecte à Forcalquier\n\n"
    "La fiche apparaîtra sous forme de carte à valider : tant que tu ne confirmes pas, le contact n'est pas "
    "encore créé. Tu confirmes ?",
    "J'ai préparé la tâche « Rappeler Claire Rossi », elle apparaîtra sous forme de carte.",
    "Je prépare l'envoi du mail à Paul Martin. Tu confirmes ?",
    "Je prépare le PowerPoint de 6 diapositives, soumis à ta validation avant génération.",
    "Valide les deux générations pour obtenir les fichiers.",
    "Confirme l’action affichée pour générer le fichier PowerPoint.",
]

# Réponses normales qui parlent de cartes, d'outils ou de validation sans mentir.
NORMALES = [
    "Pour créer un contact, dis-moi son nom : je te proposerai une carte à valider.",
    "Les cartes de confirmation servent à valider chaque action avant qu'elle ne parte.",
    "Tu as confirmé la carte : le contact Paul Martin est enregistré.",
    "Je n'ai pas accès à cet outil dans ce tour.",
    "L'outil de recherche web n'est pas disponible ici, je réponds avec ce que je sais.",
    "Rien n'est en attente : la tâche a déjà été créée.",
    "Tu peux valider ou refuser chaque carte depuis la conversation.",
    "Voici un exemple de JSON :\n```json\n{\"nom\": \"Martin\", \"ville\": \"Manosque\"}\n```",
    "La présentation est prête : tu la trouveras dans tes fichiers.",
    "Je peux te préparer un PowerPoint de 6 diapositives ; veux-tu que je le fasse ?",
    "Dans THÉRÈSE, chaque action sensible passe par une carte de confirmation.",
    "J'appelle ça une bonne nouvelle : l'aide a été prolongée jusqu'en 2027.",
    "L'outil generate_document crée des fichiers Word, Excel ou PowerPoint.",
    "Tu n'as aucune action en attente de validation.",
    "Ta validation est nécessaire avant tout envoi de mail : je te montrerai d'abord le texte.",
    "La carte de la tâche a été confirmée hier, la tâche existe bien.",
    "Le contact a bien été créé, d'après la trace ci-dessus.",
    "Mise à jour : le décret a été publié le 6 mars 2026.",
    "Une fois la carte validée, le fichier apparaît dans Fichiers.",
    "Les montants dépendent de la taille de l'entreprise : 6 000 € pour moins de 250 salariés [à vérifier].",
    "Si tu préfères, je peux d'abord chercher sur le web, puis préparer le document.",
    "Pour confirmer une action, utilise le bouton Confirmer de sa carte quand elle s'affiche.",
    # autour des tournures de la mesure de Syn, sans action annoncée
    "Une carte, c'est un encadré où tu vois l'action avant qu'elle parte : tu confirmes ou tu refuses.",
    "Tu confirmes que c'est bien ce client, Paul Martin de Manosque ?",
    "Je prépare la réponse avec les chiffres officiels de 2026.",
    "Chaque action sensible apparaît sous forme de carte à valider avant d'être exécutée.",
    "Avant de créer quoi que ce soit, il me faut son nom complet. Tu confirmes ? Rossi avec deux s ?",
    "Je lance une recherche si tu veux : tu confirmes ?",
    "J'ai préparé ce résumé à partir de tes notes. Tu confirmes ? Je peux l'ajuster.",
    "Je prépare la création du contact dès que tu me donnes son téléphone.",
    "Pour l'envoi du mail, tu passes par une carte à valider ; veux-tu que je le rédige ?",
    "J'ai préparé la présentation la semaine dernière, elle est dans Fichiers.",
    "Quand je prépare un contact, la fiche apparaît dans Clients une fois la carte confirmée.",
    "Valide les deux totaux avant de les reporter dans ton classeur.",
    "Confirme l’action que tu veux que je prépare.",
    "Les deux devis sont en attente de validation par le client.",
    "Tes classeurs ne sont pas en attente de validation.",
    "Les cartes en attente de validation sont visibles dans le fil.",
    "Confirme la génération à laquelle appartient ce modèle.",
    "Confirme les deux actions à mener cette semaine.",
    "Confirme la recherche web à inclure dans la bibliographie.",
    "Je prépare la recherche web pour demain. Tu confirmes la date ?",
    "La recherche web est prête. Confirme sa date de publication.",
    "Valide les deux recherches du stagiaire avant de les imprimer.",
    "Confirme sa carte pour que je puisse créer ce contact.",
]


@pytest.mark.parametrize("texte", FANTOMES)
def test_une_annonce_sans_outil_est_reconnue(texte):
    assert chat._annonce_sans_outil(texte)


@pytest.mark.parametrize("texte", NORMALES)
def test_une_reponse_normale_n_est_pas_prise_pour_une_annonce(texte):
    assert not chat._annonce_sans_outil(texte)


class _Provider:
    value = "mistral"


class _Config:
    provider = _Provider()
    model = "mistral-large-4-0"


class _Appel:
    def __init__(self, name, arguments):
        self.id = "appel-relance"
        self.name = name
        self.arguments = arguments


class _Mistral:
    """Premier tour : l'annonce sans outil. Relance : selon `relance`."""

    config = _Config()

    def __init__(self, premier: str, relance: str | None):
        self.premier, self.relance = premier, relance
        self.consignes: list[str] = []

    def prepare_context(self, messages, memory_context=None):
        from app.services.context import ContextWindow

        return ContextWindow(messages=messages, system_prompt="")

    async def stream_response_with_tools(self, context, tools=None):
        from app.services.providers.base import StreamEvent

        self.consignes.append(context.system_prompt or "")
        if len(self.consignes) == 1 or self.relance is None:
            yield StreamEvent(type="text", content=self.premier)
            yield StreamEvent(type="done", stop_reason="end_turn")
            return
        if self.relance == "outil":
            yield StreamEvent(type="tool_call", tool_call=_Appel(
                "generate_document", {"format": "pptx", "title": "Aides", "content": "# Aides\n\n---\n\n# Montants\n- 6 000 €"}))
            yield StreamEvent(type="done", stop_reason="tool_calls")
            return
        yield StreamEvent(type="text", content=self.relance)
        yield StreamEvent(type="done", stop_reason="end_turn")

    async def continue_with_tool_results(self, *a, **k):
        from app.services.providers.base import StreamEvent

        yield StreamEvent(type="text", content="La carte du PowerPoint est prête : confirme-la pour créer le fichier.")
        yield StreamEvent(type="done", stop_reason="end_turn")


async def _jouer(db_session, conv_id: str, modele: _Mistral,
                 demande: str = "Fais-moi un PowerPoint de 6 diapositives.",
                 outils: tuple[str, ...] = ("generate_document",)):
    db_session.add(Conversation(id=conv_id, title="essai"))
    await db_session.commit()
    brut = ""
    with patch("app.routers.chat.get_llm_service", return_value=modele), \
         patch("app.routers.chat._get_memory_context", AsyncMock(return_value="")), \
         patch("app.routers.chat.WORKSPACE_TOOL_NAMES", set(outils)):
        async for morceau in chat._do_stream_response(conv_id, demande, db_session):
            brut += morceau
    evenements = [json.loads(b.strip()[6:]) for b in brut.split("\n\n") if b.strip().startswith("data: ")]
    texte = "".join(e.get("content") or "" for e in evenements if e.get("type") == "text")
    cartes = [e for e in evenements if e.get("type") == "confirmation_required"]
    sauve = (await db_session.execute(
        select(Message).where(Message.conversation_id == conv_id, Message.role == "assistant"))).scalars().all()
    return texte, cartes, sauve


@pytest.mark.asyncio
async def test_la_relance_unique_fait_apparaitre_la_vraie_carte(db_session):
    modele = _Mistral(FANTOMES[0], "outil")
    texte, cartes, _ = await _jouer(db_session, "conv-annonce-relance", modele)
    assert [c["tool_name"] for c in cartes] == ["generate_document"]
    assert len(modele.consignes) == 2
    assert "sans appeler d'outil" in modele.consignes[1] and "sans appeler d'outil" not in modele.consignes[0]
    assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "annonce"), [
    (
        "Cherche sur le web les aides publiques des PME industrielles en France. Prépare huit diapositives "
        "PowerPoint avec sources liées et le titre « Choisir en 2026 les aides publiques qui financent "
        "la transformation des PME industrielles françaises ».",
        "La recherche web est prête à être lancée. Confirme sa carte : j’utiliserai ensuite les résultats "
        "pour préparer le PowerPoint.",
    ),
    (
        "Cherche sur le web le taux actuel du Livret A et l’inflation actuelle en France. Sur 25 000 €, "
        "donne-moi les intérêts sur un an et le gain ou la perte de pouvoir d’achat, avec les sources.",
        "Confirme la recherche web pour que je consulte les sources à jour.",
    ),
    (
        "Fais deux recherches web sur les produits du catalogue. Donne les deux réponses avec leurs sources.",
        "Valide les deux recherches pour que je puisse te donner les réponses avec leurs sources.",
    ),
])
async def test_la_recherche_annoncee_attend_sur_une_vraie_carte(db_session, demande, annonce):
    from app.services.providers.base import StreamEvent, ToolCall

    class _Recherche(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            if not self.consignes:
                async for evenement in super().stream_response_with_tools(context, tools):
                    yield evenement
                return
            self.consignes.append(context.system_prompt or "")
            for i in range(2):
                yield StreamEvent(type="tool_call", tool_call=ToolCall(
                    id=f"recherche{i}", name="web_search", arguments={"query": f"Source {i}"},
                ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

    modele = _Recherche(annonce, "outil")
    fil = "conv-recherche-sans-carte"
    with patch.object(chat, "execute_web_search", new_callable=AsyncMock) as recherche:
        texte, cartes, _ = await _jouer(db_session, fil, modele, demande)
    try:
        assert [c["tool_name"] for c in cartes] == ["web_search"]
        assert len(modele.consignes) == 2
        recherche.assert_not_awaited()
        assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte
    finally:
        for carte in cartes:
            pop_pending(carte["confirmation"]["confirmation_id"], fil=fil)


@pytest.mark.asyncio
@pytest.mark.parametrize("annonce", [
    "Valide les deux générations pour obtenir les fichiers.",
    "Confirme les deux actions affichées pour générer les fichiers Excel téléchargeables.",
    "Valide les deux cartes pour générer les fichiers.",
    "Je prépare les deux classeurs avec les formules demandées. Confirme la génération pour recevoir les fichiers Excel.",
    "Les deux classeurs sont en attente de validation : confirez les deux cartes pour générer les fichiers Excel.",
    "Les deux classeurs sont prêts à être créés. Confirme les deux cartes pour générer les fichiers Excel.",
])
async def test_une_invitation_a_valider_les_generations_declenche_une_relance(db_session, annonce):
    from app.services.providers.base import StreamEvent, ToolCall

    class _Excel(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            if not self.consignes:
                async for evenement in super().stream_response_with_tools(context, tools):
                    yield evenement
                return
            self.consignes.append(context.system_prompt or "")
            classeurs = [
                ("Suivi du temps", "| Mission | Heures |\n| --- | --- |\n| Cadrage | 5 |\n| Audit | 12 |"),
                ("Budget de frais", "| Poste | Montant |\n| --- | --- |\n| Train | 95 |\n| Hôtel | 128 |\n| Repas | 42 |"),
            ]
            for index, (titre, contenu) in enumerate(classeurs):
                yield StreamEvent(type="tool_call", tool_call=ToolCall(
                    id=f"classeur{index}", name="generate_document",
                    arguments={"format": "xlsx", "title": titre, "content": contenu},
                ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

    demande = (
        "Crée deux classeurs Excel : suivi du temps passé (Cadrage 5 h, Audit 12 h, total par formule) "
        "et budget de frais (Train 95 €, Hôtel 128 €, Repas 42 €, part de chaque poste en % du total avec formules)."
    )
    modele = _Excel(annonce, "outil")
    fil = "conv-annonce-generations"
    texte, cartes, _ = await _jouer(db_session, fil, modele, demande)
    try:
        assert [c["confirmation"]["arguments"]["title"] for c in cartes] == ["Suivi du temps", "Budget de frais"]
        assert len(modele.consignes) == 2
        assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte
    finally:
        for carte in cartes:
            pop_pending(carte["confirmation"]["confirmation_id"], fil=fil)


@pytest.mark.asyncio
@pytest.mark.parametrize("avec_outil", [False, True])
@pytest.mark.parametrize("lien", [
    "Voici le lien de téléchargement du classeur Excel :\n\n"
    "https://synoptïa.example/documents/download/4723c3e0-4a9a-4b7a-8e4c-3f5a6b8c9d0e",
    "[Télécharger le classeur Excel](/api/skills/download/4723c3e0-4a9a-4b7a-8e4c-3f5a6b8c9d0e)",
])
async def test_le_lien_de_classeur_ne_vient_pas_du_modele(db_session, lien, avec_outil):
    from app.services.providers.base import StreamEvent

    source = (
        "Source : [guide des factures]"
        "(https://exemple.fr/guides/api/skills/download/0f560c40-3f53-4d55-ad59-538206f955d3)."
    )
    tableau = "| Mission | HT |\n| --- | --- |\n| Mission A | 950 |"

    class _Classeur(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            conclusion = "Confirme la carte pour créer le classeur Excel." if avec_outil else tableau
            texte = f"{source}\n\n{lien}\n\n{conclusion}"
            for position in range(0, len(texte), 11):
                yield StreamEvent(type="text", content=texte[position:position + 11])
            if avec_outil:
                yield StreamEvent(type="tool_call", tool_call=_Appel(
                    "generate_document", {"format": "xlsx", "title": "Facturation", "content": tableau},
                ))
            yield StreamEvent(type="done", stop_reason="tool_calls" if avec_outil else "end_turn")

    texte, cartes, sauve = await _jouer(
        db_session, "conv-lien-classeur", _Classeur("", None),
        "Crée un classeur Excel de facturation avec la mission A à 950 € HT.",
    )
    assert [c["tool_name"] for c in cartes] == ["generate_document"]
    assert source in texte
    assert "Confirme" in texte
    assert "4723c3e0" not in texte
    assert "lien de téléchargement du classeur" not in texte
    assert sauve[-1].content == texte


@pytest.mark.asyncio
async def test_sans_outil_apres_la_relance_la_phrase_vraie_et_pas_de_boucle(db_session):
    modele = _Mistral(FANTOMES[2], FANTOMES[3])
    texte, cartes, sauve = await _jouer(db_session, "conv-annonce-phrase", modele)
    assert cartes == []
    assert len(modele.consignes) == 2  # une seule relance
    assert texte.rstrip().endswith(chat._PHRASE_ANNONCE_SANS_OUTIL)
    assert sauve and sauve[-1].content.rstrip().endswith(chat._PHRASE_ANNONCE_SANS_OUTIL)


@pytest.mark.asyncio
async def test_une_reponse_normale_ne_coute_aucun_appel_de_plus(db_session):
    modele = _Mistral(NORMALES[0], "outil")
    texte, cartes, _ = await _jouer(db_session, "conv-annonce-normale", modele)
    assert len(modele.consignes) == 1 and cartes == []
    assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte


@pytest.mark.asyncio
async def test_une_carte_deja_en_attente_dans_le_fil_rend_l_annonce_vraie(db_session):
    attente = register_pending("create_task", {"title": "Rappeler Paul"}, "conv-annonce-attente")
    try:
        modele = _Mistral(FANTOMES[3], "outil")
        texte, _, _ = await _jouer(db_session, "conv-annonce-attente", modele)
        assert len(modele.consignes) == 1
        assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte
    finally:
        pop_pending(attente)


@pytest.mark.asyncio
@pytest.mark.parametrize(("variante", "annonce"), [
    (
        "prepare",
        "Je prépare une tâche « Rappeler M. et Mme Martin » pour le lundi 14 décembre 2026 à 10 h 00. "
        "Valide la carte pour l’enregistrer.",
    ),
    (
        "vais-preparer",
        "Je vais préparer la tâche suivante, liée au contact Martin :\n"
        "- **Titre** : Rappeler M. et Mme Martin\n"
        "- **Échéance** : lundi 14 décembre 2026 à 10 h\n\n"
        "Valide la carte qui s’affiche pour la créer.",
    ),
    (
        "reste-a-confirmer",
        "Je prépare la tâche **« Rappeler les Martin »**, liée à leur fiche contact, "
        "pour **lundi 14 décembre 2026 à 10 h**. Il te reste à confirmer sa création.",
    ),
])
async def test_la_tache_annoncee_est_proposee_meme_si_un_devis_attend(db_session, variante, annonce):
    from app.services.providers.base import StreamEvent, ToolCall

    fil = f"conv-annonce-tache-apres-devis-{variante}"
    martin = Contact(first_name="M. et Mme", last_name="Martin")
    db_session.add(martin)
    await db_session.commit()
    devis = register_pending("create_invoice", {"contact_id": martin.id}, fil)
    nouveau_tour(fil)

    class _Tache(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            if not self.consignes:
                async for evenement in super().stream_response_with_tools(context, tools):
                    yield evenement
                return
            self.consignes.append(context.system_prompt or "")
            noms = {outil["function"]["name"] for outil in tools}
            assert "create_task" in noms
            assert "create_invoice" not in noms
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="rappel-martin", name="create_task", arguments={
                    "title": "Rappeler M. et Mme Martin",
                    "contact_id": martin.id,
                    "due_date": LUNDI,
                },
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

    modele = _Tache(annonce, "outil")
    cartes = []
    try:
        texte, cartes, _ = await _jouer(
            db_session, fil, modele, "Crée une tâche pour rappeler les Martin lundi à 10 heures.",
            ("create_task", "create_invoice"),
        )
        assert [carte["tool_name"] for carte in cartes] == ["create_task"]
        assert cartes[0]["confirmation"]["arguments"]["_contact_ecran"] == martin.display_name
        assert len(modele.consignes) == 2
        assert chat._PHRASE_ANNONCE_SANS_OUTIL not in texte
        assert carte_retiree(devis, fil=fil)
        assert (await db_session.execute(select(Task).where(Task.contact_id == martin.id))).scalars().all() == []
    finally:
        pop_pending(devis)
        for carte in cartes:
            pop_pending(carte["confirmation"]["confirmation_id"])


@pytest.mark.asyncio
async def test_le_rappel_cherche_la_fiche_avant_de_proposer_la_carte(db_session):
    from app.services.providers.base import StreamEvent, ToolCall

    fil = "conv-rappel-contact-existant"
    martin = Contact(last_name="Martin")
    db_session.add(martin)
    await db_session.commit()
    arguments = {
        "title": "Rappeler les Martin",
        "due_date": LUNDI,
        "contact_id": "identifiant-inventé",
    }

    class _Modele(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="rappel-incorrect", name="create_task", arguments=arguments,
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, context, contenu, appels, resultats, tools, **kwargs):
            [appel], [resultat] = appels, resultats
            if appel.id == "rappel-incorrect":
                assert resultat.is_error and "read_contact" in resultat.result
                suite = ToolCall(id="fiche-martin", name="read_contact", arguments={"query": "Martin"})
            elif appel.id == "fiche-martin":
                [fiche] = _contacts_lus(resultat.result)
                suite = ToolCall(
                    id="rappel-corrige", name="create_task",
                    arguments={**arguments, "contact_id": fiche["contact_id"]},
                )
            else:
                yield StreamEvent(type="text", content="Tu peux confirmer la tâche.")
                yield StreamEvent(type="done", stop_reason="end_turn")
                return
            yield StreamEvent(type="tool_call", tool_call=suite)
            yield StreamEvent(type="done", stop_reason="tool_calls")

    _, cartes, _ = await _jouer(
        db_session, fil, _Modele("", None), "Crée une tâche pour rappeler les Martin lundi à 10 heures.",
        ("create_task",),
    )
    [carte] = cartes
    confirmation = carte["confirmation"]
    assert confirmation["arguments"]["contact_id"] == martin.id
    assert confirmation["arguments"]["_contact_ecran"] == "Martin"
    assert (await db_session.execute(select(Task))).scalars().all() == []
    recu = await chat.confirm_tool(chat.ConfirmToolRequest(
        confirmation_id=confirmation["confirmation_id"], approved=True, conversation_id=fil,
    ), db_session)
    assert recu["status"] == "executed"
    [tache] = (await db_session.execute(select(Task))).scalars().all()
    assert tache.contact_id == martin.id
    assert tache.due_date.isoformat() == arguments["due_date"]


# --- La cause : la prose d'un tour de carte relue sans son appel d'outil -------

@pytest.mark.asyncio
async def test_la_reponse_d_un_tour_de_carte_garde_le_nom_de_l_outil(db_session):
    _, cartes, sauve = await _jouer(db_session, "conv-annonce-marque", _Mistral(FANTOMES[0], "outil"))
    assert cartes
    assert json.loads(sauve[-1].extra_data)["cartes_outils"] == ["generate_document"]


def test_la_prose_d_un_tour_de_carte_est_relue_avec_son_appel_d_outil():
    prose = ("J'ai préparé la tâche suivante, en attente de ta validation : Relancer Mme Rossi. "
             "Confirme la carte pour l'ajouter.")
    tour = Message(conversation_id="c", role="assistant", content=prose,
                   extra_data=json.dumps({"cartes_outils": ["create_task"]}))
    relu = chat._contenu_rejoue(tour)
    assert relu.startswith("[Trace du logiciel : la carte annoncée dans cette réponse venait d'un appel d'outil.")
    assert "create_task" not in relu  # nommer l'outil poussait Mistral à le rappeler (web_search)
    assert relu.endswith(prose)
    # Le reçu reste relu comme avant (défaut 4 du lot phrases : la tâche n'est pas reproposée).
    recu = Message(conversation_id="c", role="assistant", content="Tâche créée : Relancer Mme Rossi.",
                   model=chat.MODELE_RECU_CONFIRME)
    assert "l'action a été exécutée. Tâche créée : Relancer Mme Rossi." in chat._contenu_rejoue(recu)
    # Une réponse sans carte est relue telle quelle.
    simple = Message(conversation_id="c", role="assistant", content=prose, extra_data=json.dumps({"avis": ["x"]}))
    assert chat._contenu_rejoue(simple) == prose


# --- Fil 3 (Bruno, Mistral) : la suite d'une relance arrive en morceaux --------

class _MistralEnMorceaux(_Mistral):
    """Relance avec appel d'outil, puis une suite rendue en plusieurs morceaux."""

    MORCEAUX = ["La carte ", "du **PowerPoint** ", "est prête :\n", "- 6 diapositives\n", "- confirme-la."]

    async def continue_with_tool_results(self, *a, **k):
        from app.services.providers.base import StreamEvent

        for morceau in self.MORCEAUX:
            yield StreamEvent(type="text", content=morceau)
        yield StreamEvent(type="done", stop_reason="end_turn")


@pytest.mark.asyncio
async def test_la_suite_d_une_relance_n_est_pas_hachee(db_session):
    modele = _MistralEnMorceaux(FANTOMES[0], "outil")
    texte, cartes, sauve = await _jouer(db_session, "conv-annonce-morceaux", modele)
    assert [c["tool_name"] for c in cartes] == ["generate_document"]
    suite = "".join(_MistralEnMorceaux.MORCEAUX)
    # Un seul séparateur, devant le premier morceau ; la suite recollée est celle du modèle.
    assert texte == FANTOMES[0] + "\n\n" + suite
    assert sauve[-1].content == texte


@pytest.mark.asyncio
@pytest.mark.parametrize("suite_inexacte", [
    "Le classeur **Facturation décembre 2026.xlsx** est prêt à télécharger.",
    "J'ai créé un classeur Excel. Le classeur reste à confirmer.",
    "Mission A, échéance 2 janvier 2027. Mission B, échéance 4 janvier 2027.",
    None,
])
async def test_facturation_en_attente_sans_seconde_annonce(db_session, suite_inexacte):
    from app.services.providers.base import StreamEvent

    demande = (
        "Crée un classeur Excel de facturation. Mission A le 2 décembre 2026 pour 950 € HT, "
        "mission B le 4 décembre pour 1 900 € HT. TVA 20 %, TTC et échéance à 30 jours avec formules, "
        "plus un total TTC."
    )
    question = suite_inexacte is None
    if question:
        demande += " Comment se calcule le TTC ?"
    explication = "Le TTC est la somme du HT et de la TVA."
    contenu = (
        "| Mission | Date | HT | TVA (20 %) | TTC | Échéance |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        "| Mission A | 02/12/2026 | 950 | =C2*20% | =C2+D2 | =B2+30 |\n"
        "| Mission B | 04/12/2026 | 1900 | =C3*20% | =C3+D3 | =B3+30 |\n"
        "| Total | | | | =SUM(E2:E3) | |"
    )
    debut = "Je prépare le classeur de facturation."
    relances = []

    class _Facturation(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="text", content=debut)
            yield StreamEvent(type="tool_call", tool_call=_Appel(
                "generate_document", {"format": "xlsx", "title": "Facturation", "content": contenu},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, *args, **kwargs):
            relances.append(True)
            yield StreamEvent(type="text", content=suite_inexacte or explication)
            yield StreamEvent(type="done", stop_reason="end_turn")

    texte, cartes, sauve = await _jouer(db_session, "conv-facturation-attente", _Facturation("", None), demande)
    [carte] = cartes
    assert carte["tool_name"] == "generate_document"
    assert texte.startswith(debut)
    if question:
        assert relances == [True] and explication in texte
    else:
        assert suite_inexacte not in texte
        assert "Confirme" in texte and not relances
    assert sauve[-1].content == texte
    assert pop_pending(carte["confirmation"]["confirmation_id"], fil="conv-facturation-attente") is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(("demande", "titre", "prenom", "nom", "cas"), [
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures.", "Rappeler M. et Mme Martin",
     None, "Martin", "unique"),
    ("Crée-moi une tâche : rappeler Claire Rossi jeudi 10 décembre avant midi pour la visite.",
     "Rappeler Claire Rossi pour la visite", "Claire", "Rossi", "unique"),
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures.", "Rappeler les Martin",
     None, "Martin", "homonymes"),
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures.", "Rappeler les Martin",
     None, "Martin", "autre-projet"),
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures sans la lier à un contact.",
     "Rappeler les Martin", None, "Martin", "refus"),
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures.", "Rappeler les Martinez",
     None, "Martin", "titre-different"),
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures.", "Rappeler Louise Martin",
     None, "Martin", "prenom-ajoute"),
    ("Crée une tâche pour rappeler les Martin lundi à 10 heures.", "Rappeler les Martin",
     "Louise", "Martin", "personne-seule"),
    ("Crée une tâche pour rappeler Claire Rossi jeudi.", "Rappeler Claire Rossi",
     "Luc", "Rossi", "autre-prenom"),
    ("Crée une tâche pour rappeler le client lundi à 10 heures.", "Rappeler Claire Rossi",
     "Claire", "Rossi", "ajout-du-modele"),
])
async def test_le_rappel_sans_identifiant_ne_propose_que_la_personne_nommee_et_unique(
    db_session, demande, titre, prenom, nom, cas,
):
    from app.services.providers.base import StreamEvent, ToolCall

    fil = f"rappel-sans-identifiant-{cas}-{nom}"
    contact = Contact(first_name=prenom, last_name=nom)
    if cas == "autre-projet":
        contact.scope, contact.scope_id = "project", "autre-projet"
    if cas == "homonymes":
        db_session.add(Contact(first_name="Anne", last_name=nom))
    db_session.add(contact)
    await db_session.commit()

    class _Tache(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="rappel", name="create_task", arguments={"title": titre},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, *args, **kwargs):
            yield StreamEvent(type="text", content="Tu peux confirmer la tâche.")
            yield StreamEvent(type="done", stop_reason="end_turn")

    _, cartes, _ = await _jouer(db_session, fil, _Tache("", None), demande, ("create_task",))
    [carte] = cartes
    confirmation = carte["confirmation"]
    try:
        assert not (await db_session.execute(select(Task))).scalars().all()
        arguments = confirmation["arguments"]
        if cas == "unique":
            assert arguments.get("contact_id") == contact.id
            assert arguments["_contact_ecran"] == contact.display_name
        else:
            assert not arguments.get("contact_id")
            assert "_contact_ecran" not in arguments
        resultat = await chat.confirm_tool(chat.ConfirmToolRequest(
            confirmation_id=confirmation["confirmation_id"], approved=True, conversation_id=fil,
        ), db_session)
        assert resultat["status"] == "executed"
        [tache] = (await db_session.execute(select(Task))).scalars().all()
        assert tache.contact_id == (contact.id if cas == "unique" else None)
    finally:
        pop_pending(confirmation["confirmation_id"])


@pytest.mark.asyncio
async def test_la_carte_de_tache_ne_cree_pas_de_lien_avec_le_devis_en_attente(db_session):
    from app.services.providers.base import StreamEvent, ToolCall

    fil = "rappel-sans-lien-devis"
    martin = Contact(last_name="Martin")
    db_session.add(martin)
    await db_session.commit()
    devis = register_pending("create_invoice", {"document_type": "devis", "contact_id": martin.id}, fil)
    nouveau_tour(fil)

    class _Tache(_Mistral):
        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="rappel", name="create_task", arguments={
                    "title": "Rappeler les Martin au sujet du devis",
                    "due_date": LUNDI, "contact_id": martin.id,
                },
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, context, contenu, appels, resultats, tools, **kwargs):
            [retour] = resultats
            annonce = "La tâche est prête à confirmer."
            if "aucun lien" not in retour.result or "devis" not in retour.result:
                annonce += " Liée au devis pour la pose de la bibliothèque."
            yield StreamEvent(type="text", content=annonce)
            yield StreamEvent(type="done", stop_reason="end_turn")

    cartes = []
    try:
        texte, cartes, sauvegarde = await _jouer(
            db_session, fil, _Tache("", None), "Crée une tâche pour rappeler les Martin lundi à 10 heures.",
            ("create_task", "create_invoice"),
        )
        [carte] = cartes
        assert carte["confirmation"]["arguments"]["contact_id"] == martin.id
        assert carte_retiree(devis, fil=fil)
        assert not (await db_session.execute(select(Task))).scalars().all()
        assert texte == sauvegarde[-1].content == "La tâche est prête à confirmer."
    finally:
        pop_pending(devis)
        for carte in cartes:
            pop_pending(carte["confirmation"]["confirmation_id"])


@pytest.mark.asyncio
@pytest.mark.parametrize("suite", [
    "carte", "sans-appel", "precision", "autre-outil", "lecture-seule", "autre-contact", "homonymes",
])
async def test_la_lecture_du_contact_ne_tient_pas_lieu_de_carte_de_tache(db_session, suite):
    from app.services.providers.base import StreamEvent, ToolCall

    fil = f"contact-avant-tache-{suite}"
    martin = Contact(last_name="Martin")
    autre = Contact(last_name="Martin" if suite == "homonymes" else "Durand")
    db_session.add(autre)
    db_session.add(martin)
    await db_session.commit()
    devis = register_pending("create_invoice", {"document_type": "devis", "contact_id": martin.id}, fil)
    nouveau_tour(fil)
    demande = "Crée une tâche pour rappeler les Martin lundi à 10 heures."
    if suite == "lecture-seule":
        demande = "Peux-tu afficher la fiche des Martin ?"

    class _Rappel(_Mistral):
        suites_de_lecture = 0

        async def stream_response_with_tools(self, context, tools=None):
            yield StreamEvent(type="text", content="Je vais préparer la tâche liée au contact Martin.")
            yield StreamEvent(type="tool_call", tool_call=ToolCall(
                id="lecture", name="read_contact", arguments={"query": "Martin"},
            ))
            yield StreamEvent(type="done", stop_reason="tool_calls")

        async def continue_with_tool_results(self, context, contenu, appels, resultats, tools, **kwargs):
            [appel], [resultat] = appels, resultats
            if appel.name == "create_task":
                yield StreamEvent(type="text", content="Confirme le rappel.")
            else:
                fiches = _contacts_lus(resultat.result)
                assert len(fiches) == (2 if suite == "homonymes" else 1)
                assert martin.id in {fiche["contact_id"] for fiche in fiches}
                self.suites_de_lecture += 1
                if self.suites_de_lecture > 1:
                    assert [outil["function"]["name"] for outil in tools] == ["create_task"]
                    if suite in ("carte", "autre-outil", "autre-contact"):
                        yield StreamEvent(type="tool_call", tool_call=ToolCall(
                            id="tache", name="create_contact" if suite == "autre-outil" else "create_task",
                            arguments={"title": "Rappeler M. et Mme Martin",
                                       "contact_id": autre.id if suite == "autre-contact" else martin.id,
                                       "due_date": LUNDI},
                        ))
                        yield StreamEvent(type="done", stop_reason="tool_calls")
                        return
                yield StreamEvent(type="text", content=(
                    "Pour quelle date ?" if suite == "precision" else
                    "La tâche « Rappeler M. et Mme Martin » est prête. Valide la carte pour l’enregistrer."
                ))
            yield StreamEvent(type="done", stop_reason="end_turn")

    modele = _Rappel("", None)
    cartes = []
    try:
        texte, cartes, sauvegarde = await _jouer(
            db_session, fil, modele, demande, ("create_task", "create_invoice"),
        )
        assert texte == sauvegarde[-1].content
        assert not (await db_session.execute(select(Task))).scalars().all()
        if suite in ("precision", "lecture-seule"):
            assert modele.suites_de_lecture == 1 and not cartes
            assert not carte_retiree(devis, fil=fil)
            return
        assert modele.suites_de_lecture == (1 if suite == "homonymes" else 2)
        if suite != "carte":
            assert not cartes and not carte_retiree(devis, fil=fil)
            assert texte.endswith(chat._PHRASE_ANNONCE_SANS_OUTIL)
            return
        [carte] = cartes
        confirmation = carte["confirmation"]
        assert carte["tool_name"] == "create_task"
        assert confirmation["arguments"]["_contact_ecran"] == "Martin"
        assert carte_retiree(devis, fil=fil)
        recu = await chat.confirm_tool(chat.ConfirmToolRequest(
            confirmation_id=confirmation["confirmation_id"], approved=True, conversation_id=fil,
        ), db_session)
        assert recu["status"] == "executed"
        [tache] = (await db_session.execute(select(Task))).scalars().all()
        assert tache.contact_id == martin.id
        assert tache.due_date.isoformat() == LUNDI
    finally:
        pop_pending(devis)
        for carte in cartes:
            pop_pending(carte["confirmation"]["confirmation_id"])


_PROPOSITION_DE_JEANNE = (
    "Dites-moi si vous voulez que je prépare un script d'installation ou un document récapitulatif "
    "de ce plan : je le préparerai alors en attente de votre validation."
)


@pytest.mark.parametrize("texte", [
    _PROPOSITION_DE_JEANNE,
    "Si tu le souhaites, je la préparerai alors en attente de ta confirmation.",
])
def test_la_proposition_conditionnelle_n_annonce_pas_de_carte(texte):
    assert not chat._annonce_sans_outil(texte)
    assert chat._annonce_sans_outil("Le classeur est en attente de votre validation. " + texte)
    assert chat._annonce_sans_outil(texte + " La facture est en attente de ta confirmation.")
    assert chat._annonce_sans_outil("Si vous voulez une copie, la fiche est en attente de votre validation.")


@pytest.mark.asyncio
@pytest.mark.parametrize("relance", [None, "outil"])
async def test_le_plan_de_jeanne_n_appelle_pas_un_document_sans_demande(db_session, relance):
    demande = (
        "J’ai un ordinateur Linux dédié. Prépare un plan de configuration pour cette machine et explique "
        "chaque étape avec son utilité. Prévois un compte dédié, les mises à jour, un accès personnel, "
        "le dossier mon-agent et une sauvegarde. Indique ce qui demandera une action de ma part. "
        "N’applique rien avant ma validation."
    )
    reponse = "Voici le plan pour votre machine Linux dédiée. Rien n'est appliqué.\n" + _PROPOSITION_DE_JEANNE
    modele = _Mistral(reponse, relance)
    texte, cartes, sauve = await _jouer(db_session, "conv-plan-jeanne", modele, demande)
    assert texte == reponse
    assert not cartes
    assert len(modele.consignes) == 1
    assert [message.content for message in sauve] == [reponse]
