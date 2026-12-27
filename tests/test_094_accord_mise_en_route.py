"""L'information des personnes déjà équipées est indépendante du journal des décisions."""


def test_lecture_du_texte_attachee_au_profil_sans_nouvel_accord(client):
    from app.services.consentements import accord_valide, enregistrer_accord, historique

    etat = "/api/config/onboarding-complete"
    client.post(etat)
    enregistrer_accord("llm", "mistral", True, "3", ["messages", "contexte utile"])
    avant = historique()
    assert not client.get(etat).json().get("accord_messages_4_lu")
    reponse = client.post("/api/config/preferences", json={
        "key": "accord_messages_4_lu", "value": True, "category": "onboarding",
    })
    assert reponse.status_code == 200
    assert client.get(etat).json()["accord_messages_4_lu"] is True
    assert historique() == avant
    assert accord_valide("llm", "mistral")
    assert not accord_valide("documents", "mistral")


def test_nouvel_accord_date_du_texte_lu_et_ancienne_file_encore_valable(client):
    decision = {"purpose": "llm", "provider": "mistral", "granted": True}
    for version in ("3", "4"):
        retour = client.post("/api/consents", json={**decision, "text_version": version})
        assert retour.status_code == 200
        assert retour.json()["grants"][0]["textVersion"] == version
    assert [r["text_version"] for r in retour.json()["history"]] == ["3", "4"]
    for modifier in [{"text_version": "5"}, {"text_version": "4", "purpose": "documents"}]:
        assert client.post("/api/consents", json={**decision, **modifier}).status_code == 422
