"""0.92, troisième vague de personas (N-08) : l'adresse de l'organisme, saisie
dans le profil, n'atteignait pas le modèle.

Constat (trois modèles sur trois) : le profil porte une adresse complète ; la
proposition rédigée par le modèle écrit seulement la ville, ou « adresse
postale complète à compléter ». Seuls le SIRET, la TVA intracommunautaire et
la déclaration d'activité étaient donnés au modèle ; l'adresse, l'adresse de
facturation, la forme juridique et le capital restaient hors de son contexte.

Données inventées.
"""

import pytest
from app.services.user_profile import UserProfile

from tests.test_r2_3_outil import fournisseur  # noqa: F401

PROFIL = {
    "name": "Marie Exemple", "company": "Atelier Fictif Conseil", "location": "Manosque",
    "address": "12 rue des Ateliers, 04100 Manosque", "billing_address": "BP 7, 04101 Manosque Cedex",
    "siret": "12345678900011", "legal_form": "SARL", "share_capital": "5 000",
}


def test_l_identite_legale_porte_l_adresse_la_forme_et_le_capital():
    texte = UserProfile(**PROFIL).format_for_llm()
    assert "12 rue des Ateliers, 04100 Manosque" in texte
    assert "BP 7, 04101 Manosque Cedex" in texte
    assert "SARL" in texte
    assert "5 000 €" in texte
    # Une adresse de facturation identique n'est pas répétée ; un capital déjà en euros garde un seul symbole.
    identique = UserProfile(**PROFIL | {"billing_address": PROFIL["address"], "share_capital": "5 000 €"}).format_for_llm()
    assert identique.count("12 rue des Ateliers") == 1
    assert "€ €" not in identique and "5 000 €" in identique


@pytest.mark.asyncio
async def test_l_adresse_du_profil_atteint_le_modele(client, db_session, fournisseur):  # noqa: F811
    reponse = await client.post("/api/config/profile", json=PROFIL)
    assert reponse.status_code == 200, reponse.text
    await client.post("/api/chat/send", json={"message": "Prépare la proposition pour la menuiserie Ferrier", "stream": True})
    systeme = fournisseur[2][-1]["system"]
    assert "12 rue des Ateliers, 04100 Manosque" in systeme
    assert "12345678900011" in systeme
