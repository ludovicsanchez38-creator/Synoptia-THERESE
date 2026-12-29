"""Les repères de l'extraction ne sont pas du texte à imprimer."""
import pytest
from app.services.skills.demande_de_document import poser_la_demande
from app.services.skills.registry import contenu_du_modele


@pytest.mark.parametrize("fmt", ["docx", "pdf"])
@pytest.mark.parametrize(("nom", "repere"), [
    ("Répétition", "[Pied de page, section 2]"),
    ("Étalonnage", "**[En-tête de première page, section 1]**"),
    ("Filature", "## [Pied de page de page paire, section 13]"),
])
def test_seule_la_marque_disparait(fmt, nom, repere):
    contenu = f"# {nom}\n\n{repere}\nAtelier local\n\n[Pied de page à revoir]\n\n[saut de page]\nSuite"
    a = {"format": fmt, "content": contenu}
    poser_la_demande(a, ["Le même papier"])
    for texte in (a["content"], contenu_du_modele(contenu, fmt)):
        assert "section " not in texte
        assert texte.count("Atelier local") == 1 and "[Pied de page à revoir]" in texte and "[saut de page]" in texte


def test_la_citation_et_le_bloc_de_code_restent_litteraux():
    texte = "La mention [En-tête, section 3] est un exemple.\n\n```python\n[Pied de page, section 2]\n```"
    a = {"format": "pdf", "content": texte}
    poser_la_demande(a, ["Copie ces exemples"])
    assert a["content"] == texte
