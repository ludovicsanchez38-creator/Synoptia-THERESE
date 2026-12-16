"""Le débat vit dans un traitement durable. Le flux HTTP ne possède aucune tâche."""

import asyncio
from dataclasses import dataclass
from uuid import uuid4

from app.models.processing import EtatTache
from app.services import consentements, traitements
from app.services.task_registry import AnnulationCooperative
from sqlalchemy.exc import SQLAlchemyError

from .appels import Plafond
from .carte import Table
from .deroule import Debat
from .fil import Fil


@dataclass
class EnCours:
    debat: Debat
    suivi: traitements.TraitementHandle
    production: asyncio.Task[None] | None = None
    supervision: asyncio.Task[None] | None = None
    arrete: bool = False

    def arreter(self) -> None:
        if not self.arrete and self.production is not None and not self.production.done():
            # Une erreur de fermeture du transport peut masquer CancelledError.
            # Interdire tout nouvel envoi même dans ce cas, pour toute la table.
            self.debat.appels.annulation_demandee = True
            self.production.cancel()
        self.arrete = True
        self.debat.fil.fermer_parole()

    async def conduire(self) -> None:
        raison, etat = "erreur", EtatTache.FAILED
        motif_plafond = None
        try:
            if self.arrete:
                raise asyncio.CancelledError
            self.production = asyncio.create_task(self.debat.conduire())
            try:
                await self.production
            finally:
                # Ne plus confirmer de message pendant l’annonce de fin
                # ni pendant la clôture du journal des accords.
                self.debat.fil.fermer_parole()
            raison, etat = "termine", EtatTache.DONE
        except asyncio.CancelledError:
            raison, etat = "arret", EtatTache.CANCELLED
            await self.debat.animer("Le débat est arrêté.")
        except Plafond as limite:
            raison = "plafond"
            motif_plafond = str(limite)
            await self.debat.animer(motif_plafond)
        except consentements.AccordEnvoiRequis:
            await self.debat.animer(
                "L’accord pour ce débat n’est plus valide. Les envois sont arrêtés."
            )
        except Exception:
            # Aucun message technique du fournisseur ne doit entrer dans le fil.
            await self.debat.animer("Je n’ai pas pu terminer le débat.")
        finally:
            try:
                # Le suivi de l’arrêt peut encore tenir le verrou SQLite.
                # Sa validation doit pouvoir avancer sur la boucle asynchrone.
                if not self.debat.table.local and not await asyncio.to_thread(
                    consentements.clore_accord_debat, self.debat.fil.id
                ):
                    try:
                        await self.debat.animer(
                            "L’accord a pris fin. Je n’ai pas pu enregistrer sa clôture dans le journal."
                        )
                    except (SQLAlchemyError, OSError):
                        # La même panne peut toucher le fil et le journal.
                        # Il faut encore clore la diffusion et libérer la table.
                        if raison == "termine":
                            raison, etat = "erreur", EtatTache.FAILED
                if not await self.debat.fil.clore(raison, motif_plafond):
                    etat = EtatTache.FAILED
            finally:
                # Dès que la fin est visible, un nouveau clic doit pouvoir aboutir.
                # La mise à jour du suivi ne fait plus appel aux modèles.
                liberer(self.debat.fil.id)
                await self.suivi.terminer(etat)


# Le moteur local n’a qu’une boucle. Réservation sans await avant toute
# préparation asynchrone, y compris pour Avis rapide.
_reservation: str | None = None
_actif: EnCours | None = None


def reserver(identifiant: str) -> bool:
    global _reservation
    if _reservation is not None:
        return False
    _reservation = identifiant
    return True


def liberer(identifiant: str) -> None:
    global _reservation, _actif
    if _reservation == identifiant:
        _reservation = None
        _actif = None


def retrouver(identifiant: str) -> EnCours | None:
    return _actif if _reservation == identifiant else None


async def lancer(table: Table) -> str | None:
    global _actif
    identifiant = str(uuid4())
    if not reserver(identifiant):
        return None
    suivi = None
    fil = None
    try:
        suivi = await traitements.creer_traitement(
            type="board", label=table.demande.question[:80], entity_id=identifiant
        )
        await suivi.demarrer()
        fil = await Fil.ouvrir(identifiant, table.demande, table.ouverture)
        if not table.local:
            consentements.ouvrir_accord_debat(identifiant)
        actif = EnCours(Debat(table, fil), suivi)
        await suivi.lier_adaptateur(AnnulationCooperative(actif.arreter))
        _actif = actif
        actif.supervision = asyncio.create_task(actif.conduire())
        return identifiant
    except BaseException:
        liberer(identifiant)
        if not table.local:
            consentements.clore_accord_debat(identifiant)
        if fil is not None:
            await fil.clore("erreur")
        if suivi is not None:
            await suivi.terminer(EtatTache.FAILED)
        raise
