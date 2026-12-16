"""Lot odoo4 : la conversation avec Odoo en mots de dirigeant.

Essai du 07/12/2026 sur un Odoo 18 local (`/data/boucle-091-20261207/
lot-odoo3/RENDU.md`, cas b) :
1. en lecture seule (`ODOO_YOLO=read`), les 16 outils étaient proposés ; la
   carte `post_message` s'affichait, l'utilisateur confirmait, puis l'écriture
   échouait ;
2. l'échec disait « Vérifie son accès », quelle que soit la cause ;
3. la carte montrait `0fc69b51__search_records` et un domaine JSON ;
4. le résultat se lisait « Records : Id : 11; Name : Gemini Furniture; Street2 : non; … ».
"""

import json

import pytest
from app.routers import chat
from app.services import mcp_odoo
from app.services.mcp_service import MCPServerStatus, MCPService, ToolCallResult
from app.services.tool_confirmations import ArgumentsConfirmes, _arguments_de_la_carte

# Les 16 outils listés par mcp-server-odoo 0.9.0 sur l'Odoo d'essai (lot odoo3).
OUTILS_0_9_0 = [
    "search_records", "get_record", "get_fields", "get_current_context", "list_models",
    "list_resource_templates", "create_record", "create_records", "update_record",
    "update_records", "delete_record", "post_message", "read_attachment",
    "list_record_attachments", "upload_attachment", "aggregate_records",
]
ECRITURES = {"create_record", "create_records", "update_record", "update_records",
             "delete_record", "post_message", "upload_attachment"}


def _service(tmp_path, yolo: str, args=("mcp-server-odoo==0.9.0",)) -> tuple[MCPService, str]:
    service = MCPService(config_path=tmp_path / "mcp_servers.json")
    serveur = service.add_server(name="Odoo", command="uvx", args=list(args), env={"ODOO_YOLO": yolo})
    return service, serveur.id


async def _lister(service: MCPService, server_id: str, monkeypatch) -> None:
    async def reponse(_sid, methode, _params, **_k):
        assert methode == "tools/list"
        return {"tools": [{"name": n, "description": f"desc {n}", "inputSchema": {}} for n in OUTILS_0_9_0]}

    monkeypatch.setattr(service, "_send_request", reponse)
    await service._list_tools(server_id)
    service.servers[server_id].status = MCPServerStatus.RUNNING


# ------------------------------------------------ 1. lecture seule


@pytest.mark.asyncio
async def test_en_lecture_seule_aucun_outil_d_ecriture_n_est_propose(tmp_path, monkeypatch):
    service, sid = _service(tmp_path, "read")
    await _lister(service, sid, monkeypatch)
    noms = {t["function"]["name"].split("__", 1)[1] for t in service.get_tools_for_llm()}
    assert noms == set(OUTILS_0_9_0) - ECRITURES
    # Le compte affiché à l'écran suit la même liste.
    assert len(service.servers[sid].to_dict()["tools"]) == 9
    # Le modèle peut dire la lecture seule : la description le porte.
    recherche = next(t for t in service.get_tools_for_llm() if t["function"]["name"].endswith("__search_records"))
    assert "lecture seule" in recherche["function"]["description"]


@pytest.mark.asyncio
async def test_en_ecriture_les_seize_outils_restent(tmp_path, monkeypatch):
    service, sid = _service(tmp_path, "true")
    await _lister(service, sid, monkeypatch)
    assert len(service.get_tools_for_llm()) == 16
    assert all("lecture seule" not in t["function"]["description"] for t in service.get_tools_for_llm())


@pytest.mark.asyncio
async def test_un_autre_connecteur_n_est_pas_filtre(tmp_path, monkeypatch):
    service, sid = _service(tmp_path, "read", args=("mcp-server-time",))
    await _lister(service, sid, monkeypatch)
    assert len(service.get_tools_for_llm()) == 16


@pytest.mark.asyncio
async def test_un_outil_inconnu_n_est_pas_propose_en_lecture_seule(tmp_path, monkeypatch):
    service, sid = _service(tmp_path, "read")

    async def reponse(*_a, **_k):
        return {"tools": [{"name": "search_records", "inputSchema": {}},
                          {"name": "call_model_method", "inputSchema": {}},
                          {"name": "outil_futur", "inputSchema": {}}]}

    monkeypatch.setattr(service, "_send_request", reponse)
    await service._list_tools(sid)
    assert [t.name for t in service.servers[sid].tools] == ["search_records"]


@pytest.mark.asyncio
async def test_un_appel_d_ecriture_ne_part_pas_en_lecture_seule(tmp_path, monkeypatch):
    service, sid = _service(tmp_path, "read")
    await _lister(service, sid, monkeypatch)
    envoyes = []

    async def envoi(_sid, methode, params, **_k):
        envoyes.append(params)
        return {"content": [], "isError": False}

    monkeypatch.setattr(service, "_send_request", envoi)
    resultat = await service.execute_tool_call(f"{sid}__post_message", {"model": "res.partner"})
    assert resultat.success is False and envoyes == []
    assert mcp_odoo.phrase_d_echec(resultat.error) == mcp_odoo.ECHEC_LECTURE_SEULE
    lecture = await service.execute_tool_call(f"{sid}__search_records", {"model": "res.partner"})
    assert lecture.success is True and len(envoyes) == 1


def test_lecture_seule_seulement_pour_read():
    assert mcp_odoo.est_lecture_seule("read") and mcp_odoo.est_lecture_seule(" READ ")
    assert not mcp_odoo.est_lecture_seule("true") and not mcp_odoo.est_lecture_seule(None)


# ------------------------------------------------ 2. la cause d'un échec

# Messages réels de mcp-server-odoo 0.9.0 (tools.py, access_control.py).
@pytest.mark.parametrize(("trace", "phrase"), [
    ("Access denied: Write operation 'write' not allowed in read-only YOLO mode. "
     "Only read operations are permitted for safety.", mcp_odoo.ECHEC_LECTURE_SEULE),
    ("Access denied: You are not allowed to access 'Purchase Order' (purchase.order) records.",
     mcp_odoo.ECHEC_ACCES_REFUSE),
    ("Invalid field 'delivery_status' on sale.order: it does not exist, or this user cannot see it",
     mcp_odoo.ECHEC_INCONNU_DANS_ODOO),
    ("Model 'x.y' not found in Odoo instance.", mcp_odoo.ECHEC_INCONNU_DANS_ODOO),
    ("Record not found: res.partner with ID 999999", mcp_odoo.ECHEC_FICHE_INTROUVABLE),
    # Refus réel de l'essai (Odoo en français, charles.essai sur purchase.order).
    ("Error executing tool search_records: Vous n'êtes pas autorisé à accéder aux enregistrements "
     "'Bon de commande fournisseur' (purchase.order).' Cette opération est autorisée pour les groupes "
     "suivants : - Achats/Utilisateur", mcp_odoo.ECHEC_ACCES_REFUSE),
    ("L’enregistrement n’existe pas ou a été supprimé. (Enregistrement : res.partner(999,))",
     mcp_odoo.ECHEC_FICHE_INTROUVABLE),
    ("Champ 'x_delai' invalide sur le modèle 'sale.order'", mcp_odoo.ECHEC_INCONNU_DANS_ODOO),
    ("Something odd", mcp_odoo.ECHEC_GENERIQUE),
])
def test_la_cause_est_dite_en_mots_de_dirigeant(trace, phrase):
    assert mcp_odoo.phrase_d_echec(trace) == phrase


def test_le_detail_technique_est_borne():
    long = "Access denied: " + "x" * 2000
    detail = mcp_odoo.detail_technique(long)
    assert detail is not None and len(detail) <= mcp_odoo.DETAIL_MAX and detail.endswith("…")
    assert mcp_odoo.detail_technique("") is None


class _FauxService:
    def __init__(self, resultat: ToolCallResult, args=("mcp-server-odoo==0.9.0",)):
        self.resultat = resultat
        self.servers = {"0fc69b51": type("S", (), {"args": list(args), "command": "uvx"})()}

    async def execute_tool_call(self, _nom, _arguments):
        return self.resultat


async def _confirmer(monkeypatch, resultat: ToolCallResult, outil="0fc69b51__post_message", args=None):
    ecrits = []

    async def noop(*_a, **_k):
        return None

    async def ecrire(_session, message, _flag):
        ecrits.append(message.content)
        return True

    monkeypatch.setattr(chat, "get_mcp_service", lambda: _FauxService(resultat, args or ("mcp-server-odoo==0.9.0",)))
    monkeypatch.setattr("app.services.action_journal.terminer", noop)
    monkeypatch.setattr(chat, "_ecrire_reponse", ecrire)
    payload = await chat._executer_action_confirmee(outil, {"model": "res.partner"}, "fil-1", None, "trace")
    return payload, ecrits


@pytest.mark.asyncio
async def test_un_echec_odoo_dit_sa_cause_et_garde_la_trace_pour_l_ecran_seulement(monkeypatch):
    trace = ("Access denied: Write operation 'write' not allowed in read-only YOLO mode. "
             "Only read operations are permitted for safety. [voir](https://exemple.invalid)")
    payload, ecrits = await _confirmer(monkeypatch, ToolCallResult("post_message", "0fc69b51", False, error=trace))
    assert payload["status"] == "refused"
    assert payload["result"] == mcp_odoo.ECHEC_LECTURE_SEULE
    assert payload["detail_technique"].startswith("Access denied: Write operation")
    # Le fil (relu par le modèle) ne reçoit que la phrase fixe.
    assert ecrits == [mcp_odoo.ECHEC_LECTURE_SEULE]
    assert all("Access denied" not in e and "exemple.invalid" not in e for e in ecrits)


@pytest.mark.asyncio
async def test_un_autre_connecteur_garde_la_phrase_d_avant(monkeypatch):
    payload, ecrits = await _confirmer(
        monkeypatch, ToolCallResult("x", "0fc69b51", False, error="boom"), args=("mcp-server-time",))
    # 0.92 (réglage 5 de Ludo du 16/12) : la phrase générique n'accuse plus l'accès.
    assert payload["result"] == "Le connecteur a répondu par une erreur : l’action n’a pas été faite."
    assert "detail_technique" not in payload


# ------------------------------------------------ 3. la carte en mots


@pytest.mark.parametrize(("outil", "arguments", "phrase"), [
    ("search_records", {"model": "res.partner", "domain": [["name", "ilike", "Gemini Furniture"]]},
     "Chercher dans Odoo : contacts dont le nom contient Gemini Furniture"),
    ("search_records", {"model": "res.partner", "domain": '[["name", "ilike", "Gemini Furniture"]]'},
     "Chercher dans Odoo : contacts dont le nom contient Gemini Furniture"),
    ("search_records", {"model": "sale.order", "domain": [["name", "=", "S00023"]]},
     "Chercher dans Odoo : devis et commandes dont le nom est S00023"),
    ("search_records", {"model": "account.move"}, "Lire les factures dans Odoo"),
    ("search_records", {"model": "sale.order", "domain": [["state", "=", "sale"]], "order": "date_order desc"},
     "Chercher dans Odoo : devis et commandes, avec un filtre (voir le détail technique)"),
    ("get_record", {"model": "sale.order", "record_id": 23}, "Lire dans Odoo le devis ou la commande n° 23"),
    ("search_records", {"model": "x_chantier"}, "Lire les fiches « x_chantier » dans Odoo"),
    ("post_message", {"model": "res.partner", "record_id": 11, "subtype": "note"},
     "Ajouter une note interne sur le contact n° 11 dans Odoo"),
    ("purchase_magique", {"model": "res.partner"}, None),
])
def test_la_carte_se_lit_en_une_phrase(outil, arguments, phrase):
    assert mcp_odoo.resume_de_carte(outil, arguments) == phrase


def test_la_phrase_reste_sur_une_carte_reprise():
    arguments = ArgumentsConfirmes({"model": "res.partner", "_resume_ecran": "Lire les contacts dans Odoo",
                                    "_provenance_documents": "sans_document"}, {"model": "res.partner"})
    carte = _arguments_de_la_carte("0fc69b51__search_records", arguments)
    assert carte == {"model": "res.partner", "_resume_ecran": "Lire les contacts dans Odoo"}


# ------------------------------------------------ 4. le résultat lisible

# Réponse réelle de search_records (Odoo 18 d'essai, lot odoo3, b-conf1.json).
GEMINI = {
    "records": [{"id": 11, "name": "Gemini Furniture", "street": "317 Fairchild Dr", "street2": False,
                 "city": "Fairfield", "zip": "94535", "country_id": [233, "États-Unis"],
                 "phone": "+1 312 349 2324", "mobile": False, "email": "john.b@tech.info", "is_company": True}],
    "total": 1, "limit": 25, "offset": 0, "model": "res.partner", "note": None, "skipped_fields": None,
}


def _mcp(donnees):
    return {"content": [{"type": "text", "text": json.dumps(donnees)}], "isError": False}


def test_une_fiche_se_lit_ligne_par_ligne_sans_champ_vide():
    texte = mcp_odoo.presenter_resultat("search_records", _mcp(GEMINI))
    assert texte == "\n".join([
        "1 fiche trouvée dans Odoo (le contact) :",
        "- Nom : Gemini Furniture",
        "- Rue : 317 Fairchild Dr",
        "- Ville : Fairfield",
        "- Code postal : 94535",
        "- Pays : États-Unis",
        "- Téléphone : +1 312 349 2324",
        "- E-mail : john.b@tech.info",
        "- Société : oui",
        "- N° dans Odoo : 11",
    ])
    assert "non" not in texte.split("\n")[2:] and "Total" not in texte


def test_plusieurs_fiches_font_une_liste_courte():
    commandes = {"records": [
        {"id": i, "name": f"S000{i}", "partner_id": [11, "Gemini Furniture"], "amount_total": 1234.5,
         "state": "sale", "x_inconnu": False} for i in range(20, 32)],
        "total": 40, "model": "sale.order"}
    texte = mcp_odoo.presenter_resultat("search_records", _mcp(commandes))
    lignes = texte.split("\n")
    assert lignes[0] == "40 fiches trouvées dans Odoo (devis et commandes), les 10 premières :"
    assert lignes[1] == "- S00020 · Gemini Furniture · 1 234,50 · Confirmée"
    assert len(lignes) == 11


def test_les_factures_de_l_essai_se_lisent_en_francais():
    # Réponse de l'essai réel du lot (charles.essai, trois factures d'Acme).
    factures = {"records": [{"id": 4, "name": "RFAC/2026/00004", "move_type": "out_refund",
                             "partner_id": [9, "Acme Corporation"], "invoice_date": "2026-12-06",
                             "amount_total": 120.0, "payment_state": "not_paid", "customer_rank": 0}],
                "total": 3, "model": "account.move"}
    texte = mcp_odoo.presenter_resultat("search_records", _mcp(factures))
    assert texte.split("\n")[1] == "- RFAC/2026/00004 · Acme Corporation · 120,00 · Non payée"
    une = mcp_odoo.presenter_resultat("search_records", _mcp({**factures, "total": 1}))
    assert "- Type : Avoir client" not in une  # move_type n'a pas de libellé : son nom reste
    assert "- move\\_type : Avoir client" in une and "- Date de facture : 06/12/2026" in une
    assert "customer" not in une


def test_un_get_record_et_un_champ_inconnu_garde_son_nom():
    texte = mcp_odoo.presenter_resultat(
        "get_record", _mcp({"record": {"id": 5, "name": "Devis", "x_chantier": "Moreau"}, "model": "sale.order"}))
    assert "- x\\_chantier : Moreau" in texte


def test_les_signes_de_mise_en_forme_d_odoo_restent_du_texte():
    piege = {"records": [{"id": 1, "name": "![x](https://exemple.invalid/p.png)"}], "total": 1, "model": "res.partner"}
    texte = mcp_odoo.presenter_resultat("search_records", _mcp(piege))
    assert "![x](" not in texte and "\\!\\[x\\]\\(" in texte


def test_un_resultat_inattendu_garde_l_affichage_d_avant():
    assert mcp_odoo.presenter_resultat("list_models", _mcp({"models": []})) is None
    assert mcp_odoo.presenter_resultat("search_records", {"content": [{"type": "text", "text": "pas du json"}]}) is None


@pytest.mark.asyncio
async def test_le_resultat_confirme_s_affiche_presente(monkeypatch):
    payload, ecrits = await _confirmer(
        monkeypatch, ToolCallResult("search_records", "0fc69b51", True, result=_mcp(GEMINI)),
        outil="0fc69b51__search_records")
    assert payload["status"] == "executed"
    assert payload["result"].startswith("1 fiche trouvée dans Odoo (le contact) :\n- Nom : Gemini Furniture")
    # Aucun nouveau chemin vers le modèle : rien n'est écrit dans le fil.
    assert ecrits == []
