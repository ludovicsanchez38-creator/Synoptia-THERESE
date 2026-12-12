"""Un refus de génération doit dire quoi faire, pas seulement constater.

Incident du 31/08/2026, trouvé par Ludo dans le chat (pas dans le créateur de
fichiers). Le modèle posait encore ses questions à l'utilisateur (« montant de
ton apport ? ») et a déclenché l'outil de génération dans le même tour. L'outil
a reçu les questions comme contenu, n'y a trouvé aucun tableau, et a refusé.

Le refus remontait tel quel : « Échec de génération du document : le contenu
produit n'est pas exploitable (aucun tableau de données) ». Ce texte ne sert ni
à l'utilisateur, qui lit une panne là où il manquait juste des chiffres, ni au
modèle, qui reçoit un constat sans consigne et peut boucler à l'identique.
"""
import pytest
from app.services import workspace_tools


class _ReponseEnEchec:
    success = False
    error = "le contenu produit n'est pas exploitable (aucun tableau de données)"
    file_name = None
    file_id = None


class _RegistreQuiRefuse:
    output_dir = "/tmp"

    async def execute(self, *_a, **_k):
        return _ReponseEnEchec()


@pytest.mark.asyncio
async def test_le_refus_dit_au_modele_de_demander_les_chiffres(monkeypatch):
    # L'import est local à la fonction : on accroche le module d'origine.
    from app.services import skills as module_skills

    monkeypatch.setattr(
        module_skills, "get_skills_registry", lambda: _RegistreQuiRefuse()
    )
    message = await workspace_tools._generate_document(
        {
            "format": "xlsx",
            "content": "Montant de ton apport ? Montant d'emprunt envisagé ?",
            "title": "Prévisionnel boucherie",
        },
        None,
    )
    bas = message.lower()
    assert "demande" in bas, (
        f"le refus doit demander les informations manquantes : {message!r}"
    )
    assert "même contenu" in bas or "à l'identique" in bas, (
        f"le refus doit interdire de réessayer tel quel : {message!r}"
    )
    # La cause reste dite : sans elle, ni l'utilisateur ni le modèle ne savent
    # ce qui manquait.
    assert "tableau" in bas, f"la cause doit rester lisible : {message!r}"


def test_planning_sans_tableau_ne_redemande_pas_les_durees_deja_donnees():
    """Karim a fourni le 14 décembre et les trois durées. GLM a répondu en liste."""
    refus = workspace_tools._message_de_refus(_ReponseEnEchec.error)
    ecran = workspace_tools.texte_du_document_pour_l_ecran(refus)
    assert "n'a pas été créé" in ecran and "tableau de données" in ecran
    assert "déjà fournies" in ecran and "une ligne par" in ecran
    assert "Donne dans la conversation les informations qui manquent" not in ecran
    assert "rappelle cet outil" not in ecran and "même contenu" not in ecran
    assert "même contenu" in refus


def test_refus_sans_tableau_ne_remplace_pas_une_autre_cause():
    autre = workspace_tools._message_de_refus("le contenu produit n'est pas exploitable")
    assert "informations qui manquent" in workspace_tools.texte_du_document_pour_l_ecran(autre)
    panne = workspace_tools._message_de_refus("fichier indisponible")
    assert workspace_tools.texte_du_document_pour_l_ecran(panne) == panne
