/** Présentation et exemples fictifs associés aux identifiants du registre livré. */
export interface ExempleDeCompetence {
  titre: string;
  donnees: string;
  livrable: string;
  situation: string;
  resultat: string;
}

export const RELANCE = 'email-pro';

export const exemples: Readonly<Record<string, ExempleDeCompetence>> = {
  [RELANCE]: {
    titre: 'Préparer une relance',
    donnees: 'Le destinataire, le devis à relancer et ce que tu attends en retour.',
    livrable: 'Un brouillon d’e-mail à relire et à modifier.',
    situation: 'Camille, de l’Atelier des Saules, a reçu le devis fictif DEV-042 le 1er décembre. Le devis concerne l’aménagement de son accueil. Tu souhaites un retour d’ici vendredi.',
    resultat: `Objet : Un retour sur le devis DEV-042 ?

Bonjour Camille,

Je reviens vers vous au sujet du devis DEV-042, envoyé le 1er décembre pour l’aménagement de votre accueil.

Avez-vous eu le temps de le consulter ? Je peux répondre à vos questions ou ajuster la proposition si nécessaire. Pourriez-vous me faire un retour d’ici vendredi ?

Bonne journée,`,
  },
  'docx-pro': {
    titre: 'Rédiger un document Word',
    donnees: 'Le sujet et les éléments à intégrer.',
    livrable: 'Un document Word avec des titres et des sections.',
    situation: 'L’Atelier des Saules prépare une visite de son atelier le 9 décembre.',
    resultat: 'Note de préparation\n\nAccueil à 9 h. Prévoir dix minutes pour la présentation, puis visiter l’espace de travail en deux groupes.',
  },
  'pptx-pro': {
    titre: 'Préparer une présentation PowerPoint',
    donnees: 'Le sujet, le public et les messages à faire passer.',
    livrable: 'Une présentation PowerPoint structurée en diapositives.',
    situation: 'Présenter à l’équipe le nouvel accueil de l’Atelier des Saules.',
    resultat: 'Diapositive 1 · Un accueil plus lisible\nDiapositive 2 · Un sens de circulation clair\nDiapositive 3 · Les deux étapes des travaux',
  },
  'xlsx-pro': {
    titre: 'Construire un tableau Excel',
    donnees: 'Les données à organiser et les calculs souhaités.',
    livrable: 'Un classeur Excel avec des tableaux et, si nécessaire, des formules.',
    situation: 'Regrouper deux postes du budget de l’Atelier des Saules.',
    resultat: 'Poste | Montant\nSignalétique | 180 €\nÉclairage | 320 €\nTotal | 500 €',
  },
  'html-web': {
    titre: 'Préparer une page web',
    donnees: 'Le but de la page, son contenu et le style souhaité.',
    livrable: 'Une page HTML à ouvrir dans un navigateur.',
    situation: 'Annoncer les portes ouvertes de l’Atelier des Saules.',
    resultat: 'Portes ouvertes de l’Atelier des Saules\nDécouvrez notre travail le 9 décembre, de 9 h à 12 h. La visite dure environ trente minutes.',
  },
  'pdf-pro': {
    titre: 'Préparer un document PDF',
    donnees: 'Le contenu du document et la présentation souhaitée.',
    livrable: 'Un PDF mis en page, à demander dans la conversation.',
    situation: 'Donner aux visiteurs de l’Atelier des Saules un programme à imprimer.',
    resultat: 'Programme de la visite\n9 h · Accueil\n9 h 15 · Démonstration\n9 h 45 · Questions',
  },
  'linkedin-post': {
    titre: 'Rédiger une publication LinkedIn',
    donnees: 'Le sujet, le message principal et le ton souhaité.',
    livrable: 'Un texte à relire avant publication.',
    situation: 'Inviter des voisins à découvrir les métiers de l’Atelier des Saules.',
    resultat: 'Que se passe-t-il derrière les portes de notre atelier ? Le 9 décembre, nous vous montrons trois gestes de notre métier. Venez poser vos questions et essayer avec nous.',
  },
  'proposal-pro': {
    titre: 'Rédiger une proposition commerciale',
    donnees: 'Le nom du client, le titre du projet et ses objectifs.',
    livrable: 'Une proposition structurée avec les étapes et les livrables.',
    situation: 'Proposer à l’Atelier des Saules de réaménager son accueil.',
    resultat: 'Objectif · Fluidifier l’arrivée des visiteurs.\nÉtape 1 · Relever les contraintes.\nÉtape 2 · Présenter deux aménagements chiffrés.',
  },
  'analyze-xlsx': {
    titre: 'Analyser un tableau Excel',
    donnees: 'Le fichier Excel. Tu peux préciser la question à éclaircir.',
    livrable: 'Une analyse des tendances et des écarts.',
    situation: 'Le suivi de l’atelier indique 12 visites en octobre et 18 en novembre.',
    resultat: 'Le nombre de visites augmente de 6 en un mois, soit 50 %. Deux mois donnent un premier signal. Trois mois supplémentaires permettraient de vérifier la tendance.',
  },
  'analyze-pdf': {
    titre: 'Analyser un document PDF',
    donnees: 'Le document PDF. Tu peux préciser les informations à retrouver.',
    livrable: 'Un résumé et les points importants du document.',
    situation: 'Un compte rendu fictif prévoit une visite le 9 décembre et un devis à valider avant le 12.',
    resultat: 'Deux suites à donner\n1. Confirmer les participants avant le 9 décembre.\n2. Nommer la personne qui validera le devis avant le 12.',
  },
  'analyze-website': {
    titre: 'Analyser un site web',
    donnees: 'L’adresse du site. Tu peux préciser le point à examiner.',
    livrable: 'Des observations et des pistes d’amélioration.',
    situation: 'La page fictive de l’atelier présente ses services et place ses horaires en bas de page.',
    resultat: 'L’offre est visible dès l’arrivée. Pour qu’un visiteur prépare sa venue, rapprocher les horaires et le lien de contact de l’adresse.',
  },
  'market-research': {
    titre: 'Étudier un marché',
    donnees: 'Le secteur, la zone et la question à trancher.',
    livrable: 'Une synthèse des offres, des publics et des points à vérifier.',
    situation: 'L’atelier réfléchit à une offre d’aménagement d’accueil pour les petits commerces de son quartier.',
    resultat: 'Premier public à interroger · Les commerces qui accueillent sur rendez-vous.\nQuestion à vérifier · Le coût d’une fermeture pendant les travaux.\nEssai · Trois entretiens avant de chiffrer une offre.',
  },
  'analyze-ai-tool': {
    titre: 'Évaluer un outil d’IA',
    donnees: 'Le nom de l’outil et le travail envisagé.',
    livrable: 'Une synthèse des usages, des limites et des points à vérifier.',
    situation: 'L’atelier envisage un outil fictif de transcription pour ses réunions.',
    resultat: 'Usage possible · Transformer un enregistrement en texte.\nPoints à vérifier · Le traitement hors ligne, l’accord des participants et la précision sur les noms propres.',
  },
  'explain-concept': {
    titre: 'Expliquer une notion',
    donnees: 'La notion à expliquer et le niveau du lecteur.',
    livrable: 'Une explication avec des exemples adaptés.',
    situation: 'Expliquer le seuil de rentabilité à une personne qui lance son atelier.',
    resultat: 'Le seuil de rentabilité est le volume d’activité à partir duquel les recettes couvrent les coûts. Avec 300 € de coûts fixes et 30 € de marge par visite, il faut dix visites.',
  },
  'best-practices': {
    titre: 'Trouver de bonnes pratiques',
    donnees: 'Le domaine, le contexte et l’objectif.',
    livrable: 'Des pratiques à appliquer et les erreurs courantes à éviter.',
    situation: 'Organiser les inscriptions à une visite d’atelier en petit groupe.',
    resultat: 'Fixer une jauge pour chaque créneau. Confirmer les horaires et l’accès dans un seul message. Garder une liste d’attente pour gérer les annulations.',
  },
  'plan-meeting': {
    titre: 'Préparer une réunion',
    donnees: 'Le sujet, les participants et l’objectif.',
    livrable: 'Un ordre du jour avec les décisions attendues.',
    situation: 'L’équipe dispose de trente minutes pour choisir les dates de travaux.',
    resultat: '5 min · Rappeler les contraintes.\n15 min · Comparer deux créneaux.\n10 min · Choisir la date et nommer qui prévient les visiteurs.',
  },
  'plan-project': {
    titre: 'Planifier un projet',
    donnees: 'Le résultat attendu, les échéances et les contraintes.',
    livrable: 'Un plan de projet avec étapes et jalons.',
    situation: 'Réaménager l’accueil de l’atelier avec une seule journée de fermeture.',
    resultat: 'Semaine 1 · Valider le plan.\nSemaine 2 · Commander les matériaux.\nJalon · Tout recevoir avant de fixer la journée de fermeture.',
  },
  'plan-week': {
    titre: 'Organiser la semaine',
    donnees: 'Les priorités, les engagements et le temps disponible.',
    livrable: 'Un emploi du temps ordonné par priorité.',
    situation: 'L’atelier doit préparer une visite, finir deux devis et recevoir une livraison jeudi.',
    resultat: 'Lundi · Finaliser les devis.\nMardi et mercredi · Préparer la visite.\nJeudi matin · Réserver la réception de la livraison.',
  },
  'plan-goals': {
    titre: 'Définir un plan d’action',
    donnees: 'L’objectif, le délai et les ressources disponibles.',
    livrable: 'Des étapes et des critères pour suivre les progrès.',
    situation: 'Doubler le nombre de visites de l’atelier en trois mois.',
    resultat: 'Mesurer le nombre actuel de visites. Ouvrir un créneau de plus par semaine. Comparer les inscriptions au volume de départ à la fin de chaque mois.',
  },
  'workflow-automation': {
    titre: 'Décrire une automatisation',
    donnees: 'Le travail répétitif, son déclencheur et les outils utilisés.',
    livrable: 'Un déroulé des étapes, avec les points de contrôle.',
    situation: 'Préparer le planning de l’atelier à partir d’une inscription à une visite.',
    resultat: 'À chaque inscription, vérifier la jauge. Si une place est libre, préparer une ligne pour le planning. Sinon, proposer un créneau à vérifier.',
  },
};
