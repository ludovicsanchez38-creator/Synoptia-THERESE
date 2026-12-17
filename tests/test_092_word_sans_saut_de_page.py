"""0.92, décision du 17/12 (« Dire au modèle que le Word n'en pose pas,
dans la 0.92 ») : le générateur Word ne sait poser aucun saut de page.

Constat (troisième vague de personas) : « le corrigé sur une page à part » est
promis ; le titre le dit, mais le corrigé suit la dernière question sur la même
page (Mistral), ou une balise `<div style="page-break-before: always;">` est
écrite en clair dans le document (Kimi).

La marque de saut de page reconnue est décidée pour la 0.93 : cet essai ne
tient que ce que le modèle lit.
"""
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL


def test_la_description_dit_que_le_word_ne_pose_pas_de_saut_de_page():
    fonction = GENERATE_DOCUMENT_TOOL["function"]
    assert "Word : aucun saut de page" in fonction["description"]
    contenu = fonction["parameters"]["properties"]["content"]["description"]
    assert "aucun saut de page" in contenu
    assert "page à part" in contenu
    assert "balise" in contenu
