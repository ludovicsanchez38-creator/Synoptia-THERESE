"""Suites d'actions tirées au hasard (graine fixe), comparées après chaque action au registre tenu à part."""
import json
import random
import re
import traceback
from collections import Counter
from datetime import date, timedelta
from fractions import Fraction

from tests.argent_094 import horloge
from tests.argent_094.registre import (
    F,
    Ligne,
    Piece,
    Registre,
    arr,
    memes_montants,
    trimestre,
    tva_encaissee,
)

MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre")
OUTIL = "modifier_ou_annuler"
R = "/api/invoices"


def cents(v) -> int:
    x = Fraction(repr(float(v))) * 100
    n = round(x)
    if abs(x - n) > Fraction(1, 10_000):
        raise ValueError(f"montant à plus de deux décimales : {v!r}")
    return n


def eur(c: int, virgule=False) -> str:
    s = f"{abs(c) // 100}.{abs(c) % 100:02d}"
    s = ("-" if c < 0 else "") + s
    return s.replace(".", ",") if virgule else s


def fr(c: int, devise="EUR") -> str:
    entier, cts = f"{abs(c) // 100:,}".replace(",", " "), f"{abs(c) % 100:02d}"
    return f"{'-' if c < 0 else ''}{entier},{cts} {'€' if devise == 'EUR' else devise}"


def plat(texte: str) -> str:
    return " ".join(texte.replace("\u00a0", " ").replace("\u202f", " ").split())


class Fabrique:
    def __init__(self, client, graine, tmp_path):
        self.c, self.g, self.h, self.tmp = client, graine, random.Random(graine), tmp_path
        self.r = Registre()
        self.histoire: list[str] = []
        self.ecarts: list[str] = []
        self.vus: set = set()
        self.refus: Counter = Counter()
        self.exemples: dict = {}
        self.clients: list[str] = []
        self.noms: dict[str, str] = {}
        self.faits: Counter = Counter()

    # --- outils -------------------------------------------------------------------------------------

    def ecart(self, categorie, piece, texte):
        cle = (categorie, piece.id if piece else None)
        if cle in self.vus:
            return
        self.vus.add(cle)
        fil = [x for x in self.histoire if piece is None or piece.id[:8] in x][-14:]
        self.ecarts.append(f"[{categorie}] {texte}\n      histoire : " + "\n                 ".join(fil))

    def note(self, texte):
        self.histoire.append(f"{len(self.histoire):02d} {horloge.aujourdhui()} {texte}")

    def refuse(self, action, message, contexte=""):
        message = re.sub(r"\b(?:FACT|DEV)-\d{4}-\d+|PROV-\w+", "<n>", str(message))
        message = re.sub(r"\d[\d\s\u00a0\u202f.,]*", "# ", message)
        self.refus[(action, message[:230])] += 1
        self.exemples.setdefault((action, message[:230]), f"graine {self.g}, pas {len(self.histoire)} : {contexte}"[:400])
        self.note(f"   refus de {action} : {message[:150]} | {contexte[:120]}")

    async def http(self, methode, url, **k):
        rep = await getattr(self.c, methode)(url, **k)
        if methode == "get" and rep.status_code >= 400 and "/pdf" not in url:
            raise RuntimeError(f"{url} {k} -> {rep.status_code} {rep.text[:300]}")
        if rep.status_code >= 500:
            self.ecart("500", None, f"{methode} {url} {k} -> {rep.status_code} {rep.text[:300]}")
        return rep

    async def outil(self, nom, session=None, **arguments):
        from app.models.database import get_session_context
        from app.services.workspace_tools import execute_workspace_tool

        async with get_session_context() as session:
            return await execute_workspace_tool(nom, arguments, session)

    async def carte(self, **arguments):
        """Prépare la carte d'une correction ou d'un paiement ; (carte, None) ou (None, motif)."""
        from app.models.database import get_session_context
        from app.services import changements

        try:
            async with get_session_context() as session:
                return await changements.preparer(arguments, session, None, "global", None), None
        except changements.Refus as refus:
            return None, str(refus)

    async def accepter(self, carte):
        return json.loads(await self.outil(OUTIL, **carte))

    async def preparer_piece(self, demande, **arguments):
        from app.models.database import get_session_context
        from app.services import brouillon_facture

        async with get_session_context() as session:
            return await brouillon_facture.preparer_dans_le_fil(arguments, session, demande, None)

    # --- tirages ------------------------------------------------------------------------------------

    def lignes(self, n=None, ttc_possible=False):
        h, resultat = self.h, []
        taux_du_jour = h.choice([[20], [20], [10], [20, 10], [20, 5.5], [20, 10, 5.5], [8.5, 2.1], [20, 0]])
        for i in range(n or h.choice([1, 1, 2, 2, 3, 4])):
            q = h.choice([1, 1, 1, 2, 3, 4, 7, 12, 1.5, 2.5, 0.5, 0.25, 7.25, 3.75, 33])
            prix = h.choice([h.randrange(1, 2000) / 100, h.randrange(20, 900), h.randrange(100, 90000) / 100, h.randrange(1000, 99999) / 1000,
                             h.choice([33.33, 66.67, 19.99, 0.35, 1.125, 45.55])])
            nom = h.choice(["Pose", "Fourniture", "Main d'œuvre", "Déplacement", "Réparation", "Buffet", "Peinture", "Joint"]) + f" n° {i + 1} lot {h.randrange(100, 999)}"
            resultat.append(Ligne(nom, F(q), F(prix), F(h.choice(taux_du_jour)), ttc=ttc_possible and h.random() < .4))
        return resultat

    @staticmethod
    def en_json(lignes, conversation=False):
        return [{"description": x.nom, "quantity": float(x.quantite), "tva_rate": float(x.taux),
                 ("unit_price_ttc" if x.ttc and conversation else "unit_price_ht"): float(x.prix)} for x in lignes]

    def piece_au_hasard(self, genre, statuts):
        choix = self.r.vivantes(genre, statuts)
        return self.h.choice(choix) if choix else None

    # --- lecture d'une pièce rendue ------------------------------------------------------------------

    def ranger(self, rep, genre, *, attendu=None, brutes=None, **champs) -> Piece:
        p = Piece(id=rep["id"], genre=genre, client=rep["contact_id"], devise=rep["currency"], sans_tva=not rep["tva_applicable"],
                  emission=date.fromisoformat(rep["issue_date"][:10]), echeance=date.fromisoformat(rep["due_date"][:10]), numero=rep["invoice_number"], **champs)
        p.lignes = [(F(x["tva_rate"]) if rep["tva_applicable"] else F(0), cents(x["total_ht"]), cents(x["total_ttc"])) for x in rep["lines"]]
        p.notes, p.commande = rep["notes"], rep["purchase_order"]
        p.service = date.fromisoformat(rep["service_date"][:10]) if rep["service_date"] else None
        self.r.pieces[p.id] = p
        if p.origine:
            p.corrige = self.r.pieces[p.origine]
            p.corrige.corrections.append(p)
        rendu = [(h, t) for _, h, t in p.lignes]
        if attendu is not None and attendu != rendu:
            if not memes_montants(brutes or [], attendu, rendu):
                self.ecart("lignes à la création", p, f"{p.id[:8]} attendu {attendu}, rendu {rendu} pour {[(str(x.quantite), str(float(x.prix)), 'TTC' if x.ttc else 'HT', str(float(x.taux))) for x in brutes or []]}")
            else:
                self.faits["un centime à la création"] += 1
        return p

    def verifier_l_echeance_dite(self, p, echeance):
        voulue = echeance.get("due_date") or (horloge.aujourdhui() + timedelta(days=30)).isoformat()
        if p.echeance.isoformat() != voulue:
            self.ecart("échéance à la création", p, f"demandée {voulue}, posée {p.echeance}")

    async def lire(self, identifiant):
        return (await self.http("get", f"{R}/{identifiant}")).json()

    def echeance_dite(self) -> tuple[dict, str, bool]:
        """Ce que la personne dit de l'échéance : rien, un délai ou une date. Le modèle en fait une date dans les deux cas."""
        if self.h.random() >= .3:
            return {}, "", False
        jours, date_donnee = self.h.choice([1, 7, 15, 30, 45, 60]), self.h.random() < .5
        jour = horloge.aujourdhui() + timedelta(days=jours)
        return {"due_date": jour.isoformat()}, f", à régler pour le {jour:%d/%m/%Y}" if date_donnee else f", payable à {jours} jours", date_donnee

    # --- actions --------------------------------------------------------------------------------------

    async def creer(self):
        genre = self.h.choice(["facture", "facture", "facture", "devis", "devis"])
        client = self.h.choice(self.clients)
        sans_tva, devise = self.h.random() < .12, "CHF" if self.h.random() < .08 else "EUR"
        conversation = self.h.random() < .5
        lignes = self.lignes(ttc_possible=conversation and not sans_tva)
        jour = horloge.aujourdhui()
        champs = {"contact_id": client, "document_type": genre, "tva_applicable": not sans_tva, "currency": devise}
        echeance, dit, choisie = self.echeance_dite()
        champs |= echeance
        if conversation:
            prets, refus = await self.preparer_piece(f"Prépare la pièce{dit}", **champs, piece_distincte=True, lines=self.en_json(lignes, True))
            if refus:
                return self.refuse("créer par la conversation", refus, str(self.en_json(lignes, True)))
            recu = json.loads(await self.outil("create_invoice", **prets))
            if not recu.get("success"):
                self.ecart("carte acceptée puis refusée", None, f"create_invoice {champs} {self.en_json(lignes, True)} -> {recu}")
                return None
            rep = await self.lire(recu["invoice_id"])
        else:
            # Le formulaire envoie toujours une date, et dit si la personne y a touché.
            choisie = bool(echeance)
            formulaire = {} if genre == "devis" else {"due_date": (jour + timedelta(days=30)).isoformat(), "echeance_choisie": choisie}
            retour = await self.http("post", R, json={**formulaire, **champs, "lines": self.en_json(lignes)})
            if retour.status_code != 200:
                return self.refuse("créer à l'écran", retour.text, str(champs))
            rep = retour.json()
        p = self.ranger(rep, genre, attendu=[x.montants(sans_tva) for x in lignes], brutes=lignes, choisie=genre == "facture" and choisie)
        self.verifier_l_echeance_dite(p, echeance)
        self.note(f"créer {genre} {p.id[:8]} {'conversation' if conversation else 'écran'} {[(str(x.quantite), str(float(x.prix)), 'TTC' if x.ttc else 'HT', str(float(x.taux))) for x in lignes]}"
                  f"{' sans TVA' if sans_tva else ''} {devise} éch. {p.echeance} total {eur(p.ttc)}")
        return p

    async def corriger_a_l_ecran(self):
        genre = self.h.choice(["facture", "devis"])
        p = self.piece_au_hasard(genre, ("draft",) if genre == "facture" else ("draft", "sent", "accepted"))
        if not p or p.solde_de or p.acompte_sur:
            return None
        lignes = self.lignes()
        jour = horloge.aujourdhui()
        due = p.echeance if self.h.random() < .6 else max(p.emission, jour) + timedelta(days=self.h.randrange(1, 60))
        corps = {"contact_id": p.client, "document_type": p.genre, "currency": p.devise, "issue_date": p.emission.isoformat(), "due_date": due.isoformat(),
                 "client_address": "3 rue du Four, Manosque", "lines": self.en_json(lignes), "notes": p.notes or None,
                 "echeance_choisie": True if p.genre == "facture" and due != p.echeance else None}
        if p.genre == "devis":
            corps["validite_jours"] = (due - p.emission).days
        corps = {k: v for k, v in corps.items() if v is not None}
        rep = await self.http("put", f"{R}/{p.id}", json=corps)
        self.note(f"corriger à l'écran {p.id[:8]} éch. {due} {[(str(x.quantite), str(float(x.prix)), str(float(x.taux))) for x in lignes]}")
        if rep.status_code != 200:
            return self.refuse("corriger à l'écran", rep.text, str(corps))
        if due != p.echeance:
            p.choisie = p.genre == "facture"
        p.echeance = due
        voulues = [(x.taux if not p.sans_tva else F(0), *x.montants(p.sans_tva)) for x in lignes]
        rendues = [(F(x["tva_rate"]) if not p.sans_tva else F(0), cents(x["total_ht"]), cents(x["total_ttc"])) for x in rep.json()["lines"]]
        if voulues != rendues:
            if [v[0] for v in voulues] != [r[0] for r in rendues] or not memes_montants(lignes, [v[1:] for v in voulues], [r[1:] for r in rendues]):
                self.ecart("lignes après correction à l'écran", p, f"attendu {voulues}, rendu {rendues}")
            else:
                self.faits["un centime à la correction"] += 1
        p.lignes = rendues
        return p

    async def corriger_par_carte(self):
        p = self.piece_au_hasard(self.h.choice(["facture", "devis"]), ("draft",))
        if not p or p.solde_de:
            return None
        rep = await self.lire(p.id)
        ops, n = [], len(rep["lines"])
        base = {i: (F(x["quantity"]), F(x["unit_price_ht"]), F(x["tva_rate"]), cents(x["total_ht"]), cents(x["total_ttc"])) for i, x in enumerate(rep["lines"])}
        attendu = dict(base)
        geste = self.h.choice(["quantité", "prix", "taux", "ajouter", "retirer", "remise", "remise ligne", "deux", "mentions", "mentions et prix"])
        mentions = {}
        exact = True
        if geste in ("quantité", "deux"):
            i, q = self.h.randrange(n), self.h.choice([1, 2, 5, 8, 2.5, 0.75])
            ops.append({"ligne": str(i + 1), "quantity": q})
            quant, prix, taux, _, _ = attendu[i]
            attendu[i] = (F(q), prix, taux, None, None)
        if geste in ("prix", "mentions et prix"):
            i, prix = self.h.randrange(n), self.h.randrange(100, 90000) / 100
            ops.append({"ligne": rep["lines"][i]["description"] if self.h.random() < .5 else str(i + 1), "unit_price_ht": prix})
            attendu[i] = (attendu[i][0], F(prix), attendu[i][2], None, None)
        if geste == "taux" and not p.sans_tva:
            i, t = self.h.randrange(n), self.h.choice([20, 10, 5.5])
            ops.append({"ligne": str(i + 1), "tva_rate": t})
            attendu[i] = (attendu[i][0], attendu[i][1], F(t), None, None)
        if geste in ("ajouter", "deux"):
            ops.append({"operation_ligne": "ajouter", "description": f"Ajout {self.h.randrange(100, 999)}", "quantity": 2, "unit_price_ht": 12.35,
                        "tva_rate": 0 if p.sans_tva else 10})
            attendu[n] = (F(2), F("12.35"), F(0 if p.sans_tva else 10), None, None)
        if geste == "retirer" and n > 1:
            i = self.h.randrange(n)
            ops.append({"ligne": str(i + 1), "operation_ligne": "retirer"})
            attendu.pop(i)
        pct = None
        if geste.startswith("remise"):
            pct = self.h.choice([10, 5, 15, 2.5, 33.33, 7])
            ops.append({"remise_pourcent": pct, **({"ligne": str(self.h.randrange(n) + 1)} if geste == "remise ligne" else {})})
            exact = False
        if geste.startswith("mentions"):
            jour = p.emission
            for champ in self.h.sample(["due_date", "service_date", "notes", "purchase_order"], self.h.choice([1, 2, 3])):
                mentions[champ] = {"due_date": (jour + timedelta(days=self.h.randrange(1, 70))).isoformat(), "service_date": (jour - timedelta(days=self.h.randrange(0, 20))).isoformat(),
                                   "notes": self.h.choice(["Chantier à finir avant le gel", "Merci de votre confiance", "Accès par la cour"]), "purchase_order": f"BC-{self.h.randrange(100, 999)}"}[champ]
        if not ops and not mentions:
            return None
        arguments = {"quoi": p.genre, "geste": "modifier", "cible": p.id if p.numero.startswith("PROV") else p.numero, **mentions}
        if ops:
            arguments |= ({"operations": ops} if len(ops) > 1 or self.h.random() < .5 else ops[0])
        carte, refus = await self.carte(**arguments)
        self.note(f"corriger par carte {p.id[:8]} {geste} {ops} {mentions}")
        if refus:
            return self.refuse(f"corriger par carte ({geste})", refus, f"{ops} {mentions} sur {[(x['quantity'], x['unit_price_ht'], x['tva_rate']) for x in rep['lines']]}")
        recu = await self.accepter(carte)
        if not recu.get("success"):
            self.ecart("carte acceptée puis refusée", p, f"{arguments} -> {recu}")
            return None
        apres = await self.lire(p.id)
        nouvelles = [(F(x["tva_rate"]) if not p.sans_tva else F(0), cents(x["total_ht"]), cents(x["total_ttc"])) for x in apres["lines"]]
        ttc_avant, ht_avant = p.ttc, p.ht
        if "due_date" in mentions:
            p.echeance, p.choisie = date.fromisoformat(mentions["due_date"]), p.genre == "facture"
        p.service = date.fromisoformat(mentions["service_date"]) if "service_date" in mentions else p.service
        p.notes, p.commande = mentions.get("notes", p.notes), mentions.get("purchase_order", p.commande)
        if exact:
            voulues, lues = [], []
            for i in sorted(attendu):
                q, prix, taux, ht, ttc = attendu[i]
                ttc_connu = round(float(prix), 4) != float(prix)  # prix venu d'un TTC, gardé à huit décimales
                lues.append((Ligne("", q, prix, taux), ttc_connu))
                if ht is None:
                    if ttc_connu:
                        brut = q * prix * 100
                        ht = arr(brut)
                        ttc = ht if p.sans_tva else arr(brut * (1 + taux / 100))
                    else:
                        ht, ttc = Ligne("", q, prix, taux).montants(p.sans_tva)
                voulues.append((taux if not p.sans_tva else F(0), ht, ttc))
            if voulues != nouvelles:
                if len(voulues) != len(nouvelles) or not all(
                        a[0] == b[0] and (memes_montants([lue], [a[1:]], [b[1:]]) or (converti and abs(a[1] - b[1]) <= 1 and abs(a[2] - b[2]) <= 1))
                        for (lue, converti), a, b in zip(lues, voulues, nouvelles, strict=True)):
                    self.ecart("lignes après correction", p, f"{ops} attendu {voulues}, rendu {nouvelles}")
                else:
                    self.faits["un centime par carte"] += 1
        elif pct:
            if geste == "remise":
                attendu_ht, attendu_ttc = arr(Fraction(ht_avant) * (1 - F(pct) / 100)), arr(Fraction(ttc_avant) * (1 - F(pct) / 100))
                ht, ttc = sum(h for _, h, _ in nouvelles), sum(t for _, _, t in nouvelles)
                if abs(ht - attendu_ht) > 1 and abs(ttc - attendu_ttc) > 1:
                    self.ecart("remise", p, f"{pct} % sur HT {ht_avant} TTC {ttc_avant} : HT {ht} (attendu {attendu_ht}), TTC {ttc} (attendu {attendu_ttc})")
        p.lignes = nouvelles
        if cents(apres["total_ttc"]) != p.ttc:
            self.ecart("total après correction", p, f"TTC {apres['total_ttc']} contre {eur(p.ttc)}")
        if "lines" in carte["_valeurs"] and fr(p.ttc, p.devise) not in plat(carte["apres"]):
            self.ecart("la carte ne montre pas le total enregistré", p, f"{plat(carte['apres'])[:300]} contre {fr(p.ttc, p.devise)}")
        return p

    async def emettre(self, p=None):
        p = p or self.piece_au_hasard(self.h.choice(["facture", "facture", "avoir"]), ("draft",))
        if not p:
            return None
        jour = horloge.aujourdhui()
        serie = (await self.http("get", f"{R}/billing/profile-status")).json()["numerotation"]
        rep = await self.http("put", f"{R}/{p.id}", json={"status": "sent", "numero_attendu": serie["prochain"]})
        self.note(f"émettre {p.genre} {p.id[:8]} (échéance {p.echeance}, brouillon du {p.emission})")
        if rep.status_code != 200:
            return self.refuse(f"émettre {p.genre}", rep.text, f"{p.genre} {eur(p.ttc)} {'solde' if p.solde_de else ''}{'acompte' if p.acompte_sur else ''}")
        self.r.emettre(p, jour)
        return p

    async def statut_du_devis(self):
        p = self.piece_au_hasard("devis", ("draft", "sent", "accepted"))
        if not p:
            return None
        nouveau = self.h.choice(["sent", "accepted", "accepted", "refused", "expired"])
        rep = await self.http("patch", f"{R}/{p.id}/devis-status", json={"status": nouveau})
        self.note(f"devis {p.id[:8]} -> {nouveau}")
        if rep.status_code != 200:
            return self.refuse("statut du devis", rep.text, nouveau)
        p.statut = nouveau
        return p

    def phrase(self, p, montant, jour):
        """(phrase de la personne, arguments du modèle), montant et date justes."""
        auj, reste = horloge.aujourdhui(), p.reste - montant
        nom = self.noms[p.client]
        v = lambda c: eur(c, True).removesuffix(",00")  # noqa: E731
        quand = {auj: "aujourd’hui", auj - timedelta(days=1): "hier", auj - timedelta(days=2): "avant-hier"}.get(jour) or self.h.choice(
            [f"le {jour:%d/%m/%Y}", f"le {jour.day} {MOIS[jour.month - 1]}" + ("" if jour.year == auj.year else f" {jour.year}")])
        devise = "€" if p.devise == "EUR" else p.devise
        if montant == p.reste:
            phrases = [f"{nom} a tout réglé {quand}", f"{nom} m’a payé {v(montant)} {devise} {quand}", f"Reçu {v(montant)} {devise} {quand} pour la {p.numero}, c’est soldé",
                       f"La {p.numero} est payée, virement de {v(montant)} {devise} arrivé {quand}"]
        else:
            phrases = [f"{nom} m’a réglé {v(montant)} {devise} {quand}", f"J’ai reçu {v(montant)} {devise} de {nom} {quand}, il reste {v(reste)} {devise}",
                       f"Chèque de {v(montant)} {devise} encaissé {quand} pour la {p.numero}", f"{nom} m’a versé {v(montant)} {devise} {quand} sur les {v(p.ttc)} {devise}",
                       f"{quand[:1].upper() + quand[1:]}, {nom} m’a donné {v(montant)} {devise}, elle me doit encore {v(reste)} {devise}",
                       f"Virement de {v(montant)} {devise} reçu {quand}. Le solde de {v(reste)} {devise} viendra plus tard"]
        dite = self.h.choice(phrases)
        arguments = {"quoi": "paiement", "geste": "modifier", "cible": p.numero, "date": jour.isoformat()}
        if "tout réglé" in dite:
            arguments["reglement_integral"] = True
        else:
            arguments["montant"] = float(eur(montant))
        return dite, arguments

    async def payer(self):
        p = self.piece_au_hasard("facture", ("sent", "partial"))
        if not p or p.reste <= 0:
            return None
        auj = horloge.aujourdhui()
        jour = max(p.emission, auj - timedelta(days=self.h.choice([0, 0, 1, 2, 5, 12])))
        montant = p.reste if self.h.random() < .45 or p.reste < 5 else self.h.choice([self.h.randrange(1, p.reste), arr(Fraction(p.reste) / 2), max(1, p.reste // 10000 * 5000 or p.reste // 2)])
        avoir_ouvert = any(a.origine == p.id and a.emise and a.statut in ("sent", "partial", "overdue") for a in self.r.vivantes("avoir"))
        conversation = self.h.random() < .5
        if conversation:
            from app.services import changements, changements_paiements

            dite, arguments = self.phrase(p, montant, jour)
            self.note(f"payer {p.id[:8]} {p.numero} par la conversation : « {dite} » reste {eur(p.reste)}")
            try:
                changements_paiements.verifier_demande(arguments, dite)
            except changements.Refus as refus:
                return self.refuse("payer par la conversation", refus, f"« {dite} » {arguments} reste {eur(p.reste)} total {eur(p.ttc)}")
            carte, motif = await self.carte(**arguments)
            if motif:
                return self.refuse("payer par la conversation" + (" (avoir ouvert)" if avoir_ouvert else ""), motif, f"« {dite} » {arguments} reste {eur(p.reste)} total {eur(p.ttc)}")
            if "apres" not in carte:
                self.refuse("payer : choix demandé", carte.get("a_savoir"), f"« {dite} »")
                return None
            if f"{jour:%d/%m/%Y} : {fr(montant, p.devise)}" not in plat(carte["apres"]) or f"Reste dû {fr(p.reste - montant, p.devise)}" not in plat(carte["apres"]):
                self.ecart("carte de paiement", p, f"« {dite} » -> {plat(carte['apres'])}")
            recu = await self.accepter(carte)
            if not recu.get("success"):
                self.ecart("carte acceptée puis refusée", p, f"« {dite} » -> {recu}")
                return None
        else:
            corps = {"payment_date": jour.isoformat()}
            if montant != p.reste or p.versements or self.h.random() < .3:
                corps |= {"montant": float(eur(montant)), "reste_attendu": float(eur(p.reste))}
            rep = await self.http("patch", f"{R}/{p.id}/mark-paid", json=corps)
            self.note(f"payer {p.id[:8]} {p.numero} à l'écran {corps}")
            if rep.status_code != 200:
                return self.refuse("payer à l'écran", rep.text, f"{corps} reste {eur(p.reste)}")
        solde = montant == p.reste
        p.versements.append((jour, montant))
        p.statut = "paid" if solde else "partial"
        if p.statut == "paid":
            p.paye_le = max(j for j, _ in p.versements)
        return p

    async def retirer_un_versement(self):
        """Le dernier paiement noté se retire, à l'écran ou par la conversation. Rien d'autre ne bouge."""
        p = self.piece_au_hasard("facture", ("partial", "paid"))
        if not p or not p.versements:
            return None
        jour, montant = p.versements[-1]
        conversation = self.h.random() < .5
        self.note(f"retirer de {p.id[:8]} {p.numero} le versement de {eur(montant)} du {jour} {'conversation' if conversation else 'écran'}")
        if conversation:
            carte, motif = await self.carte(quoi="paiement", geste="annuler", cible=p.numero)
            if motif:
                return self.refuse("retirer un versement", motif, eur(montant))
            recu = await self.accepter(carte)
            if not recu.get("success"):
                self.ecart("carte acceptée puis refusée", p, f"retrait -> {recu}")
                return None
        else:
            rep = await self.http("post", f"{R}/{p.id}/retirer-versement", json={"date": jour.isoformat(), "montant": float(eur(montant))})
            if rep.status_code != 200:
                return self.refuse("retirer un versement", rep.text, eur(montant))
        p.versements.pop()
        p.statut, p.paye_le = ("partial" if p.versements else "sent"), None
        return p

    async def rembourser(self):
        p = self.piece_au_hasard("avoir", ("sent",))
        if not p:
            return None
        jour = max(p.emission, horloge.aujourdhui() - timedelta(days=self.h.choice([0, 1])))
        rep = await self.http("patch", f"{R}/{p.id}/mark-paid", json={"payment_date": jour.isoformat()})
        self.note(f"rembourser l'avoir {p.id[:8]} le {jour}")
        if rep.status_code != 200:
            return self.refuse("rembourser", rep.text)
        p.versements.append((jour, p.ttc))
        p.statut, p.paye_le = "paid", jour
        return p

    async def avoir(self):
        f = self.piece_au_hasard("facture", ("sent", "partial", "paid"))
        if not f:
            return None
        deja = sum(a.ttc for a in self.r.vivantes("avoir") if a.origine == f.id and a.emise)
        libre = f.ttc - deja
        if libre <= 0:
            return None
        rep = await self.lire(f.id)
        conversation = self.h.random() < .5
        if self.h.random() < .4 and deja == 0 and not f.solde_de:  # la facture entière
            lignes = [{"description": x["description"], "quantity": x["quantity"], "unit_price_ht": x["unit_price_ht"], "tva_rate": x["tva_rate"]} for x in rep["lines"]]
            attendu = [(h, t) for _, h, t in f.lignes]
        else:  # un geste d'une seule ligne, à un taux de la facture
            taux, h, t = self.h.choice(f.lignes)
            restant = min(t, libre)
            if restant <= 1:
                return None
            montant = self.h.randrange(1, restant + 1)
            ligne = Ligne("Geste commercial", F(1), F(eur(montant)), taux, ttc=True)
            attendu = [ligne.montants(f.sans_tva)]
            if conversation:
                lignes = self.en_json([ligne], True)
            else:
                ht = float(f"{float(ligne.prix) / (1 + float(taux) / 100):.2f}")
                ligne = Ligne("Geste commercial", F(1), F(ht), taux)
                attendu, lignes = [ligne.montants(f.sans_tva)], self.en_json([ligne])
            if attendu[0][1] > libre or attendu[0][1] <= 0:
                return None
        if conversation:
            prets, refus = await self.preparer_piece(f"Fais un avoir sur la {f.numero}", document_type="avoir", facture_origine=f.numero, tva_applicable=not f.sans_tva, lines=lignes)
            if refus:
                return self.refuse("avoir par la conversation", refus, f"{lignes} sur {eur(f.ttc)} déjà {eur(deja)}")
            recu = json.loads(await self.outil("create_invoice", **prets))
            if not recu.get("success"):
                self.ecart("carte acceptée puis refusée", f, f"avoir {lignes} -> {recu}")
                return None
            rep = await self.lire(recu["invoice_id"])
        else:
            retour = await self.http("post", R, json={"contact_id": f.client, "document_type": "avoir", "currency": f.devise, "tva_applicable": not f.sans_tva,
                                                       "converted_from_id": f.id, "lines": lignes, "client_address": "3 rue du Four, Manosque"})
            if retour.status_code != 200:
                return self.refuse("avoir à l'écran", retour.text, str(lignes))
            rep = retour.json()
        a = self.ranger(rep, "avoir", attendu=attendu, origine=f.id)
        self.note(f"avoir {a.id[:8]} de {eur(a.ttc)} sur {f.id[:8]} {f.numero} ({eur(f.ttc)}, déjà {eur(deja)}) {'conversation' if conversation else 'écran'}")
        if self.h.random() < .8:
            await self.emettre(a)
        return a

    async def acompte(self):
        d = self.piece_au_hasard("devis", ("draft", "sent", "accepted"))
        if not d or any(p.solde_de == d.id for p in self.r.vivantes("facture")):
            return None
        pct = self.h.choice([30, 40, 50, 20, 33.33, 12.5])
        echeance, dit, choisie = self.echeance_dite()
        dite = f"Facture un acompte de {str(pct).replace('.', ',')} % sur le devis {d.numero}{dit}"
        prets, refus = await self.preparer_piece(dite, document_type="facture", acompte_sur=d.numero, pourcentage_acompte=pct, contact_id=d.client, **echeance)
        deja = sum(p.ttc for p in self.r.vivantes("facture") if p.acompte_sur == d.id and p.statut != "cancelled")
        self.note(f"acompte {pct} % sur le devis {d.id[:8]} {d.numero} ({eur(d.ttc)}, déjà {eur(deja)})")
        if refus:
            return self.refuse("acompte", refus, f"{dite} (déjà {eur(deja)} sur {eur(d.ttc)}) par taux {d.par_taux()}")
        recu = json.loads(await self.outil("create_invoice", **prets))
        if not recu.get("success"):
            self.ecart("carte acceptée puis refusée", d, f"{dite} -> {recu}")
            return None
        rep = await self.lire(recu["invoice_id"])
        p = self.ranger(rep, "facture", acompte_sur=d.id, choisie=choisie)
        self.verifier_l_echeance_dite(p, echeance)
        self.note(f"   né : acompte {p.id[:8]} de {eur(p.ttc)} pour le devis {d.id[:8]}")
        if p.ht != arr(Fraction(d.ht) * F(pct) / 100):
            self.ecart("montant de l'acompte", p, f"{pct} % de {eur(d.ht)} HT : {eur(p.ht)}")
        if self.h.random() < .8:
            await self.emettre(p)
        return p

    def net_des_acomptes(self, d):
        acomptes = [p for p in self.r.vivantes("facture") if p.acompte_sur == d.id and p.statut != "cancelled"]
        avoirs = [a for a in self.r.vivantes("avoir") if a.emise and a.origine in {p.id for p in acomptes}]
        r = {}
        for s, lot in ((1, acomptes), (-1, avoirs)):
            for p in lot:
                for t, (h, x) in p.par_taux().items():
                    a, b = r.get(t, (0, 0))
                    r[t] = (a + s * h, b + s * x)
        return acomptes, avoirs, r

    async def facturer_le_devis(self):
        d = self.piece_au_hasard("devis", ("draft", "sent", "accepted", "accepted"))
        if not d:
            return None
        acomptes, avoirs, net = self.net_des_acomptes(d)
        conversation = self.h.random() < .5
        echeance, dit, choisie = self.echeance_dite() if conversation else ({}, "", False)
        contexte = f"devis {d.id[:8]} {eur(d.ttc)} acomptes {[(eur(p.ttc), p.statut) for p in acomptes]} avoirs {[eur(a.ttc) for a in avoirs]}"
        self.note(f"facturer {contexte} {'conversation' if conversation else 'écran'}")
        if conversation:
            if acomptes:
                prets, refus = await self.preparer_piece(f"Facture le solde{dit}", document_type="facture", solde_devis=d.numero, contact_id=d.client, **echeance)
            else:
                rep = await self.lire(d.id)
                lignes = [{"description": x["description"], "quantity": x["quantity"], "unit_price_ht": x["unit_price_ht"], "tva_rate": x["tva_rate"]} for x in rep["lines"]]
                prets, refus = await self.preparer_piece(f"Convertis le devis{dit}", document_type="facture", devis_origine=d.numero, contact_id=d.client,
                                                         tva_applicable=not d.sans_tva, currency=d.devise, lines=lignes, **echeance)
            if refus:
                return self.refuse("facturer le devis par la conversation", refus, contexte)
            recu = json.loads(await self.outil("create_invoice", **prets))
            if not recu.get("success"):
                self.ecart("carte acceptée puis refusée", d, f"{contexte} -> {recu}")
                return None
            rep = await self.lire(recu["invoice_id"])
        else:
            vue = await self.lire(d.id)
            solde = vue.get("solde")
            if solde and solde.get("erreur"):
                return self.refuse("solde à l'écran", solde["erreur"], contexte)
            retour = await self.http("post", f"{R}/{d.id}/convert-to-invoice", json={"payment_terms": "30 jours", "payment_method": "Virement bancaire",
                                                                                     **({"solde_attendu": solde["empreinte"]} if solde else {})})
            if retour.status_code != 200:
                return self.refuse("facturer le devis à l'écran", retour.text, contexte)
            rep = retour.json()
        p = self.ranger(rep, "facture", solde_de=d.id, choisie=choisie)
        self.verifier_l_echeance_dite(p, echeance)
        d.statut = "converted"
        self.note(f"   née : facture {p.id[:8]} de {eur(p.ttc)} pour le devis {d.id[:8]}")
        voulu = {t: (h - net.get(t, (0, 0))[0], x - net.get(t, (0, 0))[1]) for t, (h, x) in d.par_taux().items()}
        rendu = p.par_taux()
        if {t: v for t, v in voulu.items() if v != (0, 0)} != {t: v for t, v in rendu.items() if v != (0, 0)}:
            self.ecart("solde du devis", p, f"{contexte} : attendu {voulu}, rendu {rendu}")
        return p

    async def annuler_le_brouillon(self):
        p = self.piece_au_hasard(self.h.choice(["facture", "avoir", "devis"]), ("draft",))
        if not p:
            return None
        if self.h.random() < .5:
            rep = await self.http("delete", f"{R}/{p.id}")
            self.note(f"supprimer le brouillon {p.genre} {p.id[:8]}")
            if rep.status_code != 200:
                return self.refuse("supprimer un brouillon", rep.text, p.genre)
            p.supprimee = True
        else:
            rep = await self.http("put", f"{R}/{p.id}", json={"status": "cancelled"})
            self.note(f"annuler le brouillon {p.genre} {p.id[:8]}")
            if rep.status_code != 200:
                return self.refuse("annuler un brouillon", rep.text, p.genre)
            p.statut = "cancelled"
        if p.solde_de:
            d = self.r.pieces[p.solde_de]
            vu = (await self.lire(d.id))["status"]
            self.note(f"   le devis {d.id[:8]} devient {vu}")
            d.statut = vu
        return p

    async def payer_un_brouillon(self):
        p = self.piece_au_hasard("facture", ("draft",))
        if not p:
            return None
        jour = horloge.aujourdhui()
        serie = (await self.http("get", f"{R}/billing/profile-status")).json()["numerotation"]
        rep = await self.http("patch", f"{R}/{p.id}/mark-paid", json={"payment_date": jour.isoformat(), "numero_attendu": serie["prochain"]})
        self.note(f"marquer payé le brouillon {p.id[:8]}")
        if rep.status_code != 200:
            return self.refuse("payer un brouillon", rep.text)
        self.r.emettre(p, jour)
        p.versements.append((jour, p.ttc))
        p.statut, p.paye_le = "paid", jour
        return p

    async def attendre(self):
        n = self.h.choice([1, 2, 3, 5, 9, 14])
        horloge.avancer(jours=n)
        self.note(f"{n} jours passent")
        return True

    # --- vérifications --------------------------------------------------------------------------------

    async def verifier(self):
        auj = horloge.aujourdhui()
        liste = []
        while True:
            page = (await self.http("get", R, params={"limit": 100, "skip": len(liste)})).json()
            liste += page
            if len(page) < 100:
                break
        vues = {x["id"]: x for x in liste}
        for p in self.r.pieces.values():
            v = vues.get(p.id)
            if p.supprimee:
                if v:
                    self.ecart("supprimée mais listée", p, p.id)
                continue
            if v is None:
                self.ecart("absente de la liste", p, p.id)
                continue
            try:
                vu = (v["status"], cents(v["subtotal_ht"]), cents(v["total_tax"]), cents(v["total_ttc"]), v["issue_date"][:10], v["due_date"][:10])
            except ValueError as erreur:
                self.ecart("décimales", p, str(erreur))
                continue
            du = (p.statut_vu(auj), p.ht, p.tva, p.ttc, p.emission.isoformat(), p.echeance.isoformat())
            if vu != du:
                self.ecart("liste", p, f"{p.genre} {p.id[:8]} {p.numero} : (statut, HT, TVA, TTC, émission, échéance) attendu {du}, vu {vu}")
            if p.emise and v["invoice_number"] != p.numero:
                self.ecart("numéro", p, f"attendu {p.numero}, vu {v['invoice_number']}")
            if not p.emise and p.genre != "devis" and v["invoice_number"].startswith("FACT"):
                self.ecart("numéro pris par un brouillon", p, v["invoice_number"])
            if p.genre == "facture" and p.emise:
                regle = (cents(v["reste_du"]), cents(v["montant_regle"]), [(x["date"], cents(x["montant"])) for x in v["versements"]], v["en_retard"])
                voulu = (p.reste, p.recu, [(j.isoformat(), c) for j, c in p.versements], p.reste > 0 and p.echeance < auj)
                if regle != voulu:
                    self.ecart("règlement", p, f"(reste, reçu, versements, retard) attendu {voulu}, vu {regle}")
            if p.paye_le and (v["payment_date"] or "")[:10] != p.paye_le.isoformat():
                self.ecart("date de paiement", p, f"attendu {p.paye_le}, vu {v['payment_date']}")
            for champ, voulu in (("purchase_order", p.commande), ("notes", p.notes), ("service_date", p.service.isoformat() if p.service else None)):
                if (v[champ] or None) != voulu and (v[champ] or "")[:10] != (voulu or ""):
                    self.ecart("mention", p, f"{champ} attendu {voulu!r}, vu {v[champ]!r}")
        self.numeros(vues)
        await self.verifier_encours(auj)
        await self.verifier_periode(auj)
        await self.verifier_accueil(auj)

    def numeros(self, vues):
        par_an = {}
        for v in vues.values():
            if v["invoice_number"].startswith("FACT-"):
                _, an, rang = v["invoice_number"].split("-")
                par_an.setdefault(int(an), []).append((int(rang), v))
        for an, lot in par_an.items():
            rangs = sorted(n for n, _ in lot)
            debut = self.r.debuts.get(an, 1)
            if rangs != list(range(debut, debut + len(rangs))):
                self.ecart("numérotation", None, f"{an} : {rangs}")
            dates = [v["issue_date"][:10] for _, v in sorted(lot, key=lambda x: x[0])]
            if dates != sorted(dates) or any(d[:4] != str(an) for d in dates):
                self.ecart("ordre des dates", None, f"{an} : {dates}")

    async def verifier_encours(self, auj):
        brut = await self.outil("invoice_totals")
        try:
            vu = json.loads(brut)
        except ValueError:
            return self.ecart("encours illisible", None, brut)
        du = self.r.encours()
        positif = {d: c for d, c in du.items() if c > 0}
        if {d: cents(m) for d, m in vu["encours_par_devise"].items()} != positif:
            self.ecart("encours", None, f"attendu {positif}, vu {vu['encours_par_devise']}")
        if {d: cents(m) for d, m in vu["du_au_client_par_devise"].items()} != {d: -c for d, c in du.items() if c < 0}:
            self.ecart("dû au client", None, f"attendu {du}, vu {vu['du_au_client_par_devise']}")
        retard = {}
        for p in self.r.vivantes("facture", ("sent", "partial")):
            if p.echeance < auj and p.reste:
                retard[p.devise] = retard.get(p.devise, 0) + p.reste
        if {d: cents(m) for d, m in vu["retard_par_devise"].items()} != retard:
            self.ecart("retard", None, f"attendu {retard}, vu {vu['retard_par_devise']}")
        return None

    async def verifier_periode(self, auj):
        debut, fin = trimestre(auj if self.h.random() < .6 else auj - timedelta(days=80))
        texte = plat(await self.outil("search_invoices", document_type="facture", du=debut.isoformat(), au=fin.isoformat()))
        n, ht, tva, ttc, taux = self.r.facture_net(debut, fin)
        trouve = re.search(r"Facturé net [^:]*: (-?[\d.]+) EUR TTC \((-?[\d.]+) HT, TVA (-?[\d.]+)\)\. TVA par taux : (.*?)\.(?= |$)", texte)
        if trouve:
            vu = tuple(cents(x) for x in trouve.groups()[:3])
            if vu != (ttc, ht, tva):
                self.ecart("TVA du trimestre", None, f"{debut}..{fin} : (TTC, HT, TVA) attendu {(ttc, ht, tva)}, vu {vu}")
            lus = {F(t.replace(",", ".")): (cents(b), cents(x)) for t, x, b in re.findall(r"([\d,]+) % : (-?[\d.]+) sur (-?[\d.]+) HT", trouve[4])}
            if {t: v for t, v in lus.items() if v != (0, 0)} != {t: v for t, v in taux.items() if v != (0, 0)}:
                self.ecart("TVA du trimestre par taux", None, f"{debut}..{fin} : attendu {taux}, vu {lus}")
            self.faits["trimestre comparé"] += 1
        elif n >= 2 and any(p.genre == "facture" and p.emise and p.devise == "EUR" and debut <= p.emission <= fin for p in self.r.vivantes()):
            self.ecart("trimestre sans total", None, f"{n} pièces émises, {texte[:300]}")
        # L'encaissé de la même période.
        texte = plat(await self.outil("search_invoices", document_type="facture", du=debut.isoformat(), au=fin.isoformat(), date_de="paiement"))
        voulu = self.r.encaisse(debut, fin)
        vus = re.findall(r"Encaissé net : (-?[\d.]+) EUR", texte) or re.findall(r"Encaissé net [^:]*: (-?[\d.]+) EUR TTC", texte)
        if vus and cents(vus[0]) != voulu:
            self.ecart("encaissé de la période", None, f"{debut}..{fin} : attendu {eur(voulu)}, vu {vus[0]} dans {texte[:200]}")
        if vus:
            self.faits["encaissé comparé"] += 1
            for morceau in re.findall(r"(?:Encaissé net : -?[\d.]+ EUR\. TVA comprise dans ces sommes, par taux|EUR TTC \([^)]*\)\. TVA par taux) : (.*?)\.(?= |$)", texte)[:1]:
                lues = {F(t.replace(",", ".")): cents(x) for t, x, _ in re.findall(r"([\d,]+) % : (-?[\d.]+) sur (-?[\d.]+) HT", morceau)}
                voulues = tva_encaissee(self.r, debut, fin)
                if any(abs(lues.get(t, 0) - voulues.get(t, 0)) > 1 for t in {*lues, *voulues}):
                    self.ecart("TVA encaissée", None, f"{debut}..{fin} : attendu {voulues}, vu {lues}")
                self.faits["TVA encaissée comparée"] += 1

    async def verifier_accueil(self, auj):
        rep = (await self.http("get", "/api/dashboard/today")).json()
        vus = {x["invoice_number"]: cents(x["total_ttc"]) for x in rep["overdue_invoices"]}
        dus = {p.numero: p.reste for p in self.r.vivantes("facture", ("sent", "partial")) if p.echeance < auj and p.reste}
        if vus != dus:
            self.ecart("accueil", None, f"en retard attendu {dus}, vu {vus}")
        semaine = (await self.http("get", "/api/dashboard/semaine")).json()
        debut = auj.replace(day=1)
        fin = (debut + timedelta(days=32)).replace(day=1) - timedelta(days=1)
        recu = sum(c for p in self.r.vivantes("facture") if p.devise == "EUR" and p.emise for j, c in p.versements if debut <= j <= fin)
        if cents(semaine["encaisse_du_mois"].get("EUR", 0)) != recu:
            self.ecart("encaissé du mois à l'accueil", None, f"attendu {eur(recu)}, vu {semaine['encaisse_du_mois']}")

    async def verifier_pdf(self, p):
        """Le papier dit le même total, la même TVA par taux, le même numéro et le même reste que le registre."""
        from pypdf import PdfReader

        rep = await self.http("get", f"{R}/{p.id}/pdf")
        if rep.status_code != 200:
            return self.refuse("pdf", rep.text, f"{p.genre} {p.statut}")
        texte = plat(" ".join(page.extract_text() for page in PdfReader(rep.json()["pdf_path"]).pages))
        self.faits["pdf lu"] += 1
        voulus = {"total TTC": fr(p.ttc, p.devise)}
        if not p.sans_tva:
            voulus |= {"total HT": fr(p.ht, p.devise), "TVA": fr(p.tva, p.devise)}
            for t, (_, x) in p.par_taux().items():
                voulus[f"TVA à {float(t)} %"] = fr(x, p.devise)
        if p.emise:
            voulus["numéro"] = p.numero
            voulus["date d'émission"] = f"{p.emission:%d/%m/%Y}"
        if p.genre != "avoir":
            voulus["échéance"] = f"{p.echeance:%d/%m/%Y}"
        if p.statut == "partial" or (p.genre == "facture" and p.emise and p.avoirs):
            trop = p.recu + p.avoirs - p.ttc
            voulus |= {"reçu": fr(p.recu, p.devise), "reste": f"Trop réglé {fr(trop, p.devise)}" if trop > 0 else f"Reste dû {fr(p.reste, p.devise)}"}
        if p.genre == "facture" and p.emise and p.avoirs:
            voulus["avoir déduit"] = f"Avoir déduit -{fr(p.avoirs, p.devise)}"
        if p.commande:
            voulus["commande"] = p.commande
        if p.notes and p.genre != "avoir":
            voulus["notes"] = p.notes
        for nom, valeur in voulus.items():
            if valeur not in texte:
                self.ecart(f"pdf sans {nom.split(' à ')[0]}", p, f"{p.genre} {p.numero} {p.statut} : « {valeur} » ({nom}) absent de {texte[:900]}")
        return None

    # --- déroulé ---------------------------------------------------------------------------------------

    ACTIONS = (("creer", 8), ("corriger_a_l_ecran", 3), ("corriger_par_carte", 6), ("emettre", 7), ("statut_du_devis", 3), ("payer", 9), ("rembourser", 2), ("retirer_un_versement", 2),
               ("avoir", 4), ("acompte", 4), ("facturer_le_devis", 4), ("annuler_le_brouillon", 2), ("payer_un_brouillon", 1), ("attendre", 6))

    async def derouler(self, pas):
        noms, poids = zip(*self.ACTIONS, strict=True)
        for _ in range(pas):
            action = self.h.choices(noms, poids)[0]
            try:
                fait = await getattr(self, action)()
            except Exception:  # noqa: BLE001
                self.ecart("exception " + action, None, traceback.format_exc()[-900:])
                fait = None
            if fait:
                self.faits[action] += 1
                await self.verifier()
                if isinstance(fait, Piece) and not fait.supprimee and self.h.random() < .22:
                    await self.verifier_pdf(fait)
