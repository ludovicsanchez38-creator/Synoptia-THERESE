"""Lire un document long jusqu'au bout (plan 0.91, point 17 duodecies bis).

Campagne du 06/12 (Bernard, consultant RH, Mistral Large) : l'accord
d'entreprise d'un client, 33 pages et 85 618 caractères, n'était lu que sur
ses 15 000 premiers caractères (8 pages) ; `read_file` s'arrêtait à 10 000
sans moyen de lire la suite. L'annexe des primes (page 31) et l'exception de
Valence (page 32) restaient hors d'atteinte, et une réponse fausse en
découlait.

La solution retenue est la plus simple qui tienne avec un modèle de 128 000
jetons :

1. la part d'un document se calcule sur la fenêtre du modèle (catalogue
   `modeles_catalogue`), plus sur une constante. À 128 000 jetons, environ
   cinquante pages entrent d'un coup : l'accord de 33 pages part entier ;
2. au-delà, la coupe tombe entre deux pages, l'utilisateur lit « J'ai lu les
   pages 1 à N sur T », et le modèle sait reprendre à la page N+1 avec
   `read_file` (paramètre `page`, ou `debut` pour un document sans pages) ;
3. un modèle local garde les bornes historiques de la 0.90 : sa fenêtre
   réelle est souvent de 8 192 jetons, quoi qu'annonce sa configuration.

Un plafond absolu borne le coût : même un modèle d'un million de jetons lit
un très long document par parties plutôt que de tout renvoyer à chaque tour.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

#: Bornes historiques (0.90), gardées pour un modèle local et sans configuration.
BUDGET_LOCAL_DOCUMENT = 15_000
BUDGET_LOCAL_BLOC = 40_000
PARTIE_LOCALE_LECTURE = 10_000

#: Part de la fenêtre utile (fenêtre moins réserve de sortie) que peuvent
#: occuper les documents joints d'un tour. Le reste va au profil, aux outils,
#: à l'historique et à la lecture de la suite.
PART_FENETRE_DOCUMENTS = 0.4
#: Part d'une lecture par `read_file` : elle s'ajoute, pendant la boucle
#: d'outils, aux documents déjà joints au tour.
PART_FENETRE_LECTURE = 0.25
#: Estimation prudente : le français compte plutôt 3,5 à 4 caractères par
#: jeton ; 3 laisse de la marge pour les tableaux, chiffres et sigles.
CARACTERES_PAR_JETON = 3
#: Plafonds de coût, quelle que soit la fenêtre : un document rejoué à chaque
#: message se paie à chaque message.
PLAFOND_DOCUMENTS = 150_000
PLAFOND_LECTURE = 100_000

_REPERE_PAGE = re.compile(r"^--- Page (\d+) ---$", re.MULTILINE)
_PDF_BORNE = re.compile(r"(?:\[(\d+) pages au total\]\s*)?\[\.\.\. tronqué à (\d+) pages\]\s*$")
_TABLEUR_BORNE = re.compile(r"\[Tableur tronqué : (\d+) lignes transmises sur (\d+)\.")


def _est_local(config: Any) -> bool:
    fournisseur = getattr(config, "provider", None)
    return getattr(fournisseur, "value", fournisseur) == "ollama"


def _fenetre_utile(config: Any) -> int:
    try:
        fenetre = int(getattr(config, "context_window", 0) or 0)
        sortie = int(getattr(config, "max_tokens", 0) or 0)
    except (TypeError, ValueError):
        return 0
    return max(0, fenetre - sortie)


def budget_documents(config: Any) -> int:
    """Caractères qu'un document joint peut occuper dans le contexte du tour."""
    if config is None or _est_local(config):
        return BUDGET_LOCAL_DOCUMENT
    calcule = int(_fenetre_utile(config) * PART_FENETRE_DOCUMENTS * CARACTERES_PAR_JETON)
    return max(BUDGET_LOCAL_DOCUMENT, min(PLAFOND_DOCUMENTS, calcule))


def budget_bloc_documents(config: Any) -> int:
    """Caractères de l'ensemble des documents d'un tour (joints et rejoués)."""
    if config is None or _est_local(config):
        return BUDGET_LOCAL_BLOC
    return max(BUDGET_LOCAL_BLOC, budget_documents(config))


def taille_partie_lecture(config: Any) -> int:
    """Caractères rendus par un appel à `read_file`."""
    if config is None or _est_local(config):
        return PARTIE_LOCALE_LECTURE
    calcule = int(_fenetre_utile(config) * PART_FENETRE_LECTURE * CARACTERES_PAR_JETON)
    return max(PARTIE_LOCALE_LECTURE, min(PLAFOND_LECTURE, calcule))


class PageHorsDocument(ValueError):
    """La page demandée n'existe pas dans le texte extrait."""

    def __init__(self, page: int, total: int | None) -> None:
        self.page = page
        self.total = total
        super().__init__(f"page {page} hors document ({total} pages)")


@dataclass(frozen=True)
class Extrait:
    """Une partie d'un document, et ce qu'il faut dire de ce qui manque."""

    contenu: str
    debut: int
    fin: int
    total_caracteres: int
    premiere_page: int | None = None
    derniere_page: int | None = None
    total_pages: int | None = None
    #: Le lecteur PDF s'arrête à 100 pages : le document en a davantage.
    pages_au_dela: bool = False
    #: Page qui commence exactement à `fin`, quand la coupe tombe entre deux pages.
    page_suivante: int | None = None
    #: 0.94 : pages reçues qui ne sont que des images, et lignes d'un tableur trop long : lues par personne, elles se disent.
    pages_en_image: tuple[int, ...] = ()
    lignes: tuple[int, int] | None = None

    @property
    def reste(self) -> bool:
        return self.fin < self.total_caracteres

    @property
    def complet(self) -> bool:
        return self.debut == 0 and not self.reste and not self.pages_au_dela and not self.pages_en_image and self.lignes is None

    def suite(self) -> dict[str, int] | None:
        """Ce qu'il faut repasser à `read_file` pour lire la suite."""
        if not self.reste:
            return {"page": self.derniere_page + 1} if self.pages_au_dela and self.derniere_page else None
        if self.page_suivante is not None:
            return {"page": self.page_suivante}
        return {"debut": self.fin}

    def pages_lues(self) -> str | None:
        """« 21 à 33 sur 33 » ; None pour un document sans pages."""
        if self.premiere_page is None or self.derniere_page is None:
            return None
        total = f"plus de {self.derniere_page}" if self.pages_au_dela and self.total_pages == self.derniere_page else str(self.total_pages)
        if self.premiere_page == self.derniere_page:
            return f"{self.premiere_page} sur {total}"
        return f"{self.premiere_page} à {self.derniere_page} sur {total}"


def _page_de(reperes: list[tuple[int, int]], position: int) -> int | None:
    """Numéro de la page qui contient `position` (dernier repère avant elle)."""
    numero = None
    for page, debut in reperes:
        if debut > position:
            break
        numero = page
    return numero if numero is not None else (reperes[0][0] if reperes else None)


def couper_document(
    texte: str, plafond: int, *, debut: int = 0, page: int | None = None,
) -> Extrait:
    """Rend au plus `plafond` caractères à partir de `debut` ou de `page`.

    La coupe tombe juste avant un repère « --- Page N --- » quand il y en a un
    dans la fenêtre : les pages restent entières et la suite se reprend par
    son numéro. Sans repère (Word, texte), la coupe cherche une fin de
    paragraphe dans la seconde moitié de la fenêtre.
    """
    total = len(texte)
    reperes = [(int(m.group(1)), m.start()) for m in _REPERE_PAGE.finditer(texte)]
    borne = _PDF_BORNE.search(texte[-120:]) if reperes else None
    total_pages = (int(borne[1]) if borne and borne[1] else reperes[-1][0]) if reperes else None
    tableur = _TABLEUR_BORNE.search(texte[-200:]) if not reperes else None

    if page is not None:
        if not reperes:
            raise PageHorsDocument(page, None)
        positions = [position for numero, position in reperes if numero >= page]
        if not positions:
            raise PageHorsDocument(page, total_pages)
        debut = positions[0]
    debut = max(0, min(int(debut), total))
    plafond = max(1, int(plafond))

    fin = min(total, debut + plafond)
    page_suivante = None
    if fin < total:
        coupes = [(numero, position) for numero, position in reperes if debut < position <= fin]
        if coupes:
            page_suivante, fin = coupes[-1]
        elif not reperes:
            paragraphe = texte.rfind("\n\n", debut + plafond // 2, fin)
            if paragraphe > debut:
                fin = paragraphe + 2

    return Extrait(
        contenu=texte[debut:fin],
        debut=debut,
        fin=fin,
        total_caracteres=total,
        premiere_page=_page_de(reperes, debut) if reperes else None,
        derniere_page=_page_de(reperes, max(debut, fin - 1)) if reperes else None,
        total_pages=total_pages,
        pages_au_dela=borne is not None,
        page_suivante=page_suivante,
        pages_en_image=_pages_en_image(texte, reperes, debut, fin),
        lignes=(int(tableur[1]), int(tableur[2])) if tableur else None,
    )


def _pages_en_image(texte: str, reperes: list[tuple[int, int]], debut: int, fin: int) -> tuple[int, ...]:
    from app.services.file_parser import PAGE_EN_IMAGE

    if not reperes:  # Un mail enregistré : la page est celle d'une de ses pièces.
        return (0,) if PAGE_EN_IMAGE in texte[debut:fin] else ()
    bornes = [*reperes, (0, len(texte))]
    return tuple(numero for (numero, ici), (_, apres) in zip(bornes, bornes[1:], strict=False)
                 if debut <= ici < fin and PAGE_EN_IMAGE in texte[ici:apres])


def avis_de_lecture(extrait: Extrait, nom: str) -> str | None:
    """La phrase que lit l'utilisateur quand une partie n'a pas été lue."""
    if extrait.complet:
        return None
    images, manque = "", ""
    if extrait.pages_en_image:
        numeros = [str(p) for p in extrait.pages_en_image]
        if extrait.pages_en_image == (0,):
            images = (f"Une pièce jointe de « {nom} » contient des pages en image : je n'ai pas lu leur texte. "
                      "Si elles comptent, joins-les en photos (JPEG ou PNG).")
        elif len(numeros) == 1:
            images = (f"La page {numeros[0]} de « {nom} » est une image : je n'ai pas lu son texte. "
                      "Si elle compte, joins-la en photo (JPEG ou PNG).")
        else:
            liste = ", ".join(numeros[:-1][:12]) + (" et d'autres" if len(numeros) > 13 else f" et {numeros[-1]}")
            images = (f"Les pages {liste} de « {nom} » sont des images : je n'ai pas lu leur texte. "
                      "Si elles comptent, joins-les en photos (JPEG ou PNG).")
    if extrait.lignes:
        lues, total = (f"{n:,}".replace(",", "\u202f") for n in extrait.lignes)
        manque = (f"« {nom} » a {total} lignes : j'en ai lu {lues}. Un compte ou un total se fait quand même sur le fichier entier : "
                  "dis-moi la colonne.")
    if not extrait.reste and not extrait.pages_au_dela and extrait.debut == 0:
        return " ".join(filter(None, (images, manque)))
    suite = " ".join(filter(None, ("", images, manque)))
    pages = extrait.pages_lues()
    if pages is not None:
        mot = "la page" if extrait.premiere_page == extrait.derniere_page else "les pages"
        return (
            f"J'ai lu {mot} {pages} de « {nom} » : le document dépasse ce que "
            "le modèle peut recevoir d'un coup. Pour la suite, demande-moi les "
            "pages qui t'intéressent."
            + suite
        )
    part = round(100 * (extrait.fin - extrait.debut) / max(1, extrait.total_caracteres))
    part = min(99, max(1, part))
    return (
        f"J'ai lu le début de « {nom} » (environ {part} % du texte) : le document "
        "dépasse ce que le modèle peut recevoir d'un coup. Pour la suite, "
        "demande-moi la partie qui t'intéresse."
        + suite
    )


def marque_pour_le_modele(extrait: Extrait, file_id: str | None) -> str:
    """Consigne posée HORS de l'enveloppe du fichier : c'est notre phrase.

    Elle ne reprend pas le nom du fichier, donnée non fiable, seulement son
    identifiant d'index.
    """
    if not extrait.reste and not extrait.pages_au_dela and extrait.debut == 0:
        # Tout est là, sauf ce que le lecteur n'a pas su lire.
        ou = f"les pages {', '.join(map(str, extrait.pages_en_image))}" if any(extrait.pages_en_image) else "les pages marquées en image"
        manque = (f"{ou} ne sont que des images, leur texte t'est inconnu" if extrait.pages_en_image
                  else f"{extrait.lignes[0]} lignes sur {extrait.lignes[1]} : pour un compte ou un total, l'outil de comptage lit le fichier entier"
                  if extrait.lignes else "une partie n'a pas été lue")
        return f"[Document ci-dessus incomplet : {manque}. Dis-le avant de répondre sur ce qui manque, sans rien en deviner.]"
    pages = extrait.pages_lues()
    recu = f"les pages {pages}" if pages else (
        f"les {extrait.fin - extrait.debut} premiers caractères sur {extrait.total_caracteres}"
    )
    suite = extrait.suite()
    if file_id and suite:
        cle, valeur = next(iter(suite.items()))
        reprise = (
            f"Avant de répondre sur une partie que tu n'as pas reçue, lis-la avec "
            f"l'outil read_file (file_id \"{file_id}\", {cle} {valeur}) s'il t'est "
            "proposé ; sinon, dis à l'utilisateur ce que tu n'as pas lu."
        )
    else:
        reprise = "Dis à l'utilisateur ce que tu n'as pas lu avant de répondre sur la suite."
    return f"[Document ci-dessus incomplet : tu en as reçu {recu}. {reprise}]"
