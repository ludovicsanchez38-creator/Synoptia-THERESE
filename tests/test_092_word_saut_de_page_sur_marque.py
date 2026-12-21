"""Le modèle lit qu'un Word ne change de page que sur la marque `[saut de page]`.

0.92, décision du 17/12 : le générateur Word ne posait aucun saut de page, et
la description de l'outil le disait. 0.93 : la marque existe ; sans elle, la
limite reste vraie et la description la garde.

Constat (troisième vague de personas) : « le corrigé sur une page à part » est
promis ; le titre le dit, mais le corrigé suit la dernière question sur la même
page (Mistral), ou une balise `<div style="page-break-before: always;">` est
écrite en clair dans le document (Kimi).

Cet essai ne tient que ce que le modèle lit ; la marque posée dans le fichier
est essayée par `test_093_word_compose.py`.
"""
from app.services.workspace_tools import GENERATE_DOCUMENT_TOOL


def test_la_description_dit_que_le_word_ne_change_de_page_que_sur_la_marque():
    fonction = GENERATE_DOCUMENT_TOOL["function"]
    assert "Word : aucun saut de page" in fonction["description"]
    contenu = fonction["parameters"]["properties"]["content"]["description"]
    assert "aucun saut de page" in contenu
    assert "page à part" in contenu
    assert "balise" in contenu
