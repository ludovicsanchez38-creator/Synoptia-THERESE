"""
Les routes email d'un compte IMAP ne parlent pas de jeton Google.

Trois constats du persona « robustesse API », deuxième passage (RB2-001,
RB2-002 et RB2-003), tous sur un compte créé par `POST
/api/email/auth/imap-setup`, qui n'a donc jamais eu de jeton OAuth.

**B-172, la branche IMAP absente de cinq routes.** `modify_message`,
`delete_message`, `create_label`, `update_label` et `delete_label` appelaient
`get_gmail_service_for_account` sans regarder `account.provider`, là où leurs
voisines (`get_message`, `send_email`, `create_draft`, `list_labels`) testent
`provider == "imap"`. Résultat : étoiler un message, le supprimer ou créer un
dossier rendait 401 « Access token expired or invalid » - on demandait de
reconnecter un compte Google inexistant.

**B-173, la garde à moitié posée.** La branche IMAP de `GET /api/email/labels`
appelait `list_folders()` sans try/except, quand `_list_messages_imap` encadre
le sien. Un serveur injoignable rendait donc 500 « Une erreur inattendue s'est
produite, reessaie » sur la liste des dossiers, et 502 « Erreur IMAP: [Errno
61] Connection refused » sur la liste des messages - le même incident, nommé
d'un côté, muet de l'autre.

**B-174, une saisie fautive présentée comme une panne du serveur.** Le jeton
de pagination IMAP est un entier (un décalage). `page_token=abc` traversait la
route jusqu'à `int(page_token)` dans le provider, et la `ValueError` ressortait
en 502 « Erreur IMAP: invalid literal for int() with base 10: 'abc' » : le
texte brut d'une exception Python devant l'utilisateur, et un diagnostic qui
l'envoie chez son fournisseur de messagerie. Les bornes voisines de la même
route (`max_results`) rendent, elles, 422.
"""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from app.services.email.base_provider import EmailFolderDTO


async def _poser_compte_imap(client) -> str:
    """Le compte est créé par la route que l'utilisateur emprunte vraiment
    (`POST /api/email/auth/imap-setup`), donc sans le moindre jeton OAuth -
    c'est la précondition exacte de RB2-001."""
    reponse = await client.post(
        "/api/email/auth/imap-setup",
        json={
            "email": "rb2@example.invalid",
            "password": "mot-de-passe",
            "imap_host": "127.0.0.1",
            "imap_port": 9,
            "smtp_host": "127.0.0.1",
            "smtp_port": 9,
        },
    )
    assert reponse.status_code == 200, reponse.text
    return reponse.json()["id"]


class TestLesCinqRoutesEmpruntentLaBrancheImap:
    @pytest.mark.asyncio
    async def test_etoiler_un_message(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.modify_message = AsyncMock(
            return_value=MagicMock(id="msg1", labels=["STARRED"])
        )

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.put(
                f"/api/email/messages/msg1?account_id={compte}",
                json={"add_label_ids": ["STARRED"]},
            )

        assert reponse.status_code == 200, (
            "étoiler un message IMAP passe par Gmail : "
            f"{reponse.status_code} {reponse.text[:200]}"
        )
        assert provider.modify_message.await_count == 1
        assert provider.modify_message.await_args.kwargs["mark_starred"] is True

    @pytest.mark.asyncio
    async def test_marquer_lu_et_non_lu(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.modify_message = AsyncMock(
            return_value=MagicMock(id="msg1", labels=[])
        )

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.put(
                f"/api/email/messages/msg1?account_id={compte}",
                json={"remove_label_ids": ["UNREAD"]},
            )

        assert reponse.status_code == 200, reponse.text
        assert provider.modify_message.await_args.kwargs["mark_read"] is True

    @pytest.mark.asyncio
    async def test_supprimer_un_message(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.delete_message = AsyncMock(return_value=None)

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.delete(
                f"/api/email/messages/msg1?account_id={compte}"
            )

        assert reponse.status_code == 200, (
            f"supprimer un message IMAP passe par Gmail : {reponse.text[:200]}"
        )
        assert provider.delete_message.await_count == 1

    @pytest.mark.asyncio
    async def test_creer_un_dossier(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        # `MagicMock(name=...)` nomme le mock au lieu de poser l'attribut :
        # on rend le vrai DTO du provider.
        provider.create_folder = AsyncMock(
            return_value=EmailFolderDTO(
                id="Clients", name="Clients", type="user", path="Clients"
            )
        )

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(
                f"/api/email/labels?account_id={compte}", json={"name": "Clients"}
            )

        assert reponse.status_code == 200, (
            f"créer un dossier IMAP passe par Gmail : {reponse.text[:200]}"
        )
        assert provider.create_folder.await_count == 1
        assert reponse.json()["name"] == "Clients"

    @pytest.mark.asyncio
    async def test_supprimer_un_dossier(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.delete_folder = AsyncMock(return_value=None)

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.delete(
                f"/api/email/labels/Clients?account_id={compte}"
            )

        assert reponse.status_code == 200, (
            f"supprimer un dossier IMAP passe par Gmail : {reponse.text[:200]}"
        )
        assert provider.delete_folder.await_count == 1

    @pytest.mark.asyncio
    async def test_renommer_un_dossier_refuse_en_nommant_imap(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.put(
                f"/api/email/labels/Clients?account_id={compte}",
                json={"name": "Clients 2026"},
            )

        assert reponse.status_code == 501, (
            "renommer un dossier IMAP doit être refusé en le disant, pas "
            f"demander un jeton Google : {reponse.status_code} {reponse.text[:200]}"
        )
        message = reponse.json().get("message", "")
        assert "IMAP" in message, (
            f"le refus ne nomme pas IMAP : {message}"
        )
        assert "token" not in message.lower(), (
            f"le refus parle encore d'un jeton OAuth : {message}"
        )


class TestUnServeurInjoignableEstNomme:
    @pytest.mark.asyncio
    async def test_la_liste_des_dossiers_nomme_la_panne(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.list_folders = AsyncMock(
            side_effect=ConnectionRefusedError(61, "Connection refused")
        )

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.get(f"/api/email/labels?account_id={compte}")

        assert reponse.status_code == 502, (
            "un serveur IMAP injoignable rend une erreur qui n'apprend rien "
            f"sur la liste des dossiers : {reponse.status_code} {reponse.text[:200]}"
        )
        assert "IMAP" in reponse.json().get("message", ""), reponse.text[:200]

    @pytest.mark.asyncio
    async def test_un_delai_depasse_se_dit_aussi(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.list_folders = AsyncMock(side_effect=TimeoutError("trop long"))

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.get(f"/api/email/labels?account_id={compte}")

        assert reponse.status_code == 504, (
            f"le délai dépassé n'est pas distingué : {reponse.status_code}"
        )


class TestLeJetonDePaginationEstUneSaisieCliente:
    @pytest.mark.asyncio
    async def test_un_jeton_non_numerique_est_refuse_en_422(self, client):
        """Seul `decrypt_value` est simulé : le VRAI provider IMAP est
        construit, et sa conversion `int(page_token)` est synchrone, avant
        toute connexion. Le test ne touche donc pas le réseau, et le défaut
        est bien celui de la route."""
        compte = await _poser_compte_imap(client)

        with patch("app.routers.email.decrypt_value", return_value="secret"):
            reponse = await client.get(
                f"/api/email/messages?account_id={compte}&page_token=abc&max_results=5"
            )

        assert reponse.status_code == 422, (
            "une saisie cliente fautive est présentée comme une panne du "
            f"serveur de messagerie : {reponse.status_code} {reponse.text[:250]}"
        )
        message = reponse.text
        assert "invalid literal" not in message, (
            f"le texte brut d'une exception Python part au client : {message[:250]}"
        )

    @pytest.mark.asyncio
    async def test_un_jeton_negatif_est_refuse_aussi(self, client):
        compte = await _poser_compte_imap(client)

        with patch("app.routers.email.decrypt_value", return_value="secret"):
            reponse = await client.get(
                f"/api/email/messages?account_id={compte}&page_token=-3"
            )

        assert reponse.status_code == 422, (
            f"un décalage négatif est accepté : {reponse.status_code}"
        )

    @pytest.mark.asyncio
    async def test_un_chiffre_unicode_est_refuse(self, client):
        """`"²".isdigit()` vaut True, `int("²")` lève. Une garde écrite avec
        `isdigit` laisserait donc passer exactement le 502 d'origine."""
        compte = await _poser_compte_imap(client)

        with patch("app.routers.email.decrypt_value", return_value="secret"):
            reponse = await client.get(
                f"/api/email/messages?account_id={compte}&page_token=%C2%B2"
            )

        assert reponse.status_code == 422, (
            f"un chiffre Unicode contourne la garde : {reponse.status_code} "
            f"{reponse.text[:200]}"
        )
        assert "invalid literal" not in reponse.text, reponse.text[:200]

    @pytest.mark.asyncio
    async def test_un_jeton_demesure_est_refuse(self, client):
        """Au-delà de 4300 chiffres, `int()` refuse aussi ; et un décalage
        géant ferait chercher offset + max_results messages au serveur."""
        compte = await _poser_compte_imap(client)

        with patch("app.routers.email.decrypt_value", return_value="secret"):
            reponse = await client.get(
                f"/api/email/messages?account_id={compte}&page_token={'1' * 5000}"
            )

        assert reponse.status_code == 422, (
            f"un jeton de 5000 chiffres passe : {reponse.status_code} "
            f"{reponse.text[:200]}"
        )
        assert "Exceeds the limit" not in reponse.text, reponse.text[:200]

    @pytest.mark.asyncio
    async def test_un_jeton_valide_atteint_le_provider(self, client):
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.list_messages = AsyncMock(return_value=([], None))

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.get(
                f"/api/email/messages?account_id={compte}&page_token=50"
            )

        assert reponse.status_code == 200, reponse.text[:250]
        assert provider.list_messages.await_args.kwargs["page_token"] == "50"


class TestLaClassificationEmprunteLaBrancheImap:
    """B-259 — sixième membre de la famille B-172.

    `POST /api/email/messages/{id}/classify` a deux chemins : le message est
    déjà en cache local, ou il faut aller le chercher. Le second appelait
    `get_gmail_service_for_account` sans regarder `account.provider` : sur un
    compte IMAP, la classification rendait 401 « Access token expired or
    invalid », mot pour mot la sortie de B-172. Le cache masquait le défaut -
    la route est verte dès qu'un message a été stocké une fois.

    `ImapSmtpProvider` sait lire un message : la réparation est une branche,
    pas une fonctionnalité.
    """

    @pytest.mark.asyncio
    async def test_classifier_un_message_absent_du_cache(self, client):
        from datetime import datetime

        from app.services.email.base_provider import EmailMessageDTO

        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.get_message = AsyncMock(
            return_value=EmailMessageDTO(
                id="msg-b259",
                thread_id="fil-b259",
                subject="Relance devis",
                snippet="Bonjour, où en est le devis ?",
                from_email="client@example.invalid",
                from_name="Client",
                to_emails=["rb2@example.invalid"],
                date=datetime(2026, 9, 1, 10, 30),
                body_plain="Bonjour, où en est le devis ?",
                labels=["INBOX"],
            )
        )

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(
                f"/api/email/messages/msg-b259/classify?account_id={compte}",
                json={"force_reclassify": False},
            )

        assert "Access token" not in reponse.text, (
            "un compte IMAP reçoit le message d'un jeton OAuth Google : "
            f"{reponse.status_code} {reponse.text[:200]}"
        )
        assert reponse.status_code == 200, reponse.text
        provider.get_message.assert_awaited_once_with("msg-b259")

        corps = reponse.json()
        assert corps["message_id"] == "msg-b259"
        assert corps["priority"], corps

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("sujet", "categorie", "priorite", "score"),
        [
            ("Fichier pour le studio", "unknown", "medium", 55),
            ("Suivi du poste", "unknown", "medium", 55),
            ("Copie du rapport", "unknown", "medium", 55),
            ("Document (PO) n° 42", "business", "high", 85),
        ],
    )
    async def test_seul_po_isole_compte_dans_le_classement(
        self, client, sujet, categorie, priorite, score
    ):
        from datetime import datetime

        from app.services.email.base_provider import EmailMessageDTO

        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        message = EmailMessageDTO(
            id="INBOX::59",
            thread_id="INBOX::59",
            subject=sujet,
            snippet="Rien à faire.",
            from_email="camille@example.invalid",
            from_name="Camille",
            date=datetime(2020, 1, 1),
            labels=["INBOX"],
            has_attachments=True,
            attachment_count=1,
        )
        provider.get_message = AsyncMock(return_value=message)
        route = f"/api/email/messages/{message.id}/classify?account_id={compte}"

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            resultat = await client.post(route, json={"force_reclassify": False})
            relu = await client.post(route, json={"force_reclassify": True})

        provider.get_message.assert_awaited_once_with(message.id)
        for reponse in (resultat, relu):
            assert reponse.status_code == 200, reponse.text
            corps = reponse.json()
            assert (corps["category"], corps["priority"], corps["score"]) == (
                categorie, priorite, score
            ), corps
            assert corps["signals"].get("business") == (["po"] if categorie == "business" else None)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("sujet", "ancien_motif", "priorite", "en_cache"),
        [
            (
                "Fichier pour le studio",
                "Rouge (score: 85) - Catégorie : Business • Business : po • Pièce jointe",
                "medium",
                False,
            ),
            (
                "Document (PO) n° 42",
                "Rouge (score: 85) - Catégorie : Business • Business : po • Pièce jointe",
                "high",
                True,
            ),
            (
                "Devis pour le studio",
                "Rouge (score: 85) - Catégorie : Business • Business : devis, po",
                "high",
                False,
            ),
            ("Fichier pour le studio", "Défini manuellement par l'utilisateur", "high", True),
        ],
    )
    async def test_reclasse_seulement_les_anciens_faux_po(
        self, client, sujet, ancien_motif, priorite, en_cache
    ):
        from datetime import datetime

        from app.models import database
        from app.models.entities import EmailMessage
        from sqlmodel import Session

        compte = await _poser_compte_imap(client)
        date = datetime(2020, 1, 1)
        message = EmailMessage(
            id="INBOX::59",
            thread_id="INBOX::59",
            account_id=compte,
            subject=sujet,
            from_email="camille@example.invalid",
            to_emails="[]",
            date=date,
            internal_date=date,
            labels='["INBOX"]',
            has_attachments=True,
            category="business",
            priority="high",
            priority_score=85,
            priority_reason=ancien_motif,
        )
        with Session(database.sync_engine) as session:
            session.add(message)
            session.commit()

        route = f"/api/email/messages/INBOX::59/classify?account_id={compte}"
        resultat = await client.post(route, json={"force_reclassify": False})
        assert resultat.status_code == 200, resultat.text
        corps = resultat.json()
        assert corps["priority"] == priorite, corps
        assert corps["cached"] is en_cache, corps
        if not en_cache:
            assert "po" not in corps["signals"].get("business", [])
            suivant = await client.post(route, json={"force_reclassify": False})
            assert suivant.status_code == 200, suivant.text
            assert suivant.json()["cached"] is True
            assert suivant.json()["reason"] == corps["reason"]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("sujet", "extrait", "categorie", "priorite", "score", "signal"),
        [
            ("Pièces reçues", "À classer.", "unknown", "medium", 55, None),
            ("Documents reçus", "À classer.", "unknown", "medium", 55, None),
            ("Suite du dossier", "Pièce reçue ce matin.", "unknown", "medium", 55, None),
            ("(REÇU) du règlement", "", "transactional", "high", 95, "reçu"),
            ("Rec\u0327u du règlement", "", "transactional", "high", 95, "reçu"),
            ("Reçus de paiement", "", "transactional", "high", 95, "paiement"),
        ],
    )
    async def test_distingue_un_recu_des_pieces_recues(
        self, client, sujet, extrait, categorie, priorite, score, signal
    ):
        from datetime import datetime

        from app.services.email.base_provider import EmailMessageDTO

        compte = await _poser_compte_imap(client)
        message = EmailMessageDTO(
            id="INBOX::59",
            thread_id="INBOX::59",
            subject=sujet,
            snippet=extrait,
            from_email="camille@example.invalid",
            from_name="Camille",
            date=datetime(2020, 1, 1),
            labels=["INBOX"],
            has_attachments=True,
            attachment_count=1,
        )
        provider = MagicMock()
        provider.get_message = AsyncMock(return_value=message)
        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(
                f"/api/email/messages/{message.id}/classify?account_id={compte}",
                json={"force_reclassify": False},
            )

        assert reponse.status_code == 200, reponse.text
        corps = reponse.json()
        assert (corps["category"], corps["priority"], corps["score"]) == (
            categorie, priorite, score
        ), corps
        assert corps["signals"].get("transactional") == ([signal] if signal else None)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("sujet", "ancien_motif", "priorite", "en_cache"),
        [
            ("Pièces reçues", "Catégorie : Transactionnel • Transaction : reçu", "medium", False),
            ("Reçus de paiement", "Catégorie : Transactionnel • Transaction : paiement, reçu", "high", False),
            ("Reçu du règlement", "Catégorie : Transactionnel • Transaction : reçu", "high", True),
            ("Pièces reçues", "Défini manuellement par l'utilisateur", "high", True),
        ],
    )
    async def test_reclasse_seulement_les_anciens_faux_recus(
        self, client, sujet, ancien_motif, priorite, en_cache
    ):
        from datetime import datetime

        from app.models import database
        from app.models.entities import EmailMessage
        from sqlmodel import Session

        compte = await _poser_compte_imap(client)
        date = datetime(2020, 1, 1)
        message = EmailMessage(
            id="INBOX::59",
            thread_id="INBOX::59",
            account_id=compte,
            subject=sujet,
            from_email="camille@example.invalid",
            to_emails="[]",
            date=date,
            internal_date=date,
            labels='["INBOX"]',
            has_attachments=True,
            category="transactional",
            priority="high",
            priority_score=95,
            priority_reason=ancien_motif,
        )
        with Session(database.sync_engine) as session:
            session.add(message)
            session.commit()

        route = f"/api/email/messages/INBOX::59/classify?account_id={compte}"
        resultat = await client.post(route, json={"force_reclassify": False})
        assert resultat.status_code == 200, resultat.text
        corps = resultat.json()
        assert corps["cached"] is en_cache, corps
        assert corps["priority"] == priorite, corps
        if not en_cache:
            assert "reçu" not in corps["signals"].get("transactional", [])
            suivant = await client.post(route, json={"force_reclassify": False})
            assert suivant.status_code == 200, suivant.text
            assert suivant.json()["cached"] is True
            assert suivant.json()["reason"] == corps["reason"]

    @pytest.mark.asyncio
    async def test_un_serveur_imap_injoignable_reste_nomme(self, client):
        """La nouvelle branche ne réintroduit pas le recopiage de l'exception
        fermé par B-253."""
        compte = await _poser_compte_imap(client)
        provider = MagicMock()
        provider.get_message = AsyncMock(
            side_effect=RuntimeError("/Users/ludo/.therese/imap.log : TEMOIN-B259")
        )

        with (
            patch("app.routers.email.get_email_provider", return_value=provider),
            patch("app.routers.email.decrypt_value", return_value="secret"),
        ):
            reponse = await client.post(
                f"/api/email/messages/inconnu/classify?account_id={compte}",
                json={"force_reclassify": False},
            )

        assert reponse.status_code == 502, reponse.text
        assert "TEMOIN-B259" not in reponse.text, reponse.text[:200]
        assert "IMAP" in reponse.json().get("message", ""), reponse.text[:200]
