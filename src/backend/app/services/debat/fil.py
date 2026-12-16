"""Une décision par débat. Seuls les événements validés en base deviennent visibles."""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Any

from app.models.database import get_session_context
from app.models.entities import BoardDecisionDB
from app.services.consentements import clore_accord_debat
from pydantic import Field, field_validator
from sqlalchemy.exc import OperationalError, SQLAlchemyError
from sqlmodel import col, select

from ...models.board import (
    ADVISOR_CONFIG,
    AdvisorRole,
    BoardDecision,
    BoardDecisionResponse,
    BoardRequest,
    BoardSynthesis,
)
from .regles import destinataire

Evenement = dict[str, Any]
SYNTHESE_INDISPONIBLE = "Je n’ai pas pu produire la synthèse."
ETAPES = {
    "table": "Tour de table",
    "relance-1": "Relance 1",
    "relance-2": "Relance 2",
    "synthese": "Synthèse",
}
FINS = {
    "termine": "terminé",
    "arret": "arrêté",
    "interrompu": "interrompu",
    "plafond": "arrêté par le contrôle des plafonds",
    "erreur": "erreur",
}


class ResumeDebat(BoardDecisionResponse):
    debat: bool
    raison: str | None


class DecisionAvecFil(BoardDecision):
    """Le détail décode le fil. La liste ne montre que la raison de fin."""

    fil_debat: str | None = Field(default=None, exclude=True)

    @field_validator("created_at")
    @classmethod
    def date_de_creation_utc(cls, instant: datetime) -> datetime:
        # Les décisions sont créées en UTC. SQLite perd le fuseau à la relecture.
        if instant.tzinfo is None:
            return instant.replace(tzinfo=UTC)
        return instant.astimezone(UTC)


def _evenement(seq: int, type_: str, **champs: Any) -> Evenement:
    return {"seq": seq, "t": datetime.now(UTC).isoformat(), "type": type_, **champs}


def _synthese(ligne: BoardDecisionDB, synthese: BoardSynthesis) -> None:
    ligne.synthesis = synthese.model_dump_json()
    ligne.recommendation = synthese.recommendation
    ligne.confidence = synthese.confidence


def _sans_synthese(ligne: BoardDecisionDB, texte: str) -> None:
    _synthese(ligne, BoardSynthesis(recommendation=texte, confidence="low"))


def _appliquer(
    ligne: BoardDecisionDB, fil: list[Evenement], ev: Evenement, motif_plafond: str | None = None
) -> None:
    """Mettre à jour le détail historique dans la même transaction que le fil."""
    ligne.fil_debat = json.dumps([*fil, ev], ensure_ascii=False)
    if ev["type"] == "fin" and not any(e.get("synthese") for e in fil):
        # Le contrôle peut échouer à la lecture des dépenses, avant même
        # de savoir si le plafond est atteint. Conserver la phrase de Thérèse.
        _sans_synthese(ligne, motif_plafond or f"Débat {FINS[ev['raison']]}.")
    if ev["type"] != "parole":
        return
    if "synthese" in ev:
        _synthese(ligne, BoardSynthesis.model_validate(ev["synthese"]))
    elif ev["tour"] == "table":
        role = AdvisorRole(ev["agent"])
        place = next(p for p in fil[0]["participants"] if p["id"] == role.value)
        opinions = json.loads(ligne.opinions)
        opinions.append(
            dict(
                role=role.value,
                name=place["personnage"],
                emoji=ADVISOR_CONFIG[role]["emoji"],
                content=ev["texte"],
                generated_at=ev["t"],
                provider=place["fournisseur"],
                model=place["modele"],
                **ev.get("usage", {}),
            )
        )
        ligne.opinions = json.dumps(opinions, ensure_ascii=False)


class Fil:
    """Un seul écrivain à la fois, plusieurs abonnés indépendants du producteur."""

    def __init__(self, identifiant: str, ouverture: Evenement) -> None:
        self.id = identifiant
        self.evenements = [ouverture]
        self._changement = asyncio.Condition()
        self._diffusion_interrompue = False
        self._interventions_closes = False

    def fermer_parole(self) -> None:
        """Le fil continue de diffuser les derniers coûts et la raison de fin."""
        self._interventions_closes = True

    @classmethod
    async def ouvrir(cls, identifiant: str, demande: BoardRequest, carte: dict[str, Any]) -> "Fil":
        ouverture = _evenement(
            1,
            "ouverture",
            debat_id=identifiant,
            sujet=demande.question,
            mode=demande.mode.value,
            **carte,
        )
        ligne = BoardDecisionDB(
            id=identifiant,
            question=demande.question,
            context=demande.context,
            opinions="[]",
            mode=demande.mode.value,
            fil_debat=json.dumps([ouverture], ensure_ascii=False),
        )
        _sans_synthese(ligne, "Débat en cours.")
        async with get_session_context() as session:
            session.add(ligne)
        return cls(identifiant, ouverture)

    @property
    def ferme(self) -> bool:
        return self._diffusion_interrompue or bool(self.evenements[-1]["type"] == "fin")

    async def clore(self, raison: str, motif_plafond: str | None = None) -> bool:
        """Réessayer uniquement la clôture, sans rappeler les modèles."""
        for _ in range(2):
            try:
                await self.ajouter("fin", raison=raison, motif_plafond=motif_plafond)
                return True
            except OperationalError:
                # La transaction a échoué. Le numéro en mémoire n’a pas avancé.
                continue
            except (SQLAlchemyError, OSError, ValueError):
                break
        # Aucun abonné ne doit attendre un événement qui ne viendra plus.
        # Le redémarrage clora le fil conservé en base, sans fin inventée ici.
        async with self._changement:
            self._diffusion_interrompue = True
            self._changement.notify_all()
        return False

    async def ajouter(
        self,
        type_: str,
        *,
        sources: list[dict[str, str]] | None = None,
        usage_synthese: dict[str, Any] | None = None,
        motif_plafond: str | None = None,
        **champs: Any,
    ) -> Evenement:
        async def enregistrer() -> Evenement:
            async with self._changement:
                if self.ferme:
                    raise ValueError("Le débat est clos.")
                # Une intervention peut avoir attendu ce verrou pendant
                # l’arrêt du débat ou le départ de la synthèse.
                if type_ == "intervention" and self._interventions_closes:
                    raise ValueError("La prise de parole est terminée.")
                ev = _evenement(len(self.evenements) + 1, type_, **champs)
                async with get_session_context() as session:
                    ligne = await session.get(BoardDecisionDB, self.id)
                    if ligne is None:
                        raise ValueError("Débat introuvable.")
                    _appliquer(ligne, self.evenements, ev, motif_plafond)
                    if sources is not None:
                        ligne.web_sources = json.dumps(sources, ensure_ascii=False)
                    if usage_synthese is not None:
                        ligne.synthesis_usage = json.dumps(usage_synthese, ensure_ascii=False)
                if type_ == "reflexion" and ev.get("tour") == "synthese":
                    self.fermer_parole()
                self.evenements.append(ev)
                self._changement.notify_all()

                return ev

        # Même en attente du verrou, le coût d’un appel déjà parti doit
        # précéder la fin du débat. Attendre la validation avant de propager l’arrêt.
        ecriture = asyncio.create_task(enregistrer())
        try:
            return await asyncio.shield(ecriture)
        except asyncio.CancelledError:
            await ecriture
            raise

    async def attendre_suite(self, apres: int) -> None:
        """Attendre une publication ou la clôture sans avancer le curseur du lecteur."""
        async with self._changement:
            await self._changement.wait_for(lambda: len(self.evenements) > apres or self.ferme)

    async def suivre(self, apres: int) -> AsyncIterator[Evenement]:
        while True:
            await self.attendre_suite(apres)
            suite = self.evenements[apres:]
            fini = self.ferme
            for ev in suite:
                yield ev
                apres = ev["seq"]
            if fini:
                return


def lire_fil(brut: str | None) -> list[Evenement]:
    """Isoler un fil illisible sans écraser sa valeur ni bloquer les autres décisions."""
    if not brut:
        return []
    try:
        fil = json.loads(brut)
    except (ValueError, RecursionError):
        return []
    if not isinstance(fil, list) or not fil:
        return []
    for seq, ev in enumerate(fil, 1):
        if not isinstance(ev, dict) or ev.get("seq") != seq or not isinstance(ev.get("type"), str):
            return []
        if ev["type"] == "fin" and (seq != len(fil) or ev.get("raison") not in tuple(FINS)):
            return []
    if fil[0]["type"] != "ouverture" or not isinstance(fil[0].get("participants"), list):
        return []
    return fil


async def clore_interrompus() -> None:
    """Au démarrage du moteur, avant d’accepter un nouveau lancement."""
    interrompus = []
    async with get_session_context() as session:
        requete = select(BoardDecisionDB).where(col(BoardDecisionDB.fil_debat).is_not(None))
        for ligne in (await session.execute(requete)).scalars():
            fil = lire_fil(ligne.fil_debat)
            if fil and fil[-1]["type"] != "fin":
                _appliquer(ligne, fil, _evenement(len(fil) + 1, "fin", raison="interrompu"))
                interrompus.append(ligne.id)
    for identifiant in interrompus:
        clore_accord_debat(identifiant)


def _brut(texte: str) -> str:
    """Garder les titres et les blocs de code collés dans le texte de la réplique."""
    texte = texte.replace("\r\n", "\n").replace("\r", "\n")
    texte = texte.replace("\\", "\\\\")
    # Un lecteur Markdown interpréterait les signes de « + 150 » et « - 400 » comme des puces.
    texte = re.sub(r"(?m)^([ \t]*)([+-])(?=[ \t]+\d)", r"\1\\\2", texte)
    return (
        texte.replace("`", "\\`")
        .replace("*", "\\*")
        .replace("~", "\\~")
        .replace("#", "\\#")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("[", "\\[")
        .replace("\n", "\n> ")
    )


def _montant(valeur: float | None) -> str:
    if valeur is None:
        return "tarif inconnu"
    return f"{valeur:.6f}".rstrip("0").rstrip(".").replace(".", ",") + " $"


def _synthese_disponible(ev: Evenement) -> bool:
    if "synthese_disponible" in ev:
        return ev["synthese_disponible"] is True
    # Les premiers fils du débat ne distinguaient le secours que par son texte.
    texte = ev["texte"]
    return texte != SYNTHESE_INDISPONIBLE and not texte.startswith(
        SYNTHESE_INDISPONIBLE + " Avis manqués : "
    )


def markdown(ligne: BoardDecisionDB) -> str:
    fil = lire_fil(ligne.fil_debat)
    if not fil:
        raise ValueError("Cette décision n’a pas de fil de débat.")
    local = ligne.mode == "sovereign"
    mode = "Local" if local else "Cloud"
    places = fil[0]["participants"]
    # Dans un débat Cloud, Thérèse peut animer sur l’Ollama du poste.
    locaux = {p["id"] for p in places if p["fournisseur"] == "ollama"}
    noms = {p["id"]: p["personnage"] for p in places}
    noms.update(vous="Vous", therese="Thérèse")
    modeles = {p["id"]: _brut(p["modele"]) for p in places}
    lignes = [
        "# Débat",
        f"{fil[0]['t']} · {mode}",
        "## Question",
        _brut(ligne.question),
        "## Contexte",
        _brut(ligne.context or "Aucun contexte ajouté."),
        "## Places",
    ]
    for p in places:
        lignes.append(f"- {p['personnage']} · {_brut(p['fournisseur'])} · {modeles[p['id']]}")
    lignes.append("## Fil du débat")
    total: float | None = None
    inconnu = any(not p.get("tarif_connu", True) for p in places)
    fin = "en cours"
    for ev in fil:
        type_ = ev["type"]
        agent = ev.get("agent", "")
        nom = noms.get(agent, "")
        if agent in modeles:
            nom += f" ({modeles[agent]})"
        etape = ETAPES.get(ev.get("tour", ""), "Intervention")
        if type_ in ("parole", "animation", "intervention", "erreur"):
            if ev.get("repond_a"):
                nom += ", en réponse " + destinataire(noms[ev["repond_a"]])
            if type_ == "erreur":
                nom += " · Incident"
            lignes.extend([f"### {etape} · {nom}", _brut(ev.get("texte") or ev.get("message", ""))])
            if "synthese" in ev and _synthese_disponible(ev):
                synthese = ev["synthese"]
                if synthese["recommendation"] != ev["texte"]:
                    lignes.extend(["#### Recommandation", _brut(synthese["recommendation"])])
                for titre, champ in (
                    ("Accords", "consensus_points"),
                    ("Désaccords", "divergence_points"),
                    ("Prochaines étapes", "next_steps"),
                ):
                    if synthese[champ]:
                        lignes.extend(
                            [f"#### {titre}", *["- " + _brut(x) for x in synthese[champ]]]
                        )
                lignes.append(
                    "Confiance "
                    + {"low": "faible", "medium": "moyenne", "high": "forte"}[
                        synthese["confidence"]
                    ]
                )
        elif type_ == "cout" and not local:
            total = ev["total_usd"]
            inconnu |= not ev["tarif_connu"] or ev["cout_usd"] is None
            cout_appel = "local, sans coût" if agent in locaux else _montant(ev["cout_usd"])
            lignes.append(f"{etape} · {nom} · {cout_appel}")
        elif type_ == "fin":
            fin = FINS[ev["raison"]]
    if local:
        cout = "Local, sans coût"
    elif total is None:
        # Une interruption peut précéder le premier relevé, même après envoi.
        cout = "Aucun coût enregistré" + (" · tarif inconnu" if inconnu else "")
    elif inconnu:
        cout = (_montant(total) + " et " if total else "") + "tarif inconnu"
    else:
        cout = _montant(total)
    lignes.extend(["## Coût", cout, f"## Débat {fin}"])
    return "\n\n".join(lignes) + "\n"
