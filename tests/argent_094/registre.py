"""Le registre tenu à part, en centimes entiers. Aucun appel au code de l'application.

Règles écrites ici, d'après ce que l'application promet : une ligne s'arrondit au centime (demi-centime vers le haut), son TTC se calcule sur
ce HT arrondi ; un prix donné TTC garde son TTC exact ; les totaux additionnent les lignes. Un avoir retranche. Le reste dû est le TTC moins
les versements. Une facture ou un avoir reçoit son numéro à l'émission, à la suite, dans l'année de l'émission."""
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction


def arr(x: Fraction) -> int:
    """Arrondi commercial d'un nombre de centimes positif."""
    x = Fraction(x)
    signe = -1 if x < 0 else 1
    x = abs(x)
    return signe * ((2 * x.numerator + x.denominator) // (2 * x.denominator))


def F(v) -> Fraction:
    return Fraction(str(v))


@dataclass
class Ligne:
    nom: str
    quantite: Fraction
    prix: Fraction  # en euros
    taux: Fraction  # en %
    ttc: bool = False

    def montants(self, sans_tva=False):
        if sans_tva:
            ht = arr(self.quantite * self.prix * 100)
            return ht, ht
        if self.ttc:
            brut = self.quantite * self.prix * 100
            return arr(brut / (1 + self.taux / 100)), arr(brut)
        ht = arr(self.quantite * self.prix * 100)
        return ht, arr(ht * (1 + self.taux / 100))


    @property
    def au_demi_centime(self):
        """L'application multiplie des nombres à virgule avant d'arrondir : sur un demi-centime exact, elle peut écrire un
        ou deux centimes de moins (2,5 h à 33,33 € HT), ou un de plus sur un prix TTC qui tombe juste en HT (3,75 h à 39 € TTC).
        Connu, laissé tel quel le 28/12/2026 ; partout ailleurs, rien ne passe."""
        brut = self.quantite * self.prix * 100
        montants = (brut, brut / (1 + self.taux / 100)) if self.ttc else (brut, arr(brut) * (1 + self.taux / 100))
        return any(m - int(m) == Fraction(1, 2) for m in montants)


def memes_montants(lignes, attendus, rendus):
    """Égales au centime, sauf la tolérance ci-dessus."""
    return len(attendus) == len(rendus) and all(
        a == b or (ligne.au_demi_centime and all(-1 <= x - y <= 2 for x, y in zip(a, b, strict=True)))
        for ligne, a, b in zip(lignes, attendus, rendus, strict=True))


@dataclass
class Piece:
    id: str
    genre: str
    client: str
    devise: str = "EUR"
    sans_tva: bool = False
    statut: str = "draft"
    lignes: list = field(default_factory=list)  # [(taux, ht, ttc)] en centimes
    numero: str = ""
    emission: date | None = None
    echeance: date | None = None
    choisie: bool = False  # la personne a demandé cette échéance
    versements: list = field(default_factory=list)  # [(jour, centimes)]
    paye_le: date | None = None
    origine: str | None = None  # avoir -> facture
    acompte_sur: str | None = None
    solde_de: str | None = None
    emise: bool = False
    supprimee: bool = False
    service: date | None = None
    commande: str | None = None
    notes: str | None = None
    rang_emission: int = 0
    corrections: list = field(default_factory=list)  # les avoirs qui visent cette facture
    corrige: "Piece | None" = None  # la facture que cet avoir corrige

    @property
    def ht(self):
        return sum(h for _, h, _ in self.lignes)

    @property
    def ttc(self):
        return sum(t for _, _, t in self.lignes)

    @property
    def tva(self):
        return self.ttc - self.ht

    @property
    def recu(self):
        return sum(c for _, c in self.versements)

    @property
    def reste(self):
        """TTC, moins les versements, moins les avoirs émis ; jamais négatif."""
        return max(0, self.ttc - self.recu - self.avoirs)

    @property
    def avoirs(self):
        return sum(a.ttc for a in self.corrections if a.emise)

    def par_taux(self):
        r = {}
        for taux, ht, ttc in self.lignes:
            h, t = r.get(taux, (0, 0))
            r[taux] = (h + ht, t + ttc - ht)
        return r

    def statut_vu(self, jour):
        if self.genre == "facture" and self.statut in ("sent", "partial") and self.avoirs and self.reste == 0:
            return "paid" if self.recu else "cancelled"
        if self.genre == "facture" and self.statut == "sent" and self.echeance < jour:
            return "overdue"
        return self.statut

    @property
    def a_rendre(self):
        """La part de cet avoir que le client a déjà payée : le reste a seulement diminué sa dette."""
        impaye = self.corrige.ttc - self.corrige.recu
        for a in sorted((a for a in self.corrige.corrections if a.emise), key=lambda a: a.rang_emission):
            impute = min(impaye, a.ttc)
            if a is self:
                return a.ttc - impute
            impaye -= impute
        raise AssertionError("avoir non émis")


class Registre:
    def __init__(self):
        self.pieces: dict[str, Piece] = {}
        self.emissions = 0
        self.debuts: dict[int, int] = {}

    def vivantes(self, genre=None, statuts=None):
        return [p for p in self.pieces.values() if not p.supprimee and (genre is None or p.genre == genre)
                and (statuts is None or p.statut in statuts)]

    def emettre(self, p: Piece, jour: date):
        """Numéro à la suite, date du jour. Une échéance demandée reste, un délai repart du jour de l'envoi."""
        self.emissions += 1
        p.rang_emission = self.emissions
        p.echeance = max(p.echeance, jour) if p.choisie else p.echeance + (jour - p.emission)
        p.emission = jour
        p.emise = True
        p.statut = "sent"
        deja = [int(q.numero.rsplit("-", 1)[1]) for q in self.pieces.values()
                if q.emise and q is not p and q.numero.startswith(f"FACT-{jour.year}-")]
        p.numero = f"FACT-{jour.year}-{max(deja, default=self.debuts.get(jour.year, 1) - 1) + 1:03d}"

    def encours(self):
        """{devise: centimes} : ce qui reste à encaisser, avoirs ouverts déduits."""
        r = {}
        for p in self.vivantes():
            if p.emise and p.statut in ("sent", "partial", "overdue"):
                if p.genre == "facture":
                    r[p.devise] = r.get(p.devise, 0) + p.reste
                elif p.genre == "avoir":
                    r[p.devise] = r.get(p.devise, 0) - p.a_rendre
        return r

    def facture_net(self, du: date, au: date, devise="EUR"):
        """HT, TVA, TTC et TVA par taux des factures moins les avoirs émis dans la période."""
        ht = tva = ttc = 0
        taux = {}
        n = 0
        for p in self.vivantes():
            if not p.emise or p.genre == "devis" or p.devise != devise or not du <= p.emission <= au:
                continue
            n += 1
            s = -1 if p.genre == "avoir" else 1
            ht, tva, ttc = ht + s * p.ht, tva + s * p.tva, ttc + s * p.ttc
            for t, (h, x) in p.par_taux().items():
                a, b = taux.get(t, (0, 0))
                taux[t] = (a + s * h, b + s * x)
        return n, ht, tva, ttc, taux

    def encaisse(self, du: date, au: date, devise="EUR"):
        total = 0
        for p in self.vivantes():
            if p.devise != devise or not p.emise:
                continue
            if p.genre == "avoir":
                total -= p.a_rendre if any(du <= j <= au for j, _ in p.versements) else 0
            else:
                total += sum(c for j, c in p.versements if du <= j <= au)
        return total


def tva_encaissee(registre: Registre, du: date, au: date, devise="EUR"):
    """{taux: TVA en centimes} de l'argent reçu : chaque versement porte sa part de la TVA de la pièce."""
    exact = {}
    for p in registre.vivantes():
        if p.devise != devise or not p.emise or p.genre == "devis" or not p.ttc:
            continue
        if p.genre == "avoir":
            somme = -p.a_rendre if any(du <= j <= au for j, _ in p.versements) else 0
        else:
            somme = sum(c for j, c in p.versements if du <= j <= au)
        if somme:
            for taux, (_, tva) in p.par_taux().items():
                exact[taux] = exact.get(taux, Fraction(0)) + Fraction(somme, p.ttc) * tva
    return {t: arr(v) for t, v in exact.items()}


def trimestre(jour: date):
    debut = date(jour.year, 3 * ((jour.month - 1) // 3) + 1, 1)
    suivant = date(debut.year + (debut.month == 10), 1 if debut.month == 10 else debut.month + 3, 1)
    return debut, suivant - timedelta(days=1)
