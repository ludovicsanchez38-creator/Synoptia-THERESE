# Guide des testeurs de THÉRÈSE

> Guide de la bêta 0.90.2. Les captures d’écran proviennent des bêtas 0.90.1 et 0.90.2.
> **Éditeur** : Synoptïa (Ludovic Sanchez)
> **Contact** : ludo@synoptia.fr

---

## Bienvenue dans la bêta

**THÉRÈSE** est un assistant IA souverain conçu pour les solopreneurs et TPE français. Son ambition : te donner un copilote intelligent qui comprend ton métier, retient tes contacts et projets, et t'accompagne au quotidien - avec une mémoire stockée sur ton ordinateur. Les services en ligne reçoivent les données nécessaires aux fonctions que tu utilises.

**"Ta mémoire, tes données, ton business."**

### Ce que tu testes

Cette bêta te permet d’essayer les fonctionnalités en cours de finition et de signaler les problèmes rencontrés.

En 0.90.1, THÉRÈSE garde la coque de la 0.90 avec des pictos dessinés, un nouveau portrait et une nouvelle icône. **Plus d’outils** n’existe plus : chacune de ses cartes a sa place dans la barre de gauche, et **Rechercher** (`Ctrl+K` ou `⌘K`) retrouve tout comme avant. La section **Se repérer** ci-dessous montre où sont les choses, et les sections **Chat IA** et **Espace de travail** détaillent les gestes.

En 0.90.2, THÉRÈSE pose ses questions dans des cartes cliquables, soigne les documents Word, Excel et PowerPoint, branche Odoo depuis le **Catalogue des connecteurs** et règle chaque conseiller du Board sur un fournisseur et un modèle. Dans **Nouveau message**, **Rédiger avec Thérèse** prépare un mail. Le volet de droite et la barre de gauche se règlent en largeur, et un **plafond du jour** en dollars protège ta dépense. Tes conversations, tes réglages et tes données restent tels quels.

### Se repérer

La barre de gauche commence par **Nouvelle conversation** et **Accueil**. Dessous, **Rubriques** regroupe Projets, Tâches, Devis et factures, Documents, Mémoire, Compétences et Connecteurs, et **Outils** regroupe les autres outils, avec **Tout le catalogue** en bas. Viennent ensuite tes conversations récentes, puis, tout en bas, **Travaux**, **Contrôle des données**, **Aide**, **Paramètres** et ton profil. `Ctrl+Maj+S` (`⌘⇧S` sur Mac) replie la barre en icônes.

![Barre de gauche avec les Rubriques dépliées](guide-0.90.1/barre-de-gauche.png)

En haut à droite, les pictos **Mail**, **Agenda**, **Clients**, **Décision** et **Fichiers** ouvrent leur vue dans un volet, à côté de ta conversation (`Ctrl+1` à `Ctrl+5`, `⌘1` à `⌘5` sur Mac). La loupe ouvre **Rechercher**. Survole un picto pour lire son nom et son raccourci. **Agrandir** donne au volet toute la largeur, **Fermer** ou Échap le referme.

![Pictos du haut, avec la bulle Mail · Ctrl+1 au survol](guide-0.90.1/pictos-du-haut.png)

Le volet de droite et la barre de gauche se règlent en largeur. Glisse la poignée placée sur leur bord, ou donne-lui le focus avec Tab et utilise les flèches gauche et droite (Début et Fin vont aux deux extrêmes). Un double clic sur la poignée rend la largeur d’origine. THÉRÈSE garde tes largeurs d’une session à l’autre.

---

## Combien ça coûte ?

**THÉRÈSE est 100% gratuite**, open source, et le restera.

Avec une clé d’API, ton **service d’intelligence artificielle** (Anthropic, OpenAI, Google, Mistral...) peut te facturer à l’usage. Le montant dépend du modèle et de la quantité de texte traitée. Dans **Paramètres > Service d’IA**, le mode standard affiche le coût estimé du mois en dollars. Ouvre **Voir le détail de la consommation** pour lire l’usage du jour et du mois. Pour régler les limites et le budget, active le **Mode Contributeur** puis ouvre **Avancé > Limites & Consommation**.

Un **plafond du jour** en dollars protège ta dépense : 5 $ par jour par défaut, réglable dans **Avancé > Limites & Consommation** (champ **Plafond du jour ($)**). En mode standard, **Paramètres > Service d’IA > Voir le détail de la consommation** affiche la dépense du jour à côté du plafond. THÉRÈSE t’avertit quand la dépense du jour atteint 80 % du plafond. Si un message le dépasse, elle le bloque et te dit le montant, l’heure de reprise (le compteur repart à zéro à minuit, heure de Paris) et où relever le plafond. Un modèle local n’est jamais arrêté par ce plafond.

Une réponse interrompue peut déjà avoir consommé des jetons. Avec le **forfait ChatGPT**, les réponses utilisent ton forfait ou tes crédits ChatGPT. Tu peux suivre ta consommation dans les réglages de ChatGPT.

Avec **Ollama**, télécharge un modèle local pour utiliser le chat sans connexion internet. Les modèles marqués **Ollama Cloud, en ligne** transmettent les requêtes à Ollama. La qualité des réponses des modèles locaux dépend de la puissance de ton ordinateur.

### Comment remonter un problème

Tu as trois options (la première est recommandée) :

1. **Discord** (recommandé) : rejoins le serveur des testeurs via [discord.gg/krDGArdbH8](https://discord.gg/krDGArdbH8), puis mentionne `@Thérèse bug : [description du problème]` dans le salon **#bugs**. Le bot crée automatiquement un thread dédié et te demande des précisions. Pour les retours plus généraux (idées, impressions, ergonomie), utilise le salon **#feedback**.
2. **GitHub Issues** : ouvre une [issue](https://github.com/ludovicsanchez38-creator/Synoptia-THERESE/issues/new?template=bug_report.md) avec le template de bug report
3. **Email** : envoie un message à **ludo@synoptia.fr** avec le sujet `[THÉRÈSE Bêta] Bug`

### Le cycle de correction

1. Tu signales un bug sur Discord
2. **Thérèse** (bot Discord) crée un thread et prépare une fiche
3. L’équipe examine la fiche et vérifie le correctif
4. Suis **#changelog** pour savoir dans quelle version vérifier le correctif

---

## Installation et premier lancement

### Installation simple (recommandée)

1. Ouvre la [page de téléchargement bêta](https://synoptia.fr/therese/beta/) et choisis le fichier de ton système.
   - **macOS** · fichier `.dmg`
   - **Windows** · fichier `.exe`
   - **Linux (Debian et Ubuntu)** · fichier `.deb`
2. Ouvre l’installeur. Au démarrage, l’application affiche le numéro de la version installée et le suffixe de la bêta.

![Écran de démarrage avec v0.90.2-beta](guide-0.90.2/demarrage.png)

> **macOS**. Si Gatekeeper bloque l’ouverture, vérifie que le DMG vient de la page officielle et que sa version correspond à celle que tu veux essayer. Consulte la procédure d’Apple pour le message affiché. [Marche à suivre officielle d’Apple](https://support.apple.com/fr-fr/102445)

> **Windows** : si SmartScreen affiche un avertissement, clique sur **"Plus d'infos"** puis **"Exécuter quand même"**.

### Installation depuis les sources (développeurs)

Si tu souhaites compiler le projet toi-même, consulte le guide technique : [guide de démarrage technique](https://github.com/ludovicsanchez38-creator/Synoptia-THERESE/blob/main/docs/GETTING_STARTED.md).

### Configuration initiale

Si l’accueil tarde et affiche **Relancer THÉRÈSE**, clique sur le bouton ou utilise Tab puis Entrée.

Au premier lancement, un **assistant de configuration** te guide en cinq étapes.

1. **Bienvenue**. Découvre un premier exemple, comme préparer une relance pour un devis.
2. **Profil**. Renseigne ton nom, ton entreprise et ton rôle. Le choix **Importer un profil existant** donne accès à l’import d’un fichier `THÉRÈSE.md`.
3. **Service d’IA**. Si un service est déjà configuré, son nom et le modèle choisi apparaissent avant la procédure, que tu peux déplier. Sinon, choisis un service dans la liste, qui inclut Synthetic. Le service dont tu as déjà saisi la clé est proposé en premier. Sans clé, c’est Mistral, marqué **Recommandé**. Ollama peut arriver en tête si le service Ollama répond : Mistral est alors marqué **Recommandé en ligne**.

   ![Mise en route, étape Service d’IA, avec Mistral AI marqué Recommandé](guide-0.90.2/mise-en-route-mistral.png)
   Pour un service avec clé, renseigne ton code d’accès (clé API), choisis le modèle, puis clique sur **Sauver** et sur **Continuer**. Pour le chat texte avec ton forfait ChatGPT, choisis **Continue with ChatGPT**. Pour travailler avec Ollama, lance-le puis revérifie sa disponibilité près de la liste des services d’IA.
4. **Sécurité**. Lis les informations sur les connexions et les risques, ainsi que la demande d’accord avant de transmettre du contenu à un service en ligne. Avec Claude, un exemple détaille le premier « Bonjour » envoyé avec un profil vierge. Si tu as rempli ton profil, il accompagne aussi ton message.
5. **Terminé**. Relis le résumé de ta configuration.

Tu peux utiliser Tâches dès la mise en route. Pour obtenir des réponses de l’IA, configure un service en ligne ou Ollama.

Thérèse te propose de choisir un dossier dans la conversation au premier besoin. Tu peux aussi revoir le dossier de travail dans **Paramètres > Avancé > Stockage des données**, après avoir activé le **Mode Contributeur**. Le préréglage Fichiers conserve le périmètre défini lors de son installation.

Si la vérification du stockage indique que le dossier ne permet pas de créer de liens physiques, les PDF de devis et de factures peuvent échouer. Choisis alors un dossier du disque interne, par exemple dans Documents.

Dans **Paramètres > Profil**, ouvre **Consignes de Thérèse** pour modifier le texte utilisé dans tes conversations et le Conseil. **Détails du fichier** contient les options d’adoption du nouveau nom et de préparation du retour à la 0.88.

Au clavier, le focus reste sur **Enregistrer** jusqu’au résultat. Après un refus, ton brouillon reste dans l’éditeur pour réessayer.

À l’ouverture d’un ancien profil, THÉRÈSE conserve la copie locale de tes échanges jusqu’à ce que tout l’historique soit enregistré.

---

## Fonctionnalités testables

### 1. Chat IA (multi-service IA)

Le cœur de THÉRÈSE est une conversation avec le service d’IA de ton choix.

Dans le menu d’une conversation, dans la barre de gauche ou dans le tiroir des conversations, choisis **Exporter en Markdown** ou **Exporter en Word**, puis l’emplacement du fichier. La boîte d’enregistrement s’ouvre dans Documents.

Une pression sur Entrée envoie ta demande une seule fois. La demande tapée sur l’accueil ouvre une conversation neuve.

**Questions cliquables**. Quand THÉRÈSE a besoin de précisions, elle les pose dans une carte. Clique un choix, ou écris (ou dicte) ta réponse dans le champ placé sous les choix. Pour une seule question à un choix, un clic suffit à répondre. Sinon, envoie tout d’un coup avec **Envoyer les réponses**.

![Carte de questions de THÉRÈSE, avec des choix à cliquer et un champ Ou ta réponse sous chaque question](guide-0.90.2/questions-cliquables.png)

**Cartes de confirmation**. Une carte en attente se place au-dessus de la saisie. Tu la retrouves en revenant dans la conversation ou après un rechargement, et une carte déjà confirmée ne redevient pas cliquable. Quand une nouvelle carte de confirmation apparaît, elle retire les cartes en attente des demandes précédentes : seule la dernière reste à confirmer. Les cartes se lisent en mots, avec le nom du client plutôt qu’un identifiant.

Pour confirmer ou annuler une action, retourne à la conversation qui l’a proposée. Si un connecteur rend un refus, vérifie son accès avant de réessayer.

**Un point qui revient.** Écris « Prépare-moi un point tous les matins à 8 h ». Vérifie l’heure et les jours sur la carte, puis clique sur **Programmer ce point**. THÉRÈSE rassemble tes rendez-vous, tes tâches, tes relances, tes factures en retard et, si ta boîte est branchée, les mails sans réponse. Elle prépare le point sur ton ordinateur, sans service d’IA. Chaque horaire a sa conversation.

**Garder le matin et ajouter le vendredi.** Écris « Prépare-moi un autre point chaque vendredi à 17 h » et confirme ce nouvel horaire avec **Programmer ce point**. L’accueil indique le prochain passage de chaque point.

Sur la carte **Ta journée**, clique sur **Recevoir le point du matin** pour commencer, ou sur **Régler** si tu as déjà un point ou un rappel. **Ajouter un point** garde tes horaires existants. Pour décaler le vendredi, choisis **Changer l’heure ou les jours** sur sa ligne, puis **Enregistrer**. Sur cette même ligne, tu peux choisir **Voir le point maintenant** ou **Arrêter** sans toucher au point du matin.

**Un rappel à l’heure dite.** Écris « Rappelle-moi demain à 10 h d’appeler Mme Garcia », vérifie le texte, le jour et l’heure, puis clique sur **Programmer ce rappel**. Il s’affiche dans THÉRÈSE, sans sonner. Les rappels à venir se retrouvent et s’annulent sur l’accueil, sous **Régler**.

**Si l’ordinateur est éteint ou THÉRÈSE fermée à l’heure prévue**, rien ne part et rien ne s’affiche. À la prochaine ouverture, tu retrouves le rappel manqué avec l’heure prévue. Pour chaque point, THÉRÈSE rattrape seulement le dernier passage manqué. Si un passage est prévu plus tard dans la journée pour ce point, elle l’attend.

Seuls les points programmés reviennent régulièrement. THÉRÈSE ne répète pas d’elle-même une recherche, un document ou un envoi, et ne relit pas les consignes d’un projet à chaque conversation.

Une pièce jointe au chat reste dans son brouillon jusqu’à l’envoi. Pour la rendre retrouvable dans **Fichiers**, ouvre le picto **Fichiers** en haut à droite et utilise **Indexer ce fichier**.

Si le chat demande un accord pour lire une note, joins la note et choisis **Autoriser et envoyer**.

Si THÉRÈSE bloque un enregistrement après avoir utilisé un document et que toutes les informations viennent de toi, ouvre une nouvelle conversation et décoche **Utiliser les fiches mémoire** avant de retaper la demande.

Quand THÉRÈSE atteint sa limite quotidienne ou le plafond du jour, elle bloque le message et dit comment continuer. Le compteur repart à zéro à minuit, heure de Paris. Les notifications s’affichent sous l’en-tête et laissent les boutons de navigation et le composeur accessibles.

Une réponse coupée parce qu’elle a atteint sa longueur maximale le dit, et tu peux demander la suite.

Si le service d’IA choisi ne peut pas répondre, le bandeau du chat explique la cause et ouvre **Réglages IA**. Avec Ollama, vérifie qu’il fonctionne et qu’un modèle y est installé.

**Utiliser ton forfait ChatGPT pour la conversation texte (aperçu)**

1. Dans la mise en route ou dans **Paramètres > Service d’IA**, clique sur **Continue with ChatGPT**. Termine la connexion dans ton navigateur, puis reviens dans THÉRÈSE.
2. Vérifie le compte, choisis le **Modèle du forfait** et clique sur **Utiliser ce forfait pour le chat**. L’accord pour transmettre tes messages à ce compte se donne séparément.
3. Pour couper l’accès, choisis le compte puis **Déconnecter ce compte**. Tes conversations restent sur ce poste.

À la connexion, OpenAI vérifie si ton compte et ton espace de travail permettent d'utiliser ton forfait dans THÉRÈSE. En cas de refus ou de limite atteinte, THÉRÈSE te prévient. Elle ne passe pas d’office à une clé d’API. Les outils et le Board restent en dehors de ce forfait.

**Exemples de services et de modèles proposés**

| Service IA (provider) | Modèles | Code d'accès (clé API) requis |
|----------|---------|-----------------|
| **Anthropic** | Claude Opus 5.5, Sonnet 5.5, Haiku 5.5 | `sk-ant-...` |
| **OpenAI** | GPT-6.2 Sol par défaut, GPT-6.2 Astra pour les tâches complexes, GPT-6 Sol | `sk-...` |
| **Gemini** | Gemini 3.8 Flash par défaut, Gemini 4 Hydrogen, Neon et Carbon | `AIza...` |
| **Mistral** (recommandé à la mise en route) | Mistral 5 Flash par défaut (préversion), Mistral Large 4.0 | Code Mistral |
| **Grok** | Grok 4.7 par défaut | `xai-...` |
| **Ollama** | Modèles locaux installés | Aucun pour les modèles locaux |
| **Synthetic** | Grand modèle texte (`syn:large:text`), Kimi K3.1 Pro (`hf:moonshotai/Kimi-K3.1-Pro`) | Code d’accès Synthetic |

**Avant ta première demande à Mistral 5 Flash**

Mistral 5 Flash est une préversion. Mistral peut se servir de ce que tu lui envoies pour entraîner ses modèles, même si tu as refusé l'entraînement dans ton compte. Pour les dossiers de tes clients, prends plutôt Mistral Large 4.0 : environ deux centimes la demande, au lieu d'un demi-centime.

Choisis **Passer à Mistral Large 4.0** ou **Continuer avec 5 Flash**. Ta demande attend ton choix. Si tu utilises déjà Flash lors de la mise à jour, les boutons sont **Passer à Mistral Large 4.0** et **Garder 5 Flash**. Fermer la fenêtre conserve ton texte et reporte le choix à ta prochaine demande. Une fois ton choix enregistré, tu peux toujours changer de modèle dans **Paramètres > Service d’IA**.

Mistral 5 Nano est aussi une préversion. La même règle d’entraînement s’applique. Les points programmés et les tâches de fond continuent sans attendre ton choix. Le modèle reste celui que tu as réglé.

Le modèle Codestral 2508 quitte le catalogue : un réglage qui le visait passe sur Mistral Large 4.0. Le sélecteur indique la date de retrait de Mistral Large 2512.

Si tu avais enregistré GPT-6 Sol, le chat conserve ce choix. Avec GPT-6.2 Sol ou Astra, le réglage **Auto** laisse le modèle choisir l’effort de raisonnement.

Pour utiliser Claude, choisis **Anthropic**, copie le code d’accès de ton compte Anthropic et renseigne-le dans la mise en route ou dans **Paramètres > Service d’IA**. Tu peux ensuite vérifier la clé et choisir Claude Opus 5.5 ou un autre modèle Claude.

Dans le chat, saisis **/crm** et valide la suggestion pour ouvrir le volet **Clients** sur l’onglet **Pipeline**, sans appel à l’IA. Dans un chat rattaché à un projet, demande « Liste les documents indexés de ce projet » pour connaître le total et voir un aperçu de ses fichiers. Un fichier joint à un échange peut être transmis au modèle sous forme d’extrait.

Quand tu demandes de créer un contact puis une tâche liée, confirme le contact, puis relis et confirme la tâche.

Dès que deux demandes ou plus sont chargées dans la conversation, ouvre **Plan** pour revenir à l’une d’elles. **Charger les messages plus anciens** ajoute les repères précédents.

Dans une conversation enregistrée, ouvre **Plan**, puis choisis **Exporter dans Documents**. Le document contient une section par demande, dans l’ordre du fil, y compris pour les demandes anciennes. Le titre de chaque section reprend le début de la demande. Clique sur **Ouvrir dans Documents** pour modifier la trame.

Si l’export ne se confirme pas, relance-le depuis le plan. THÉRÈSE retrouve le document déjà créé pour les mêmes repères du fil. Dans Documents, en fenêtre étroite, sélectionne une section dans la trame puis fais défiler vers l’éditeur et **Pistes**. La trame affiche les titres des sections sur plusieurs lignes.

Dans la trame d’un document, **Tab** atteint la poignée **Déplacer**, puis le titre de la section. Sur la poignée, appuie sur **Espace**, utilise les flèches pour déplacer la section, puis appuie de nouveau sur **Espace** pour la déposer. **Échap** annule le déplacement. Depuis le titre, **Entrée** ouvre la section dans l’éditeur.

En fenêtre étroite, le titre de la conversation s’affiche sur plusieurs lignes si nécessaire.

Dans une conversation liée à un projet doté d’un dossier local, choisis **Analyser le dossier du projet**. Relis la liste des fichiers lus et ignorés ainsi que le modèle destinataire, puis confirme l’envoi. La réponse peut citer les fichiers utilisés. Si tu annules l’aperçu au clavier, le focus revient à **Analyser le dossier du projet**. Si le service d’analyse est indisponible, ton brouillon reste dans le champ de saisie.

Après l’interruption d’une recherche approfondie, le texte reçu reste dans la conversation. Dans **Travaux**, en bas de la barre de gauche, la recherche s’affiche comme **Arrêté**.

Dans **Travaux**, une réponse du chat terminée garde son statut si tu fermes la fenêtre au moment où elle arrive. Si tu fermes la fenêtre pendant une réponse en cours, le traitement passe à l’état **Arrêté**.

Si ton modèle Ollama local ne prend pas en charge les outils, le chat répond en texte. Choisis un modèle compatible pour lancer des actions depuis le chat.

#### Configurer Synthetic

Dans la mise en route, sélectionne **Synthetic** parmi les services d’IA, garde **Grand modèle texte** ou choisis un autre modèle, puis clique sur **Sauver** et sur **Continuer**. Si THÉRÈSE est déjà configurée, ouvre **Paramètres**, en bas de la barre de gauche, puis **Service d’IA > Autres**, et sélectionne **Synthetic**. Pour obtenir ton code d’accès, connecte-toi sur le site de Synthetic et ouvre **Getting Started** : ta clé apparaît sous **Get Your API Key**. Colle-la dans THÉRÈSE, clique sur **Enregistrer**, puis choisis ton modèle. La présence de la clé dans le coffre et sa validation par le service sont deux états distincts. L’accord de transfert s’applique au service et à l’usage indiqués à l’écran.

Selon Synthetic, les requêtes et réponses de son API sont supprimées après traitement, sauf accord explicite. Synthetic indique que leur contenu ne sert pas à entraîner ses modèles et que les données personnelles sont traitées aux États-Unis. [Politique de confidentialité de Synthetic](https://synthetic.new/policies/privacy)

![Réglages de Synthetic et notice de confidentialité](guide-0.90.1/reglages-synthetic.png)

![Sélecteur des modèles Synthetic avec Kimi K3.1 Pro](guide-0.90.1/selecteur-modeles.png)

**Ce que tu peux tester** :
- Envoyer des messages et observer l'**affichage progressif** (réponse mot par mot)
- Changer de provider/modèle dans **Paramètres** (icône engrenage, en bas de la barre de gauche)
- Les **commandes slash** : tape `/` dans le champ de saisie pour voir la liste
  - `/contact` - Créer un contact
  - `/projet` - Créer un projet
  - `/recherche` - Chercher dans la mémoire
  - `/fichier [chemin]` - Analyser un fichier local
  - `/résumé` - Résumer la conversation en cours
  - `/tâches` - Extraire les tâches de la conversation
  - `/email` - Rédiger un email
  - `/rdv` - Créer un rendez-vous
  - `/aide` - Ce que THÉRÈSE sait faire et comment y accéder, sans IA
  - `/ouvrir email`, `/ouvrir pipeline`, `/ouvrir agenda`... - Ouvrir une vue, sans IA

---

### 2. Mémoire (contacts et projets)

THÉRÈSE retient tes contacts, tes projets et les informations importantes.

Si plusieurs contacts portent le même nom, Thérèse te demande quelle fiche utiliser.

THÉRÈSE demande ton accord avant d’enregistrer une fiche, et la carte d’accord dit exactement ce qui est parti. **Annuler** ne laisse ni message fantôme ni conversation vide dans **Récents**. Elle ne propose pas de carte pour un contact déjà enregistré.

**Ce que tu peux tester** :
- **Ajouter un contact** : clique sur le picto **Clients**, puis sur l’onglet **Contacts** (ou `Cmd+M` sur macOS, `Ctrl+M` sur Windows), puis sur **Nouveau contact**
- **Reprendre ton fichier de clients**. Dans **Clients > Contacts**, clique sur **Importer un tableur**. Vérifie les colonnes et les premières lignes dans l’aperçu. Une colonne comme **Véhicule** rejoint les **Notes** de chaque fiche avec son titre. Tu peux ensuite demander « Quel client a un Kangoo ? ».
- **Ajouter un projet**. Dans la barre de gauche, ouvre **Rubriques > Projets** et clique sur **Nouveau projet**.
- **Mettre à jour un projet**. Dis « Le chantier des Tilleuls est fini » ou « Renomme le projet Tilleuls en Résidence des Tilleuls ». Vérifie le projet et le changement sur la carte avant de cliquer sur **Confirmer**. Dans **Projets**, le chantier fini passe dans **Terminé**. Son budget et ses tâches restent en place.
- **Extraction automatique d'entités** : parle d'une personne ou d'un projet dans le chat, THÉRÈSE détecte les entités et te propose de les sauvegarder (bandeau sous le message)
- **Injection automatique du contexte** : quand tu poses une question sur un contact ou un projet connu, THÉRÈSE injecte les informations pertinentes dans sa réponse
- **Recherche intelligente** : la recherche combine recherche par sens (comprend le contexte, pas seulement les mots exacts) et recherche par mots-clés
- **Périmètre**. Dans l’onglet **Contacts** du volet **Clients**, les filtres **Tout**, **Global**, **Projet** et **Conversation** expliquent dans quelles conversations tu peux retrouver une fiche. Ouvre **Comprendre les périmètres** pour relire les règles.

Pour ouvrir la fiche CRM d’une personne, clique sur le picto **Clients**, puis sur l’onglet **Pipeline**, et sur **Ouvrir la fiche** sur sa carte. Ouvre ensuite **Note après rendez-vous ou appel** pour dicter ou importer un compte rendu audio ou Teams (VTT ou DOCX). Donne un titre à la note et vérifie le jour de l’échange. Relis la synthèse, ajoute une photo ou un croquis si besoin, puis clique sur **Enregistrer la note**. Tu peux confirmer un rappel depuis le même formulaire.

Les exports Teams VTT et DOCX sont lus sur ton poste. L’audio est transcrit sur cet ordinateur quand la voix locale est active. Si tu utilises Groq, THÉRÈSE te demande l’autorisation quand elle manque. Pour un fichier importé, clique ensuite sur **Envoyer à Groq et transcrire**. Chaque synthèse qui utilise un modèle distant demande une confirmation avant d’envoyer la transcription au fournisseur indiqué.

L’historique de la fiche classe les notes datées au jour de l’échange. Sur la même fiche, choisis **Préparer un rendez-vous** pour réunir les coordonnées, les derniers échanges et les documents rattachés, puis copie la page si tu veux la garder.

Dans **Rubriques > Mémoire**, les notes de rendez-vous et le journal se parcourent par groupes de 50. Le bouton **Suivantes** est disponible tant qu’il reste des éléments à consulter.

L’index local de recherche des fiches chiffre les coordonnées. Si la compaction est reportée, THÉRÈSE la retente au prochain lancement.

#### THÉRÈSE Bot

Dans **Paramètres > Sécurité et confidentialité > THÉRÈSE Bot**, ouvre **Gérer l’accès du Bot** pour autoriser la lecture du carnet général sur cet ordinateur et choisir les calendriers consultables. Tu peux aussi autoriser la création de tâches, notes ou brouillons locaux. Il signale quand l’agenda synchronisé ne couvre qu’une partie de la période demandée.

Pour brancher Hermes, sélectionne les droits nécessaires et coche **Séparer les jetons de lecture et d’écriture pour Hermes**. Dans le README du dépôt, la notice **Brancher son agent** décrit un premier essai sur une fiche fictive. Le guichet enregistre la note après ton accord dans la salle.

Dans **Paramètres > Sécurité et confidentialité > Réglages par Hermes**, relis le modèle du chat ou le moteur d’images proposé, applique-le une fois ou autorise Hermes à reprendre ce choix. Le même panneau permet d’annuler un changement et de révoquer la délégation. Si une clé est requise, saisis-la dans THÉRÈSE. Le Studio Images déjà ouvert reprend le moteur par défaut après la fermeture d’une confirmation en cours et conserve ton choix manuel tant qu’il reste disponible.

Le relais de réglages exige un système Unix sur le poste qui exécute THÉRÈSE et Hermes. Le pilote a été essayé sous Linux. Sur Windows, effectue ces changements directement dans les Paramètres de THÉRÈSE.

Retrouve les notes au jour de l’échange dans l’historique des fiches, les tâches dans **Tâches** et les brouillons modifiables dans **Rubriques > Mémoire > Brouillons en cours**. Le journal de Mémoire trace les créations. Le même panneau permet de renouveler les jetons ou de révoquer l’accès. Après une restauration réussie, autorise le Bot à nouveau.

---

### 3. Skills Office (génération de documents)

THÉRÈSE génère des fichiers Office professionnels directement depuis le chat. Les documents Word générés s’ouvrent aussi dans LibreOffice Writer.

Quand le confinement système est disponible, THÉRÈSE peut exécuter le code de mise en forme des documents Office. Si le confinement manque, Word, Excel et PowerPoint passent par leurs gabarits. Les outils Python installés exigent le confinement.

Quand la carte affiche **Créé avec une mise en page standard**, ouvre le fichier téléchargé et vérifie les éléments avancés demandés avant de l’utiliser.

**Formats disponibles** :

| Skill | Format | Description |
|-------|--------|-------------|
| **Document Word** | `.docx` | Rapports, guides, procédures - style Synoptïa |
| **Présentation PPT** | `.pptx` | Slides 16:9 avec dark theme |
| **Tableur Excel** | `.xlsx` | Tableaux avec formules, multi-onglets |

**Comment tester** :
1. Dans la barre de gauche, ouvre **Outils > Word, PowerPoint et Excel** : THÉRÈSE ouvre une nouvelle conversation et prépare la demande dans le champ du message. Tu peux aussi chercher **Produire un document** dans **Rechercher**.
2. Décris le document et son format (Word, PowerPoint ou Excel), puis envoie la demande.
3. Si la carte **Confirmer la création du document** apparaît, vérifie le format et le contenu puis confirme. Dans l’application installée, **Télécharger** ouvre la boîte de dialogue d’enregistrement du fichier généré.

Sur la carte d’un livrable, **Afficher dans le dossier** ouvre le dossier des fichiers générés. Pour choisir où enregistrer une copie, clique sur **Télécharger**.

**Ce qui change en 0.90.2** :
- **Word** : les tableaux deviennent de vrais tableaux Word. Le gras s’affiche sans astérisques et le titre n’apparaît qu’une fois.
- **Excel** : THÉRÈSE vérifie les formules avant d’annoncer un classeur. Un classeur faux n’est jamais annoncé comme prêt : THÉRÈSE le fait corriger, ou te dit en mots simples ce qui ne va pas. Les dates sont de vraies dates, les montants sont en euros, et la TVA et le TTC se calculent par formule, y compris avec plusieurs taux.
- **Taux** : un taux se change comme il est affiché. S’il est écrit « 5 % », tape « 6 % » avec le signe ; s’il est écrit « 5 » sans signe, tape « 6 ».
- **PowerPoint** : la présentation suit le plan que tu as vu dans la conversation, une diapositive par idée, et le texte s’ajuste à la place disponible. Une diapositive **Sources** reprend les pages consultées, avec des liens cliquables. La phrase de fin dit le nombre de diapositives produites.
- Un document demandé sans format précis n’est plus fabriqué en Word sans te le dire.
- Après **Confirmer**, le message qui annonce le fichier apparaît tout de suite dans la conversation, et THÉRÈSE s’en souvient au message suivant.
- Quand tu lui demandes de relire un document, THÉRÈSE ne relit que le dernier document qu’elle a créé dans la conversation.
- Un document joint est lu jusqu’au bout quand le modèle a la place de le lire. Sinon, l’écran dit quelles pages ont été lues. Un PDF n’est lu que sur ses 100 premières pages.

Après une réponse en script à une demande de classeur, écris « génère le fichier ». Si le modèle est indisponible et que tu as déjà le tableau, colle-le sous « Convertis ce tableau en Excel : » pour le convertir localement.

---

### 4. Découvrir les outils de THÉRÈSE

Dans la barre de gauche, déplie **Outils** et choisis **Tout le catalogue** pour afficher **Capacités**. Choisis une rubrique ou utilise la recherche. Par exemple, **Créer et produire** propose **Word, PowerPoint et Excel**, **Images** et **Voix et transcription**. Selon la capacité, THÉRÈSE ouvre l’écran correspondant ou prépare une demande dans le chat.

Dans la barre de gauche, ouvre **Rubriques > Compétences** pour essayer une relance fictive sans modèle ni messagerie, ou pour ouvrir **Mes commandes**.

Dans **Capacités** ou **Rechercher** (la loupe en haut à droite, `Ctrl+K` ou `⌘K`), tape **Outlook**, **Microsoft 365**, **Odoo**, **Gmail** ou **agenda** pour ouvrir la configuration correspondante. Ces connexions sont aussi dans la barre de gauche, sous **Rubriques > Connecteurs**.

Pour quitter **Rechercher** ou **Compétences**, clique sur **Fermer** ou appuie sur Échap. Tu peux rouvrir **Rechercher** avec le même raccourci. Si une liste de **Compétences** ou de **Mes commandes** est indisponible, choisis **Réessayer**. Quand la liste revient, Tab mène au premier exemple, à la première commande ou à **Créer une commande**, selon l’écran.

Chaque exemple s’ouvre sur sa situation fictive. Choisis **Retour aux compétences** pour retrouver la fiche. Dans **Mes commandes**, choisir une commande place le curseur dans sa consigne, que tu peux modifier dans le composeur.

---

### 5. Board de Décision (Cmd+4 / Ctrl+4, ou Cmd+D / Ctrl+D)

Pour tes décisions stratégiques, convoque un **board de 5 conseillers IA**. Chaque conseiller a une personnalité et un angle d'analyse distincts :

| Conseiller | Rôle | Fournisseur suggéré |
|------------|------|-----------------|
| L'Analyste | Données, chiffres, ROI, métriques | Anthropic (Claude) |
| Le Stratège | Vision long terme, positionnement | OpenAI (GPT) |
| L’Avocat du Diable | Contre-arguments, risques | xAI (Grok) |
| Le Pragmatique | Faisabilité, actions concrètes | Mistral |
| Le Visionnaire | Innovation, tendances futures | Gemini |

Une seule clé d’IA suffit. Quand la clé de ton service principal est saisie, il prend par défaut les cinq conseillers. Sinon, chaque conseiller prend le fournisseur suggéré dans le tableau si sa clé est saisie, ou un autre parmi tes clés. Tu changes un conseiller d’un clic. Chaque conseiller se règle sur un fournisseur **et un modèle** : tu peux, par exemple, confier cinq modèles différents de Synthetic à tes cinq conseillers. La liste des modèles de Synthetic est celle du service, comme dans la conversation. Si un modèle choisi n’est plus proposé, le conseiller reçoit le premier modèle de la liste et l’écran le dit en une phrase. Ton choix reste gardé pour le jour où le modèle revient.

**Choisir entre un débat et un avis rapide**

1. Ouvre **Décision** en haut à droite (`Cmd+4` ou `Cmd+D` sur macOS, `Ctrl+4` ou `Ctrl+D` sur Windows). Si ton service principal est le forfait ChatGPT, sélectionne d’abord un service avec clé ou Ollama dans **Paramètres > Service d’IA**.
2. Dans **Question stratégique**, écris par exemple « Faut-il ouvrir notre atelier le samedi matin ? ». Ajoute du contexte si besoin et choisis **Cloud** ou **Souverain**. Vérifie le modèle de chaque conseiller.
3. Pour intervenir dans la discussion, clique sur **Préparer le débat**. Thérèse anime un tour de table puis deux relances en Cloud ou une seule en local. Pour obtenir cinq avis et une synthèse en un tour, choisis **Préparer la délibération** sous **Avis rapide**.
4. Relis la question et les destinataires. **Annuler** te ramène à ta saisie. **Confirmer et lancer** démarre le format choisi.

![Qui reçoit la question, avec un fournisseur et un modèle par conseiller](guide-0.90.2/board-modeles.png)

**Pendant le débat**

Clique sur une place pour consulter la fiche du conseiller et son coût cumulé. Pour lui poser une question, écris par exemple « L’Avocat du diable, quel risque avons-nous oublié ? » dans **Intervenir dans le débat**, puis clique sur **Envoyer**. Si un conseiller manque un tour, Thérèse le signale et poursuit avec les autres.

**Continuer en arrière-plan** masque le volet. Clique sur **Board en arrière-plan** pour retrouver la discussion. **Arrêter le débat** interrompt les échanges et garde le fil. À la fin d’un débat complet, lis les points d’accord, les divergences et la recommandation de Thérèse. Un Avis rapide interrompu ne crée pas de décision partielle.

En Cloud, si tu n’as saisi aucune clé d’IA, l’écran le dit et propose **Ouvrir Paramètres > Service d’IA**. Si la clé d’un conseiller n’est plus saisie, l’écran le signale et te demande de choisir un autre fournisseur.

L'historique des décisions est sauvegardé et consultable sous **Décisions précédentes**.

**Ce que couvre ton accord**

Pour **Avis rapide**, la carte récapitule la question et les destinataires. En Cloud, les cinq avis et leur synthèse peuvent consommer jusqu’à six appels. Une place affichée au **tarif inconnu** peut entraîner des frais que les plafonds du jour et du mois ne comptent pas.

Pour un **débat Cloud**, tu confirmes chaque débat séparément, même si tu as autorisé le Board dans **Sécurité et confidentialité**. Vérifie les services et les modèles de Thérèse et des cinq conseillers avant de confirmer. Chacun peut recevoir ta question, le contexte et le profil utiles, les résultats de la recherche web effectuée avant le tour de table si elle est active, les autres avis et tes interventions. L’accord couvre jusqu’à 25 appels, secondes chances comprises. Il prend fin avec le débat. En mode **souverain**, Ollama travaille sur cette machine, sans recherche web ni passage au Cloud. Le débat court comporte une relance et 11 appels au plus.

**Retrouver un débat**

Dans **Décisions précédentes**, ouvre la question. Le fil reste consultable après un arrêt ou une interruption. Choisis **Exporter en Markdown** pour garder une copie du débat, y compris les interventions, le coût et le motif de fin. Vérifie son contenu avant de transmettre le fichier.

**Régler les plafonds du débat**

Ouvre **Paramètres > Service d’IA > Plafonds du débat**. En mode Contributeur, ouvre **Avancé > Limites & Consommation > Plafonds du débat**.

- En Cloud, le plafond du débat est fixé au départ à **3 $**. Chaque appel est compté après sa réponse. Le dernier peut donc dépasser le plafond. Les plafonds du jour et du mois s’appliquent aussi. Si tu vois **tarif inconnu**, les frais de ce modèle ne sont pas inclus dans le total ni dans ces plafonds.
- En Cloud comme en local, les durées initiales sont de **900 secondes** pour le débat (15 minutes) et **210 secondes** pour une réplique (3 minutes 30). Si ton ordinateur met plus de temps à répondre, tu peux augmenter les durées locales sans changer celles du Cloud. Ollama en local ne consomme aucun crédit Cloud.

Clique sur **Enregistrer les plafonds**. Tes réglages s’appliqueront au prochain débat.

---

### 6. Calculateurs financiers et décisionnels

Ouvre **Outils > Calculateurs** dans la barre de gauche. Ces calculateurs aident à la prise de décision chiffrée :

| Calculateur | Formule | Usage |
|-------------|---------|-------|
| **ROI** | (Gain - Investissement) / Investissement x 100 | Évaluer le rendement d'un investissement |
| **ICE** | Impact x Confidence x Ease | Prioriser des idées/tâches (score 1-10 par critère) |
| **RICE** | (Reach x Impact x Confidence%) / Effort | Prioriser des fonctionnalités produit |
| **VAN** | -Investissement + somme(CF / (1+r)^t) | Valeur actuelle nette d'un projet |
| **Seuil** | Coûts fixes / (Prix - Coût variable) | Seuil de rentabilité en unités |

Chaque calculateur retourne le résultat chiffré et une **interprétation en français**.

---

### 7. Recherche Web

THÉRÈSE peut chercher des informations sur le web pour répondre à tes questions. Les modèles Gemini compatibles utilisent la recherche Google intégrée. Pour les autres services d’IA, l’outil de recherche utilise Brave Search si tu as renseigné sa clé, SearXNG si tu as configuré son adresse, ou DuckDuckGo par défaut.

**Activation**. Ouvre **Paramètres > Services > Recherche Web**. Dans la barre de gauche, **Outils > Recherche web** prépare une demande de recherche dans le chat.

Plusieurs recherches d’un même tour tiennent dans une seule carte, avec la liste des requêtes. Après une recherche que tu as confirmée, THÉRÈSE va au bout de ta demande : par exemple, elle prépare la présentation demandée au lieu de s’arrêter aux résultats.

**Ce que tu peux tester** : pose une question d'actualité (ex: "Quelles sont les dernières annonces d'Apple ?") et observe THÉRÈSE chercher sur le web avant de répondre.

---

### 8. Transcription vocale (dictée)

Dicte tes messages au lieu de les taper. Pour transcrire sur ton ordinateur, ouvre **Paramètres > Sécurité et confidentialité > Voix locale souveraine**. Active la voix locale, puis active **Utiliser pour le micro**. Pour transcrire un fichier audio, ouvre **Outils > Voix et transcription** dans la barre de gauche.

Pour utiliser plutôt Groq Whisper en ligne, renseigne ton code d’accès dans **Paramètres > Services > Transcription vocale**. [Console Groq](https://console.groq.com)

**Comment tester** :
1. Clique sur le bouton **micro** à droite du champ de saisie
2. Parle (le bouton pulse en rouge pendant l'enregistrement)
3. Clique à nouveau pour arrêter
4. Le texte transcrit apparaît dans le champ de saisie

Au premier enregistrement, autorise l’accès au micro quand le système ou le navigateur te le demande.

Dans le chat, **Ctrl + Maj + F8** démarre ou arrête la dictée locale. Relis le texte dans le champ du message avant de l’envoyer. Sous une réponse terminée, choisis **Écouter**, puis **Arrêter** pour interrompre la lecture. Changer de conversation arrête aussi le son. Si la voix manque, active-la dans **Paramètres > Sécurité et confidentialité > Voix locale souveraine**.

---

### 9. Génération d'images

Le **Studio Images** propose trois moteurs. Un moteur **configuré** a une clé enregistrée. Le modèle peut tout de même être indisponible.

| Moteur | Modèle | Formats | Clé API |
|----------|--------|---------|---------|
| **GPT Image 2** | gpt-image-2 | Carré, Paysage, Portrait | Clé OpenAI (séparée de celle du LLM) |
| **Nano Banana 2** | gemini-3.1-flash-image-preview | Carré, Paysage, Portrait | Clé Gemini (séparée de celle du LLM) |
| **Fal Flux Pro** | Flux Pro v1.1 | Carré, Paysage, Portrait | Clé Fal |

**Comment tester** :
1. Dans la barre de gauche, ouvre **Outils > Images** : le **Studio Images** s’ouvre à droite.
2. Décris l’image, choisis le moteur, le format et la qualité, clique sur **Préparer la génération**, puis sur **Confirmer et générer**.
3. Dans l’historique, sélectionne l’image et clique sur **Enregistrer**.

Si un modèle est indisponible, choisis un autre moteur, clique sur **Préparer la génération**, vérifie le moteur et la description, puis clique sur **Confirmer et générer** si tu es d’accord. Si le téléchargement de l’image échoue, vérifie d’abord tes crédits chez le fournisseur. La génération peut déjà avoir été facturée.

**Configuration**. Ouvre **Paramètres > Services > Génération d’images**. Les codes d’accès des images sont distincts de ceux du chat.

---

### 10. Connecteurs

Dans la barre de gauche, ouvre **Rubriques > Connecteurs > Vue d’ensemble** (ou **Paramètres > Connecteurs**) pour retrouver **Fichiers**, **Outlook**, **Agenda** et **Odoo**. La fiche de chaque service indique son état et ouvre ses réglages. La fiche **Fichiers** indique le périmètre que Thérèse a vérifié auprès du processus actif. Le chemin reste lisible sur une fenêtre étroite.

Si la fiche **Fichiers** indique **Accès indisponible**, ouvre ses détails et clique sur **Démarrer**. Le dossier autorisé réapparaît après vérification.

Si **Dossier à vérifier** apparaît ou si le moteur local se coupe, laisse la fiche ouverte. THÉRÈSE réessaie et actualise les accès, les comptes et les agendas enregistrés quand le moteur répond de nouveau. Si le message persiste, rouvre **Connecteurs**. Dans la fiche Outlook, Tab mène de **Vérifier l’accès** à **Configurer Outlook** après un refus.

Déplie la fiche d’un connecteur pour l’arrêter, le redémarrer ou demander sa suppression. Les boutons se répartissent sur plusieurs lignes dans une fenêtre étroite. Au clavier, après **Arrêter** ou **Démarrer**, continue avec Tab dans la même fiche.

Dans le **Catalogue des connecteurs**, retrouve aussi les préréglages MCP, dont le connecteur **Odoo**. La **Configuration avancée** donne accès aux détails et à l’ajout manuel, qui accepte des variables (un nom et une valeur masquée).

Pendant l’installation au clavier, le focus reste sur la carte. Après une installation ou une suppression confirmée, le focus revient au catalogue si tu es resté sur l’action. Tu peux continuer avec Tab.

Les préréglages npm proposés dans le catalogue, et celui d’Odoo, utilisent chacun une version précise. Le catalogue propose 15 préréglages dans 7 catégories.

| Catégorie | Préréglages |
|-----------|-------------|
| **Essentiels** | Filesystem, Fetch, Time |
| **Productivité** | Todoist, Trello |
| **Recherche** | Brave Search, Perplexity |
| **CRM et ventes** | HubSpot CRM, Pipedrive, Odoo |
| **Finance** | Stripe |
| **Communication** | WhatsApp Business |
| **Avancé** | Sequential Thinking, Slack, Playwright |

**Odoo** branche ton Odoo par le serveur `mcp-server-odoo`, lancé par uv (à installer sur ton poste, il fournit `uvx`). Le premier lancement télécharge le serveur Odoo. Pour ouvrir directement le catalogue sur ce connecteur, saisis Odoo dans **Rechercher** et choisis **Odoo, connecteur complet**. Après **Installer**, la fenêtre **Configuration Odoo** propose deux choix sous **Ton Odoo** : **Mon Odoo a le module « MCP Server »** ou **Mon Odoo n’a pas ce module**, avec une phrase d’aide sous chaque champ. Côté Odoo, en version 16 ou plus, ton administrateur installe d’abord le module **MCP Server**, y active les données que THÉRÈSE pourra voir et ajoute l’utilisateur de la clé au groupe **MCP User**. THÉRÈSE te demande ensuite trois réglages : l’adresse de ton Odoo, le nom de la base et une clé API créée sur la fiche de cet utilisateur (sur Odoo 20, avec la portée « rpc »). Elle agit avec les droits de cet utilisateur, dans la limite de ce que le module autorise, et te demande ton accord avant chaque appel. La carte se lit en une phrase, et le résultat s’affiche en fiche ou en liste courte, en français. Ce résultat n’est pas relu par le modèle au message suivant : pour enchaîner, redonne le nom de la fiche dans ta nouvelle demande. Si ton Odoo n’a pas le module, choisis **Mon Odoo n’a pas ce module** dans la fenêtre **Configuration Odoo** : THÉRÈSE demande en plus l’identifiant de connexion de l’utilisateur de la clé et se connecte en lecture seule, sans rien pouvoir créer, modifier ni supprimer. Dans les deux cas, THÉRÈSE voit tout ce que cet utilisateur voit dans Odoo, factures comprises selon ses droits : pour limiter, crée un utilisateur dédié. À l’installation, THÉRÈSE vérifie la connexion et la fiche du connecteur affiche **Connecté en tant que** suivi du nom de l’utilisateur. Si Odoo refuse la connexion, la fiche dit pourquoi (adresse injoignable, clé, identifiant ou base refusés, module absent) et garde le message d’origine sous **Détail technique**.

![Fenêtre Configuration Odoo avec les deux choix sous Ton Odoo](guide-0.90.2/odoo-deux-choix.png)

**Comment tester** :
1. Ouvre **Paramètres > Connecteurs > Catalogue des connecteurs**.
2. Choisis un préréglage et renseigne les paramètres demandés.
3. Démarre la connexion.
4. Dans le chat, le modèle peut utiliser les outils de la connexion. Confirme les actions pour lesquelles THÉRÈSE te demande un accord.

**Sécurité** : les codes d'accès (clés API) des connexions externes sont protégés par un chiffrement avancé et stockés localement sur ta machine. Sur macOS, la protection est renforcée par le trousseau de sécurité macOS (Keychain).

---

### 11. CRM Sync (synchronisation Google Sheets)

THÉRÈSE peut synchroniser tes données CRM depuis un Google Sheets.

**Ce qui est synchronisé** :
- **Clients** : ID, Nom, Entreprise, Email, Téléphone, Source, Stage, Score, Tags
- **Projets** : ID, Client lié, Nom, Description, Statut, Budget
- **Livrables** : ID, Projet lié, Titre, Description, Statut, Date d'échéance

**Configuration**. Active le **Mode Contributeur** dans Paramètres. Ouvre **Avancé > Synchronisation CRM**, puis renseigne l’identifiant du tableur.

---

### 12. Espace de travail

**Mail**, **Agenda**, **Clients** et **Fichiers** s’ouvrent dans le volet, par les pictos du haut. **Tâches** et **Devis et factures** s’ouvrent depuis **Rubriques**, dans la barre de gauche. Utilise **Retour** pour retrouver l’écran depuis lequel tu as ouvert une page.

| Panneau | Raccourci macOS | Raccourci Windows | Description |
|---------|----------------|-------------------|-------------|
| **Mail** (volet) | `Cmd+1` ou `Cmd+E` | `Ctrl+1` ou `Ctrl+E` | Gmail, Microsoft 365, Outlook.com et IMAP/SMTP |
| **Agenda** (volet) | `Cmd+2` ou `Cmd+Shift+C` | `Ctrl+2` ou `Ctrl+Shift+C` | Agenda local, Google Calendar, Microsoft 365, Outlook.com et CalDAV |
| **Clients** (volet) | `Cmd+3`, ou `Cmd+P` pour le Pipeline | `Ctrl+3`, ou `Ctrl+P` pour le Pipeline | Pipeline, Contacts, Activités et Pont Odoo |
| **Tâches** (Rubriques) | `Cmd+T` | `Ctrl+T` | Kanban de tâches |
| **Devis et factures** (Rubriques) | `Cmd+I` | `Ctrl+I` | Gestion des devis et factures |

Les données de ces modules sont sauvegardées sur cet ordinateur.

**Choisir où inscrire tes rendez-vous.** Si tu as plusieurs agendas, ouvre **Agenda**, sélectionne celui que tu veux utiliser et coche **Par défaut pour les rendez-vous du fil**. Tu peux ensuite consulter un autre agenda. Le formulaire manuel suit l’agenda affiché. Dans la conversation, précise le nom d’un autre agenda pour y inscrire ce rendez-vous seulement. Vérifie le jour, l’heure et l’agenda sur la carte avant de confirmer.

Si une liste de **Tâches** est vide après un filtre, sélectionne **Réinitialiser** pour retrouver la liste complète. Dans le chat, la confirmation du premier rendez-vous local peut aussi créer **Mon calendrier** si aucun agenda n’existe.

Dans le composeur, **Joindre des fichiers** accepte jusqu’à 25 Mo au total. Le composeur affiche le poids des pièces, que tu peux conserver dans un brouillon.

**Lire une pièce reçue sans l’enregistrer.** Ouvre le message dans **Mail**, puis demande dans la conversation « Qu’y a-t-il dans la pièce jointe ? ». S’il y en a plusieurs, précise le nom du fichier. Pour transmettre son texte au service d’IA, THÉRÈSE te demande l’accord « documents » si tu ne l’as pas déjà donné pour ce service.

**Garder une copie.** Dans le message reçu, clique sur **Enregistrer** à côté de la pièce. Sur ordinateur, THÉRÈSE te propose le dossier **Documents**. Tu peux choisir un autre emplacement ou annuler.

Pour répondre à un mail avec l’IA, clique sur le picto **Mail** (`Ctrl+1`, `⌘1` sur Mac), ouvre le message, puis clique sur **Générer un brouillon de réponse**. Le modèle qui va rédiger s’affiche à côté du bouton. Dans **Ce que je veux répondre**, écris ou dicte les faits et le geste attendu, puis clique sur **Générer**. Relis et corrige le brouillon, puis clique sur **Utiliser** pour le reprendre dans l’onglet **Rédaction**. Vérifie le compte d’envoi et le destinataire avant de cliquer sur **Envoyer**, puis confirme l’envoi. La dictée est disponible quand la voix locale est active.

Pour écrire un nouveau mail avec l’IA, clique sur **Nouveau message** dans le volet **Mail**, puis sur **Rédiger avec Thérèse** : la fenêtre **Brouillon du mail** s’ouvre. Dans **Ce que je veux écrire**, tape ou dicte ce que tu veux dire, choisis le **Ton** (Formel, Amical ou Neutre) et la **Longueur** (Court, Moyen ou Détaillé), puis clique sur **Générer**. THÉRÈSE propose un objet et un texte que tu modifies à ta guise. Clique sur **Utiliser** pour les reprendre dans le message. Rien ne part sans toi. Si le destinataire est dans **Clients**, sa fiche sert de contexte.

![Fenêtre Brouillon du mail, avec la consigne, le ton et la longueur](guide-0.90.2/rediger-avec-therese.png)

Après **Confirmer et envoyer**, un reçu te dit si THÉRÈSE a retrouvé le mail dans tes messages envoyés. Si le serveur l’a déjà renvoyé, le reçu l’indique. Ce constat ne dit pas que ton destinataire l’a lu.

**Écrire à tous tes clients.** Dans la conversation, demande « Préviens tous mes clients que l’atelier sera fermé vendredi ».
Une seule carte indique le nombre d’adresses distinctes en copie cachée dans le carnet de ce fil.
Chaque adresse reste invisible aux autres clients. Clique sur **Vérifier les adresses** pour voir la liste
et les clients sans adresse valide. Relis le compte d’envoi, l’objet et le texte avant de confirmer.
Si le serveur ne refuse qu’une partie des destinataires, vérifie les adresses refusées sur le reçu
pour éviter de renvoyer le message à ceux qui l’ont déjà reçu.

**Attendre une réponse.** Sur ce reçu, choisis une date sous **Me prévenir si je n’ai pas de réponse avant**. Tu peux aussi écrire « Préviens-moi si je n’ai pas de réponse vendredi » dans une conversation, ou ouvrir **En attente** dans le volet **Mail** et cliquer sur **Suivre un mail envoyé**. À la date choisie, à 9 h, THÉRÈSE cherche une réponse dans ta boîte, en lecture seule. Si rien n’est arrivé, elle te prévient et l’accueil affiche le mail. **Relire la relance** ouvre un brouillon qui rappelle l’objet et la date : tu le corriges, puis tu confirmes l’envoi. Une relance ne part jamais seule, et THÉRÈSE la refuse si une réponse vient d’arriver. **Attendre encore** choisit une autre date, **Ne plus suivre** arrête le suivi. Tout reste sur ton ordinateur. THÉRÈSE fermée à la date prévue regarde ta boîte à l’ouverture suivante.

Pour être rappelé chaque jour de tous les mails sans réponse, coche **Activer le rendez-vous courrier** dans **En attente**. **Paramètres du rappel** règle ensuite l’heure locale et le délai après un envoi. THÉRÈSE distingue **Envoyés sans réponse** et **Reçus auxquels répondre**. Clique sur **Traité** pour retirer une ligne du suivi ou sur **Préparer la relance** pour relire le brouillon avant de confirmer l’envoi dans le composeur.

Dans le volet **Mail**, ouvre un message et clique sur **Répondre** : l’onglet **Rédaction** s’ouvre. Dans **Compte d’envoi**, choisis l’adresse du compte connecté qui doit répondre. Tu peux choisir un **Modèle de réponse** pour un devis, une demande d’informations ou un suivi de dossier. Clique sur **Insérer le modèle**, puis adapte le texte dans le brouillon. Clique sur **Envoyer**, relis l’adresse d’envoi, les destinataires et le message, puis clique sur **Confirmer et envoyer**. Avec **Répondre à tous**, vérifie aussi les personnes en copie.

Si la connexion se coupe avant la confirmation d’un courriel, clique sur **Vérifier dans mes messages envoyés** avant de lancer un nouvel envoi. Un courriel peut avoir été remis même si sa copie IMAP dans **Envoyés** manque.

Depuis le lecteur, choisis **Exporter le message** pour enregistrer un ZIP contenant le courriel et ses pièces jointes. Extrais le ZIP puis ouvre `message.html` dans le dossier portant la date de l’export. Si la copie complète ne peut pas être vérifiée, THÉRÈSE demande de réessayer. En fenêtre étroite, le message s’ouvre sur toute la largeur. Revenir à la liste replace le focus du clavier sur le message que tu lisais, ou sur la recherche s’il a disparu.

Dans **Pièces jointes**, si le nom du fichier est réservé sous Windows, THÉRÈSE ajoute un tiret bas au nom proposé à l’enregistrement.

Quand plusieurs boîtes sont connectées, ouvre **Suggestions de tri** dans le volet **Mail** et choisis les boîtes à comparer. Relis le motif et le compte d’envoi avant de valider la priorité ou de préparer une réponse. Attends la confirmation de la priorité avant de fermer les suggestions.

Pour rouvrir un ancien brouillon référencé dans plusieurs boîtes, ouvre **Rubriques > Mémoire > Brouillons en cours** et choisis la ligne de la bonne boîte. Vérifie l’adresse du compte dans la confirmation avant d’envoyer. Lorsqu’un ancien courriel IMAP omet sa date d’envoi, THÉRÈSE affiche la date du serveur si elle est disponible.

Quand tu reviens du volet **Mail** à la carte **Messages reçus**, la carte affiche la boîte que tu as sélectionnée.

Pour brancher Outlook, ouvre dans la barre de gauche **Rubriques > Connecteurs > Connecter Outlook**, ou saisis Outlook dans **Rechercher** et choisis **Connecter Outlook**. Dans le volet **Mail**, **Configurer un compte** ou **Ajouter un compte**, puis **Microsoft 365 et Outlook.com**, mène au même réglage. Les trois cartes de **Ajouter un compte** (**Gmail OAuth**, **Microsoft 365 et Outlook.com**, **SMTP / IMAP classique**) ont la même forme et chacune son picto. Renseigne l’**ID d’application (client)** de l’inscription Entra.

Si l’application est réservée à ton entreprise, renseigne aussi **Identifiant d’organisation (facultatif)** avant d’ouvrir la connexion. Dans Microsoft Entra, ouvre **Entra ID > Inscriptions d’applications**, choisis l’application et ouvre **Vue d’ensemble**. Copie l’**ID de l’annuaire (locataire)** dans ce champ. Si une autre personne gère Microsoft 365 pour ton entreprise, elle peut te donner les deux identifiants. Pour un compte Outlook.com personnel, laisse l’identifiant d’organisation vide. [Emplacement des identifiants dans Microsoft Entra](https://learn.microsoft.com/fr-fr/entra/identity-platform/howto-create-service-principal-portal)

Clique sur **Ouvrir la connexion Microsoft** et autorise ton compte Microsoft dans le navigateur. Dans THÉRÈSE, vérifie l’adresse sous **Compte connecté**, puis clique sur **Terminer** pour ouvrir le volet **Mail**. Tu peux alors lire, rechercher, préparer et envoyer tes messages, avec leurs pièces jointes.

Si le navigateur affiche **AADSTS50194**, reviens dans THÉRÈSE, clique sur **Modifier les identifiants** et renseigne l’identifiant d’organisation. Quand un diagnostic s’affiche dans THÉRÈSE, lis le code, la raison et le geste indiqué. **Copier le diagnostic** place ces trois éléments dans le presse-papiers. [Codes et raisons des refus Microsoft](https://learn.microsoft.com/en-us/entra/identity-platform/reference-error-codes)

Pour une boîte IMAP, demande par exemple dans le chat « Lis les e-mails dont le sujet contient le mot moulin ». Si ton serveur refuse une recherche avec des accents, essaie un terme sans accent ou demande à afficher les messages récents.

Dans l’inscription de ton application Entra, ouvre **Manifeste** et, au format Microsoft Graph, ajoute l’adresse de retour affichée par THÉRÈSE (`http://127.0.0.1:17293/api/email/microsoft/callback`) à la liste `publicClient.redirectUris`. Les autorisations déléguées demandées sont `User.Read`, `Mail.ReadWrite`, `Mail.Send`, `Calendars.ReadWrite` et `offline_access`, sans secret client. Dans THÉRÈSE, déplie **Préparer l’application dans Microsoft Entra** pour retrouver l’adresse de retour.

Si **Charger la suite** apparaît pendant une recherche Outlook, utilise cette commande pour parcourir les résultats suivants. En volet étroit, l’objet et les adresses continuent sur plusieurs lignes dans Outlook et IMAP.

Si une mise à la corbeille est refusée, le message reste dans la boîte. Pour un compte Gmail expiré, le volet **Mail** propose de reconnecter le compte concerné. Si THÉRÈSE attend l’accès au trousseau, autorise-le dans ton système, puis relance le moteur local ou réessaie l’ajout de ton compte IMAP.

Dans le volet **Mail**, ouvre un message contenant une invitation iCalendar (.ics). Dans **Pièces jointes**, clique sur **Voir l’invitation**. Vérifie le rendez-vous et ses horaires, choisis dans **Agenda local** si plusieurs agendas sont proposés, puis clique sur **Ajouter à l’agenda**. En l’absence d’agenda local, l’ajout crée **Mon calendrier**. Si tu ajoutes de nouveau la même invitation au même agenda, THÉRÈSE te signale que le rendez-vous y figure déjà. Elle affiche un message si l’agenda local ne peut pas conserver les horaires, par exemple pour une série horaire dans un autre fuseau que celui de Paris.

Dans le volet **Agenda** (picto **Agenda**, `Ctrl+2` ou `⌘2` sur Mac), sélectionne ton adresse Microsoft 365 ou Outlook.com dans **Compte de l’agenda** si ce menu apparaît, puis ton calendrier dans **Agenda affiché**, pour consulter les calendriers et gérer les rendez-vous ponctuels. Pour une série que THÉRÈSE ne peut pas modifier, ouvre Outlook.

**Déplacer un rendez-vous qui se répète.** Dis « Décale la réunion du lundi à 11 h ». Sur la carte, vérifie le jour et l’agenda. Choisis **Ce jour seulement** ou, si la carte le propose, **Toute la série**. Ce dernier choix inclut les dates passées. Dans l’agenda local, les dates déjà modifiées séparément restent à part. Clique sur **Confirmer** après avoir vérifié ton choix.

**Rouvrir une tâche terminée.** Dis « Remets la tâche Appeler la scierie à faire ». Vérifie la tâche et son échéance sur la carte, puis confirme. La tâche retrouve son état **À faire** avec la même échéance.

Dans le volet **Agenda**, active **Échéances et relances** pour les voir avec tes rendez-vous. Ouvre une entrée pour retrouver sa tâche, sa relance ou sa fiche d’origine.

Si Outlook demande une reconnexion, le sélecteur d’Agenda te donne toujours accès aux calendriers locaux et CalDAV.

Si Google Calendar demande une reconnexion, suis la demande du compte concerné. Les erreurs des calendriers locaux, CalDAV et Outlook gardent leur propre message.

Dans **Paramètres > Connecteurs**, ouvre **Configurer l’agenda** avec Entrée ou Espace. Le lecteur d’écran annonce l’état du volet, et Tab accède aux réglages quand il est ouvert.

Dans la fiche **Agenda** de Connecteurs, **Tester la connexion** vérifie les paramètres CalDAV saisis. **Enregistrer** relance la découverte et indique combien de calendriers ont été importés ou le motif du refus. Pendant l’attente, tu peux continuer avec Tab. Les calendriers enregistrés apparaissent dans la fiche après la relecture du profil. Si l’Agenda affiche des rendez-vous conservés après un refus CalDAV ou signale une erreur de lecture ou de synchronisation, choisis **Brancher un agenda** pour vérifier les réglages, puis **Réessayer**.

Dans **Mon calendrier**, tu peux renommer un rendez-vous importé avec une seule heure. Vérifie le titre et l’horaire conservé dans l’aperçu, puis confirme.

Dans la barre de gauche, ouvre **Rubriques > Connecteurs > Connecter Odoo**, ou saisis Odoo dans **Rechercher** et choisis **Connecter Odoo** : THÉRÈSE ouvre le volet **Clients** sur l’onglet **Pont Odoo**. Renseigne l’adresse HTTPS de ton serveur Odoo 19 avec accès à l’API externe, ta clé API et la base si nécessaire. Saisis le nom ou l’adresse mail du client, clique sur **Rechercher dans Odoo**, sélectionne la fiche, puis clique sur **Consulter la fiche Odoo**. La fiche est en lecture seule. Elle affiche les coordonnées et, si Odoo les a renseignés, l’entreprise, la fonction, la référence et l’adresse postale.

Le **Pont Odoo** ne vaut que pour Odoo 19. Pour une autre version, branche le connecteur complet **Odoo** du **Catalogue des connecteurs** (section 10).

Si la recherche échoue, vérifie l’adresse du serveur, le nom de la base et la version d’Odoo avec ton administrateur.

Quand le bouton **Rechercher dans Odoo** a le focus, appuie sur **Tab** pour atteindre le premier résultat dès qu’il est affiché.

Pour ajouter une note ou une opportunité, choisis le type dans **Écriture à préparer**, saisis le texte, puis clique sur **Relire avant envoi**. Vérifie le serveur, la base, le client et le texte. Clique sur **Annuler l’envoi** pour revenir au brouillon ou sur **Confirmer l’envoi à Odoo**. Une fois l’écriture enregistrée, THÉRÈSE affiche son numéro. Odoo peut notifier les abonnés internes de la fiche quand tu ajoutes une note.

**Retoucher un fichier joint.** Joins ton fichier Word, Excel ou PowerPoint, puis précise ce qui doit changer.
Dans Excel, essaie « Colore seulement les en-têtes en bleu ». Pour garder une partie des couleurs,
demande « Tout en vert, sauf les titres ». Tu peux aussi demander « Mets un fond bleu nuit »
ou « Écris plus gros ». Relis la carte puis vérifie la copie, surtout la pagination de Word.
Dans Excel, le fond change sur les cellules remplies qui n’avaient pas de fond.
Dans PowerPoint, la taille du texte dépend de la place dans chaque forme.

**Reprendre une affiche Word.** Dans la même conversation, demande « Écris bien plus gros, je veux le lire de loin ».
Si THÉRÈSE reconnaît l’affiche et peut mesurer son titre, la carte indique sa taille en points avant la copie.
Le reçu compare les deux fichiers. Sur une page déjà pleine, la taille peut rester inchangée.
Si THÉRÈSE ne peut pas mesurer le titre de la copie, elle te le signale.

**Mettre ton logo sur tes documents.** Dans **Paramètres > Profil**, clique sur **Choisir un logo**.
Choisis une image PNG ou JPEG de 5 Mo et 12 millions de pixels au maximum. Vérifie l’aperçu,
puis clique sur **Enregistrer**. Le logo apparaît sur tes devis et factures en PDF et sur
les nouveaux fichiers Word, Excel et PowerPoint. Les pièces déjà émises et les fichiers
que tu joins pour les retoucher gardent leur logo d’origine. Pour remplacer ou enlever le logo,
clique sur **Changer le logo** ou **Retirer le logo**, puis sur **Enregistrer**.

**Reprendre ta numérotation.** Tu peux choisir ton premier numéro avant la première émission de chaque année.
Si tu reprends une série après le numéro 41, dis « Commence mes factures au numéro 42 ».
Tu peux aussi ouvrir **Devis et factures > Premier numéro de facture**, saisir 42 et cliquer sur **Vérifier le numéro**.
Relis l’année et le numéro sur la carte avant de cliquer sur **Confirmer ce numéro**.
Ce choix est définitif pour l’année indiquée. Il ne crée aucune facture et ne change pas la série des devis.

**Recevoir un virement.** Dans **Paramètres > Profil**, remplis **IBAN pour les virements (facultatif)**,
puis clique sur **Enregistrer**. THÉRÈSE vérifie le format et la clé de contrôle sur ton poste.
Vérifie toi-même le compte et son titulaire sur ton relevé bancaire.
L’IBAN figure sur tes prochaines factures. Les devis et les avoirs ne le reprennent pas.
Pour le changer ou le retirer, modifie ou vide le champ, puis clique sur **Enregistrer**.
Les factures déjà émises gardent les coordonnées qu’elles portaient à l’émission.

**Facturer après un acompte.** Sur le devis, demande « Facture 30 % d’acompte sur ce devis ».
Vérifie la carte, confirme le brouillon puis émets la facture d’acompte.
Une fois l’acompte émis, dis « Facture le solde » ou ouvre le devis et clique sur **Facturer le solde**.
Avant de confirmer, vérifie le numéro de l’acompte, les déductions par taux de TVA et le total.
THÉRÈSE déduit le montant facturé. Si tu n’as encaissé qu’une partie de l’acompte,
la somme à recevoir sur cette première facture reste indiquée séparément.
La confirmation prépare le brouillon de solde. Tu choisis ensuite quand l’émettre.

**Corriger un brouillon de devis ou de facture.** Dans la conversation où tu viens de le créer,
écris « Ajoute 10 % de remise ». Tu peux aussi demander deux changements en une fois.
« Mets huit vélos et retire la livraison » regroupe les deux sur une seule carte.
Dans un autre fil, indique la référence de la pièce.
Vérifie le client, les lignes et les totaux avant et après sur la carte. Clique sur **Confirmer**
pour modifier le même brouillon, ou sur **Annuler** pour le garder tel quel.
La correction ne déclenche ni émission ni envoi. Pour corriger une facture déjà émise, demande un avoir.

**Générer un devis en PDF**. Ouvre **Rubriques > Devis et factures**, enregistre ton
brouillon, puis repère le bouton **PDF** sur sa ligne. Les mentions manquantes
s’affichent près du bouton. Complète celles de l’émetteur dans
**Paramètres > Profil** et celles du destinataire dans le brouillon.

**Envoyer le PDF par mail.** Si tu demandes de créer une facture et de l’envoyer en même temps,
THÉRÈSE te présente deux cartes successives. La première crée le brouillon quand tu confirmes.
Sur la seconde, vérifie le destinataire et la pièce. Si tu annules, tu gardes le brouillon.

Pour une pièce qui existe déjà, demande « Envoie-lui le devis » ou précise la référence de la facture.
Vérifie le compte d’envoi, le destinataire, le texte du mail et le montant sur la carte.
Clique sur **Voir le PDF** pour relire la pièce. Pour un brouillon, **Émettre et envoyer**
émet la pièce avant de tenter l’envoi. Tu peux encore cliquer sur **Annuler** tant que tu n’as pas confirmé.
Pour une pièce déjà émise, **Envoyer** réutilise la même pièce.

Si tu vois **Envoi non confirmé**, la pièce reste émise. Vérifie les messages envoyés
du compte choisi avant de réessayer, pour éviter un double envoi.

**Noter un paiement reçu.** Pour une facture déjà émise, écris « Elle m’a payé 120,35 € le 30 novembre ».
Si plusieurs factures sont en attente, indique la référence. Sans date, THÉRÈSE propose aujourd’hui.
Sans montant, elle propose de solder la facture. Vérifie sur la carte la facture, la date, la somme et
le **Reste dû** avant de confirmer. L’accord enregistre le versement sans déclencher de virement.

Dans **Rubriques > Devis et factures**, le filtre **Partiellement payée** retrouve les factures réglées en partie.
Ouvre la facture pour voir chaque versement daté sous **Paiements reçus**. Le total de la facture reste le même.
Pour ajouter un versement, renseigne **Montant reçu** et **Payée le**, clique sur **Enregistrer le paiement**,
puis vérifie le nouveau solde avant de cliquer sur **Confirmer le paiement**.

---

### 13. Vue Accueil (ta journée en un coup d'oeil)

En fenêtre étroite, l’état du moteur local peut s’afficher sous le logo THÉRÈSE.

À l'ouverture, THÉRÈSE affiche un tableau de bord qui rassemble l'essentiel de ta journée :

- **Créer un dossier sur le Bureau** ouvre la conversation. Donne le nom et sélectionne le Bureau dans la liste si Thérèse te le demande. Vérifie ensuite le chemin présenté dans le fil, puis confirme la création. Au clavier, appuie sur Tab pour atteindre **Créer**, puis sur Entrée pour confirmer. Thérèse montre le dossier après l’avoir vérifié.
- Dans la conversation, les tournures courantes sont comprises : « Crée un dossier Chantier Martin sur le bureau », « fais-moi un dossier dans Documents ». La carte annonce le nom du dossier avant de le créer. THÉRÈSE sait quel dossier est ouvert dans le volet **Fichiers** : « Crée un dossier ici » vise ce dossier, et le nouveau dossier apparaît aussitôt dans le volet. S’il est hors de son périmètre, une carte te demande **Ouvrir ce dossier à THÉRÈSE ?**. Sans dossier ouvert, THÉRÈSE te demande où le créer : réponds « Bureau » ou « Documents ». Un refus dit pourquoi et comment ouvrir le dossier.
- Si le nom existe déjà, donne un autre nom dans le même fil et vérifie le nouveau chemin avant de confirmer. Après avoir annulé le sélecteur au clavier, appuie de nouveau sur Entrée pour rouvrir **Choisir le dossier**.
- **Ta journée** rassemble les rendez-vous et les éléments qui demandent ton attention, comme les factures en retard, les relances et les tâches urgentes. Clique sur une ligne pour ouvrir l’élément correspondant. Le bouton **Ouvrir Agenda** ouvre le volet **Agenda** si ce module est affiché.
- **Mise en route** affiche les étapes restantes. Si la messagerie reste à brancher, **Brancher mes mails** reste sur l’accueil, même quand ta journée a déjà des tâches.
- Dans le tiroir des conversations (**Tout voir** dans la barre de gauche, ou `Ctrl+B`), recherche un mot ou une phrase enregistrés, même si le fil est fermé. Un texte en cours se retrouve sous **Brouillon en attente**. Le premier envoi continue dans ce même fil.
- Dans **Paramètres > Accessibilité et affichage**, active **Réduire les animations** pour ouvrir et fermer directement le tiroir Conversations.

Dans **Paramètres > Accessibilité et affichage > Modules affichés**, choisis les modules de l’accueil ou le préréglage **Technico-commercial**. **Rechercher** ouvre aussi les modules masqués.

**Comment tester** : clique sur **Accueil** en haut de la barre de gauche, ou ouvre **Rechercher** (`Cmd+K` / `Ctrl+K`) et choisis **Accueil**. Vérifie que tes rendez-vous du jour et tes tâches urgentes remontent bien.

---

### 14. Vue Projets (kanban)

Tes projets s'affichent en plein écran, en colonnes par statut (kanban).

- Visualise l'avancement de tous tes projets d'un coup d'oeil
- Clique sur une carte pour consulter ou modifier le projet
- Ouvre aussi les projets depuis la barre de gauche, **Rubriques > Projets**.

**Comment tester** : ouvre **Rechercher** (`Cmd+K` / `Ctrl+K`) et choisis **Ouvrir les Projets**.

---

### 15. L'Atelier (agents IA embarqués)

L'Atelier est un panneau qui s’ouvre à droite, à la place du volet, où tu délègues des tâches à des agents IA, sans quitter THÉRÈSE.

- **Chat avec Katia** : décris ta tâche en langage naturel (recherche, rédaction, analyse...), Katia la traite et te répond dans un fil dédié. Tu vois quand elle réfléchit et tu peux relancer la conversation.
- **Catalogue d'agents métier** : Chercheur Web, Rédacteur, Analyste, Planificateur, Codeur, Créatif. Chacun est préconfiguré pour un type de mission.
- **Missions et revue de code** : pour les profils techniques, l'Atelier propose aussi un suivi de mission étape par étape et un panneau de revue de code.

Après avoir enregistré les réglages de **Paramètres > Agents** (Mode Contributeur), vérifie le dépôt et les modèles actualisés avant de confirmer ta mission Atelier. Dans l’historique d’**Améliorer THÉRÈSE** (**Outils > Améliorer THÉRÈSE** dans la barre de gauche), choisis **Terminer la mission** dans les actions d’une mission à valider pour clôturer la revue et conserver les changements sur leur branche.

**Comment tester** :
1. Appuie sur `Cmd+Shift+A` / `Ctrl+Shift+A` pour ouvrir l'Atelier (ou `Cmd+Shift+K` pour lancer directement une tâche avec Katia)
2. Décris une mission concrète (ex: "Prépare un plan de relance pour mes factures impayées")
3. Observe l'agent travailler et réponds-lui si besoin

---

### 16. Mises à jour automatiques

Sur une installation compatible, si la vérification automatique est active, THÉRÈSE vérifie les mises à jour au lancement puis toutes les six heures. Un bandeau t’annonce la nouvelle version.

1. Clique sur **Installer maintenant**. THÉRÈSE affiche le téléchargement puis l’installation.
2. Sous Windows, l’installateur prend en charge la relance. Si THÉRÈSE propose **Redémarrer THÉRÈSE**, clique sur ce bouton une fois l’installation prête.

Tu peux aussi ouvrir **Paramètres > À propos et mise à jour**, puis choisir **Vérifier les mises à jour**. L’écran affiche la version installée et la phase **Bêta** séparément. Le suffixe de bêta seul ne change pas le numéro du moteur. Un numéro supérieur est proposé en mise à jour. Si le redémarrage automatique échoue, redémarre THÉRÈSE manuellement. Pour une installation manuelle, ouvre la [page de téléchargement bêta](https://synoptia.fr/therese/beta/).

Sur une installation compatible, l’écran À propos et le bandeau proposent la même version et la même action d’installation.

Si le téléchargement s’interrompt, tu peux retrouver le message dans **À propos et mise à jour**, même après avoir fermé le bandeau. Si le moteur relance la mise à jour, attends la fin de la relance. Clique ensuite sur **Vérifier les mises à jour** puis sur **Installer maintenant** quand la version est proposée. Si la vérification reste interrompue, tu peux aussi choisir le téléchargement manuel.

Au clavier, Entrée sur **Vérifier les mises à jour** garde le focus dans la section puis le rend au bouton pour réessayer. Sur **Installer maintenant**, le focus suit le statut de mise à jour. Quand le redémarrage est proposé, Tab mène à **Redémarrer THÉRÈSE**. Active-le une fois et attends la réouverture. Si le redémarrage échoue, choisis **Réessayer** ou ferme et rouvre l’application.

Depuis l’accueil, Tab puis Entrée mène directement au contenu principal. Dans le bandeau de mise à jour, Tab relie l’action proposée au bouton de fermeture. Après fermeture au clavier, Entrée mène au contenu principal.

Le lecteur d’écran peut annoncer l’offre automatique depuis l’accueil et le résultat d’une vérification dans **À propos et mise à jour**. Si un contrôle retire une offre pendant que tu la parcours au clavier, le focus suit **THÉRÈSE est à jour**. Tab permet de poursuivre dans le bandeau. Dans **À propos et mise à jour**, Maj+Tab revient à **Vérifier les mises à jour**. Si le résultat propose une nouvelle action, appuie sur Tab pour l’atteindre.

![À propos avec le numéro 0.90.2 et la phase Bêta](guide-0.90.2/a-propos.png)

---

## Raccourcis clavier

### Chat

| Raccourci macOS | Raccourci Windows | Action |
|----------------|-------------------|--------|
| `Entrée` | `Entrée` | Envoyer le message |
| `Shift+Entrée` | `Shift+Entrée` | Nouvelle ligne |
| `Cmd+N` | `Ctrl+N` | Nouvelle conversation |
| `Ctrl+Maj+F8` | `Ctrl+Maj+F8` | Démarrer ou arrêter la dictée locale |

### Navigation

| Raccourci macOS | Raccourci Windows | Action |
|----------------|-------------------|--------|
| `Cmd+K` | `Ctrl+K` | Rechercher une commande, une capacité ou une donnée |
| `Cmd+/` | `Ctrl+/` | Afficher les raccourcis clavier |
| `Cmd+B` | `Ctrl+B` | Liste des conversations |
| `Cmd+Shift+S` | `Ctrl+Shift+S` | Replier ou déplier la barre de gauche |
| `Cmd+M` | `Ctrl+M` | Clients, onglet Contacts |
| `Cmd+,` | `Ctrl+,` | Paramètres |
| `Échap` | `Échap` | Fermer le panneau actif |

### Fonctionnalités

| Raccourci macOS | Raccourci Windows | Action |
|----------------|-------------------|--------|
| `Cmd+D` | `Ctrl+D` | Décision, même pendant que tu écris |
| `Cmd+E` | `Ctrl+E` | Mail |
| `Cmd+T` | `Ctrl+T` | Tâches (Kanban) |
| `Cmd+I` | `Ctrl+I` | Devis et factures |
| `Cmd+P` | `Ctrl+P` | Clients, onglet Pipeline |

### Volet de droite

| Raccourci macOS | Raccourci Windows | Action |
|----------------|-------------------|--------|
| `Cmd+1` | `Ctrl+1` | Mail dans le volet |
| `Cmd+2` | `Ctrl+2` | Agenda dans le volet |
| `Cmd+3` | `Ctrl+3` | Clients dans le volet |
| `Cmd+4` | `Ctrl+4` | Décision dans le volet |
| `Cmd+5` | `Ctrl+5` | Fichiers dans le volet |
| `Cmd+Shift+Entrée` | `Ctrl+Shift+Entrée` | Agrandir ou réduire le volet |

### Outils

| Raccourci macOS | Raccourci Windows | Action |
|----------------|-------------------|--------|
| `Cmd+Shift+A` | `Ctrl+Shift+A` | Améliorer THÉRÈSE |
| `Cmd+Shift+K` | `Ctrl+Shift+K` | Écrire à l’agent de l’Atelier |
| `Cmd+Shift+C` | `Ctrl+Shift+C` | Agenda |
| `Cmd+Shift+F` | `Ctrl+Shift+F` | Rechercher dans les Contacts |
| `Cmd+Shift+D` | `Ctrl+Shift+D` | Mode démonstration |

### Fichiers

| Raccourci macOS | Raccourci Windows | Action |
|----------------|-------------------|--------|
| `Cmd+O` | `Ctrl+O` | Ouvrir les Fichiers |

Dans **Fichiers**, saisis le nom avec ou sans accents dans **Filtrer les fichiers** pour retrouver la même note.

Dans un champ de saisie, ouvre **Raccourcis clavier** pour voir la liste des raccourcis qui restent actifs.

---

## Limitations connues de la bêta

### Application desktop

Après une restauration interrompue, THÉRÈSE essaie de remettre ensemble la base et les fichiers du profil précédent. Si la récupération demande de l’aide, l’écran indique le chemin de la sauvegarde chiffrée quand elle existe.

- **Base chiffrée depuis la 0.23 - ne PAS revenir en arrière** : au premier lancement
  d'une version >= 0.23, ta base de données est chiffrée (SQLCipher). Une version
  antérieure de THÉRÈSE ne peut plus la lire (erreur « file is not a database ») :
  ne réinstalle pas une version plus ancienne après ce premier lancement. Tes
  sauvegardes (**Paramètres > Sécurité et confidentialité > Export et sauvegardes**) contiennent tout ce qu'il faut pour restaurer,
  y compris la clé de chiffrement - protège ces fichiers comme la base elle-même.
- **Pas de notifications du système** : un point, un rappel ou une réponse attendue s’affiche dans la fenêtre de THÉRÈSE, sans son et sans bannière du système.
- **La compilation nécessite Xcode CLI tools (macOS)** : installe-les avec `xcode-select --install` avant de compiler. Sur Windows, il faut Visual Studio Build Tools.

### Fonctionnalités

- **Email Gmail - deux approches** :
  1. **Simple (recommandée)** : « SMTP / IMAP classique » dans l'assistant de connexion du volet **Mail**. Ton adresse
     Gmail suffit à régler les serveurs ; il faut un **mot de passe d'application** Google (myaccount.google.com/apppasswords,
     validation en 2 étapes requise sur le compte). Cette connexion ne demande pas de projet Google Cloud. Le mot de passe est chiffré localement.
  2. **Avancée (OAuth)** : accès API Gmail complet, mais demande de créer ses propres
     identifiants OAuth dans Google Cloud Console. À réserver aux utilisateurs à
     l'aise avec la console Google. Points qui piègent (merci lcjp) :
     - Type de client : choisir « **Application Web** » (pas « Application de
       bureau ») - c'est le seul type qui offre le champ « URI de redirection
       autorisés » où coller l'URL que THÉRÈSE affiche en cas d'erreur 403.
     - **Activer les deux APIs** dans « APIs et services > Bibliothèque » :
       « Gmail API » **et** « Google Calendar API ». Sans la seconde, la
       connexion Gmail fonctionne mais le calendrier renvoie « accès refusé ».
     - Écran de consentement : ajouter ton adresse Gmail comme utilisateur test.
- **Boîtes Orange, Free, SFR et La Poste** : ton adresse et ton mot de passe suffisent, les serveurs se règlent seuls.
  Orange recommande un **mot de passe dédié** (espace-client.orange.fr/compte/securite#logiciels) ; une fois créé, lui
  seul fonctionne ici. En cas de refus, vérifie dans ta messagerie Orange que les accès POP et IMAP sont actifs.
- **Panneau Calendrier Google** : nécessite la configuration OAuth (approche 2),
  avec l'API « Google Calendar » activée dans le même projet. Le calendrier
  local et CalDAV fonctionnent sans.
- **Ollama** : nécessite qu'Ollama soit installé et lancé localement (`ollama serve`).
- **Connexions externes (MCP)** : certains services nécessitent des packages npm globaux. En cas d'erreur au démarrage, vérifie que `npx` est dans ton PATH.

### Performance

- **Première recherche intelligente** : le chargement initial du moteur de recherche prend quelques secondes.
- **Gros fichiers** : l'indexation de fichiers volumineux peut prendre du temps (chunking par blocs de 1000 caractères).

---

## Comment remonter un bug

Pour nous aider à corriger rapidement, réponds simplement à ces 3 questions :

### 1. Que faisais-tu ?

Décris ce que tu étais en train de faire, étape par étape. Par exemple :
> 1. J'ai ouvert l'application
> 2. J'ai tapé "Crée un document Word sur le marketing digital"
> 3. J'ai cliqué sur Envoyer

### 2. Que s'est-il passé ?

Décris ce qui s'est passé (au lieu de ce que tu attendais). Par exemple :
> Le cercle de chargement tourne sans fin, aucun fichier n'apparaît.

### 3. Capture d'écran

Si possible, fais une capture d'écran de l'erreur (sur Mac : `Cmd+Shift+4`, sur Windows : `Win+Shift+S`).

> **Note pour les développeurs** : les informations techniques (service IA utilisé, version OS, mode d'exécution, logs) sont les bienvenues si tu sais les récupérer, mais elles ne sont pas indispensables pour signaler un bug.

### Modèle simplifié de rapport de bug

```
## Bug : [titre court]

**Que faisais-tu ?**
1. ...
2. ...
3. ...

**Que s'est-il passé ?**
...

**Capture d'écran** :
[joindre si possible]
```

<details>
<summary>Modèle détaillé (pour les profils techniques)</summary>

```
## Bug : [titre court]

**Étapes** :
1. ...
2. ...
3. ...

**Attendu** : ...
**Observé** : ...

**Service IA (provider)** : [provider] / [modèle]
**OS** : [ex: macOS 15.3 ou Windows 11 24H2]
**Mode** : Application desktop / Navigateur web

**Logs** :
[copier-coller les erreurs ici]

**Capture** :
[joindre si possible]
```

</details>

---

## FAQ rapide

**Q : Où sont stockées mes données ?**
R : Tout est local dans `~/.therese/` (base SQLite, embeddings Qdrant, images générées, backups).

**Q : Mes conversations sont-elles envoyées quelque part ?**
R · Pour répondre, le chat transmet le contexte nécessaire au service d’IA choisi. Ouvre **Contrôle des données**, en bas de la barre de gauche, pour voir quel service répond et quels éléments peuvent accompagner ta demande. Un modèle Ollama local traite le texte sur ton ordinateur. Les modèles Ollama Cloud, la recherche web, la messagerie et l’agenda utilisent leurs services en ligne lorsqu’ils sont sollicités.

**Q : Comment changer de service IA ?**
R · Dans **Paramètres > Service d’IA**, choisis un service avec ta clé d’API, Ollama ou le forfait ChatGPT pour le chat texte.

**Q : Comment exporter mes données ?**
Dans **Paramètres > Sécurité et confidentialité**, choisis **Exporter toutes mes données** pour l’export RGPD. Pour une conversation seule, ouvre son menu dans la barre de gauche ou dans le tiroir des conversations et choisis **Exporter en Markdown** ou **Exporter en Word**.

**Q : Le board de décision utilise plusieurs LLMs en même temps ?**
En mode cloud, chaque conseiller interroge le fournisseur et le modèle affichés sous **Qui reçoit la question**. Une seule clé d’IA suffit : ton service principal prend par défaut les cinq conseillers, et tu peux changer chaque choix. Le mode souverain utilise un modèle Ollama local.

**Q : Comment mettre à jour THÉRÈSE ?**
R · Lance la vérification dans **Paramètres > À propos et mise à jour** ou suis le bandeau de mise à jour. L’installeur reste disponible sur la [page de téléchargement bêta](https://synoptia.fr/therese/beta/).

**Q : THÉRÈSE fonctionne sur Windows ?**
R · Télécharge le `.exe` depuis la [page de téléchargement bêta](https://synoptia.fr/therese/beta/). Les raccourcis utilisent `Ctrl` au lieu de `Cmd`.

**Q : J'ai une idée d'amélioration, où la proposer ?**
R : Partage ton idée sur le salon **#feedback** sur Discord, ou envoie un email à ludo@synoptia.fr.

---

Merci de participer à la bêta de THÉRÈSE.

**Synoptïa** - "Humain d'abord, IA en soutien."
