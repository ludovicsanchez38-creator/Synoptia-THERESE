"""0.94, relecture du 28/12. Un modèle met une liste ou un nombre là où la fiche attend du texte.

La carte d'un contact s'affichait avec ses notes en liste, la personne acceptait, et lisait « Échec de la création du contact ». Un
téléphone écrit comme un nombre perdait son zéro ; deux noms en liste faisaient tomber la recherche. Données inventées."""

import pytest
from app.models.database import get_session_context
from app.models.entities import Contact, Project
from app.services.champs_presque_justes import valeurs_en_texte
from app.services.memory_tools import _budget_de_projet
from sqlmodel import select

from tests.test_093_changer_depuis_la_conversation import outils
from tests.test_094_cartes_voisines import demander
from tests.test_094_pdf_au_mail import accord

LINA = {"first_name": "Lina", "last_name": "Roche"}


@pytest.mark.parametrize(("recus", "attendus"), [
    ({**LINA, "phone": 612345678}, {"phone": "0612345678"}),
    ({**LINA, "phone": 612345678.0}, {"phone": "0612345678"}),
    ({**LINA, "phone": "612345678"}, {"phone": "612345678"}),
    ({**LINA, "notes": ["Portail vert", "Chien"]}, {"notes": "Portail vert\nChien"}),
    ({**LINA, "notes": {"portail": "vert", "chien": None}}, {"notes": "portail : vert"}),
    ({**LINA, "address": {"rue": "2 rue Grande", "cp": 4130, "ville": "Volx"}}, {"address": "2 rue Grande, 4130, Volx"}),
    ({**LINA, "email": ["lina@exemple.test"], "company": None}, {"email": "lina@exemple.test"}),
    ({**LINA, "company": "null"}, {}),
    ({"first_name": "Lina Roche", "last_name": "Lina Roche"}, {}),
    ({"first_name": "Lina Roche", "last_name": "Roche"}, {}),
    ({"first_name": "Lina", "last_name": "Lina Roche"}, {}),
])
def test_la_fiche_se_lit_comme_la_carte_la_montrera(recus, attendus):
    assert valeurs_en_texte("create_contact", recus) == LINA | attendus


@pytest.mark.parametrize("ordinaire", [{"first_name": "Jean", "last_name": "Jean"}, {"first_name": "Marie", "last_name": "Mariette"}, {"last_name": "Le Goff"}])
def test_un_nom_ordinaire_ne_bouge_pas(ordinaire):
    assert valeurs_en_texte("create_contact", dict(ordinaire)) == ordinaire


def test_les_autres_outils_gardent_leurs_valeurs():
    assert valeurs_en_texte("send_email", {"cc": ["a@exemple.test"]}) == {"cc": ["a@exemple.test"]}
    assert valeurs_en_texte("read_contact", {"query": ["Zoé", "Paul"]}) == {"query": "Zoé, Paul"}
    assert valeurs_en_texte("upsert_memory_card", {"version": "3", "content": ["a", "b"]}) == {"version": 3, "content": "a\nb"}


@pytest.mark.parametrize(("ecrit", "lu"), [("3 600 €", 3600), ("3.600,50", 3600.5), ("3.600", 3600), ("3600.50", 3600.5), (3600, 3600), ("2 400 € HT", 2400), ("à définir", None), ("-5", None), ("inf", None)])
def test_un_budget_se_lit_comme_il_s_ecrit(ecrit, lu):
    assert _budget_de_projet(ecrit) == lu


async def test_la_carte_acceptee_s_execute(client, monkeypatch):
    fil, cartes, _, _ = await demander(client, monkeypatch, "Ajoute Lina Roche à mes contacts, 06 12 34 56 78, portail vert, un chien, et crée le projet Véranda à 3 600 €", outils(
        ("create_contact", {**LINA, "phone": 612345678, "notes": ["Portail vert", "Chien"], "company": None}),
        ("create_project", {"name": "Véranda", "budget": "3 600 €", "description": ["Véranda", "de Lina Roche"]})))
    assert [c["tool_name"] for c in cartes] == ["create_contact", "create_project"]
    for carte in cartes:
        rendu = (await accord(client, fil, carte)).json()
        assert "chec" not in str(rendu.get("result")), rendu
    async with get_session_context() as session:
        [lina] = (await session.execute(select(Contact))).scalars().all()
        [projet] = (await session.execute(select(Project))).scalars().all()
    assert (lina.phone, lina.notes, lina.company) == ("0612345678", "Portail vert\nChien", None)
    assert (projet.budget, projet.description) == (3600, "Véranda\nde Lina Roche")
