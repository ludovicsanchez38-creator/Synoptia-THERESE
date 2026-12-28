# Brancher son agent à THÉRÈSE

Cette notice relie THÉRÈSE Bot sur Hermes au profil de THÉRÈSE ouvert sur le même ordinateur. Le pilote commence avec une fiche fictive et une note datée. Hermes cherche la fiche et prépare la proposition. Tu la relis dans la salle avant que le guichet l’enregistre dans THÉRÈSE.

## Préparer le Bot

Utilise le Bot avec le raccord Hermes du commit `44822d0` et Hermes `v0.23.5` (commit `a428f5344f77`). Le pilote texte utilise le profil Hermes dédié et les huit outils métier du Bot. Installe Hermes depuis les sources au tag indiqué avec les extras `telegram` et `mcp`. Le parcours vocal du Bot demande aussi un modèle Ollama local et les poids Whisper locaux. Active le mode local d’Ollama avant de charger des données métier. [Version Hermes](https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.5) · [Installation d’Hermes](https://hermes-agent.nousresearch.com/docs/getting-started/installation) · [Mode local d’Ollama](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

Sous Linux, dans le dossier du Bot qui contient `install.sh`, copie `reglages/therese.exemple.toml` et renseigne-le avec des données fictives pour ce premier essai. Utilise le Python de ton environnement Hermes. Si le Bot est déjà installé, conserve son fichier de réglages et mets à jour son profil dédié. Le plan à blanc affiche les opérations prévues avant l’installation.

```bash
./install.sh --reglages /chemin/vers/mes-reglages.toml --hermes-python /chemin/vers/hermes/bin/python --a-blanc
./install.sh --reglages /chemin/vers/mes-reglages.toml --hermes-python /chemin/vers/hermes/bin/python
~/.local/bin/therese-hermes verifier
```

La commande de vérification doit valider les huit outils `mcp__therese__…`. Elle valide leur enregistrement dans Hermes. La recherche d’une fiche à l’étape suivante vérifie la connexion à THÉRÈSE. Garde le profil Hermes limité au jeu d’outils métier du Bot. Pour un déploiement avec des données métier, isole les droits de la salle et du guichet du compte qui exécute l’agent. Les permissions de fichier du pilote protègent des autres comptes locaux.

## Accorder les accès depuis THÉRÈSE

1. Ouvre THÉRÈSE et enregistre ton profil. Va dans **Paramètres > Sécurité et confidentialité > THÉRÈSE Bot > Gérer l’accès du Bot**.
2. Coche **Consulter les fiches du carnet général** et **Créer des notes datées sur les fiches**, puis **Séparer les jetons de lecture et d’écriture pour Hermes**. Clique sur **Autoriser les accès sélectionnés**. Si un accès à jeton unique est déjà actif, révoque-le avant de créer la paire.
3. Enregistre le **Jeton de lecture** dans `~/.config/therese-bot/pont-lecture.cle` et le **Jeton d’écriture** dans `~/.config/therese-bot/pont-ecriture.cle`, dans la maison du compte qui utilise le Bot. Les fichiers sont ordinaires, appartiennent à ce compte et ont les permissions `600`. Le processus d’outils lit le premier. Le guichet utilise le second après décision signée. Garde les jetons hors du chat, des instructions du modèle et du fichier de configuration d’Hermes.
4. Clique sur **Masquer les jetons** quand tu as fini. Garde THÉRÈSE ouverte. Le Bot utilise la connexion directe sur la boucle locale de cette machine.

Pour la saisie dans le terminal du compte du Bot, cette commande demande une valeur à la fois et masque ce que tu colles. Elle crée les fichiers avec les droits requis et remplace les anciennes valeurs lors d’un renouvellement.

```bash
python3 - <<'PY'
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

dossier = Path.home() / ".config" / "therese-bot"
dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
for nom, libelle in (("lecture", "lecture"), ("ecriture", "écriture")):
    with NamedTemporaryFile(dir=dossier, prefix=".pont-", delete=False,
                            mode="w", encoding="ascii") as fichier:
        fichier.write(getpass(f"Jeton de {libelle} : ").strip() + "\n")
    Path(fichier.name).replace(dossier / f"pont-{nom}.cle")
PY
```

## Vérifier la connexion de bout en bout

Pour un essai texte, installe `llama-server` et renseigne le chemin des poids GGUF de Qwen 3.5 2B. Le pilote a utilisé les poids texte distribués avec le modèle Ollama `qwen3.5:2b`. Laisse le serveur tourner dans un premier terminal. Il écoute sur la boucle locale et annonce un contexte de 65 536 jetons. Cette version d’Hermes demande au moins 64 000 jetons pour les outils. [Modèle `qwen3.5:2b`](https://ollama.com/library/qwen3.5:2b) · [Fichiers GGUF disponibles](https://huggingface.co/unsloth/Qwen3.5-2B-GGUF) · [Serveur llama.cpp](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

```bash
llama-server --host 127.0.0.1 --port 8080 \
  --model /chemin/vers/qwen3.5-2b.gguf --alias qwen3.5:2b \
  --ctx-size 65536 --parallel 1 --jinja --reasoning-budget 0 \
  --cache-type-k q4_0 --cache-type-v q4_0 --flash-attn on
```

Si tu as déjà appliqué le réglage de l’ancienne notice sur le profil du Bot et que la vérification échoue, arrête le Bot. Dans `~/.local/share/therese-bot/hermes/`, conserve `config.yaml` sous un autre nom libre. Relance l’installation avec ton fichier de réglages conservé. Vérifie les huit outils avec `~/.local/bin/therese-hermes verifier` avant de continuer.

Dans un second terminal, copie le bloc entier, parenthèses comprises. Il crée un dossier privé sous `~/.local/share/therese-bot/` pour cet essai. Seul le fichier de réglages y est copié. Hermes réécrit cette copie pour donner au modèle un accès direct aux huit outils. Le Bot vérifie son propre fichier au démarrage et ne reconnaîtrait plus le format réécrit.

`OPENAI_BASE_URL` indique l’adresse du modèle local dès le démarrage, y compris lors de la toute première utilisation du profil. La valeur `local` est une clé factice pour le serveur de l’exemple. Si tu as déjà un serveur de modèles compatible, utilise son adresse locale sous `/v1` et le nom qu’il publie. Le modèle doit prendre en charge les appels d’outils et servir le contexte requis. [Hermes avec un serveur local](https://hermes-agent.nousresearch.com/docs/guides/local-ollama-setup)

```bash
(
  set -eu
  umask 077
  base="$HOME/.local/share/therese-bot"
  HERMES_HOME=$(mktemp -d "$base/essai.XXXXXXXX")
  export HERMES_HOME
  cp "$base/hermes/config.yaml" "$HERMES_HOME/config.yaml"
  /chemin/vers/hermes/bin/hermes config set tools.tool_search.enabled off
  OPENAI_BASE_URL=http://127.0.0.1:8080/v1 /chemin/vers/hermes/bin/hermes chat \
    --provider custom --base-url http://127.0.0.1:8080/v1 --api-key local \
    --model qwen3.5:2b --toolsets mcp-therese --reasoning none
)
```

Si la copie échoue, reprends la préparation du Bot. Chaque lancement conserve un dossier distinct dont le nom commence par `essai.`. L’historique de la conversation peut y rester.

1. Dans THÉRÈSE, crée une fiche fictive **Camille Exemple** dans le carnet général. Demande à Hermes « Appelle `mcp__therese__chercher_contact` pour Camille Exemple et donne-moi le nom et l’identifiant retournés ». Vérifie le nom et la société si plusieurs fiches apparaissent.
2. Dans un deuxième message, demande à Hermes d’utiliser `mcp__therese__proposer_note` avec l’identifiant confirmé, la date de la visite, le titre, le texte et la prochaine étape. Hermes prépare la proposition dans la salle. Pour ouvrir la salle d’un pilote fraîchement installé, pose le mot de passe dans le terminal avec `~/.local/bin/therese salle mot-de-passe`, puis démarre la salle avec `~/.local/bin/therese salle servir`. Ouvre l’adresse locale annoncée et contrôle la fiche, la date, le texte et les prochaines étapes. Avant ton accord, la note est encore en attente.
3. Donne ton accord dans la salle. Pour traiter la proposition approuvée, relève son identifiant avec `~/.local/bin/therese gestes lister`, puis lance `~/.local/bin/therese guichet ecrire-dans-therese IDENTIFIANT_DU_GESTE`. Le guichet affiche le reçu, et la note apparaît dans la chronologie de la fiche dans THÉRÈSE. Les prochaines étapes restent du texte dans la note. Une tâche éventuelle fait l’objet d’une proposition distincte.
4. Pour essayer l’agenda en cache, la préparation d’un brouillon ou les tâches, ajoute les portées correspondantes depuis le panneau. Le choix de l’agenda demande de sélectionner les calendriers à partager. Les brouillons préparés se relisent dans Mémoire et leur envoi se fait dans l’application après ta validation.

Si THÉRÈSE est fermée, rouvre-la avant de reprendre une proposition. Si le guichet annonce un reçu incertain, cherche le geste sur la fiche dans THÉRÈSE avant de formuler une nouvelle demande. En cas de perte d’un jeton, **Renouveler les jetons** remplace les deux valeurs et conserve l’identité de l’accès pour reconnaître les gestes déjà reçus. **Révoquer l’accès** coupe les deux. Après restauration d’une sauvegarde, recrée un accès si THÉRÈSE le demande. Avant un retour à une version à jeton unique, révoque la paire depuis la 0.88.

## Déléguer des réglages à Hermes

Dans **Paramètres > Sécurité et confidentialité > Réglages par Hermes**, clique sur **Gérer les réglages par Hermes**, puis sur **Appairer Hermes pour les réglages**. Ce bouton remet un jeton distinct des accès métier. Range-le dans un fichier privé du compte qui lance le relais MCP. Réserve à ce relais la lecture du fichier. Garde le profil de l’agent limité aux outils dont tu as besoin et isole son accès aux fichiers du compte de confiance.

Pour enregistrer le jeton sans l’afficher dans le terminal, utilise le chemin `~/.config/therese-bot/pont-reglages.cle` avec cette commande sous Linux. **Masquer le jeton de réglages** ferme ensuite le champ dans THÉRÈSE.

```bash
python3 - <<'PY'
from getpass import getpass
from pathlib import Path
from tempfile import NamedTemporaryFile

dossier = Path.home() / ".config" / "therese-bot"
dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
with NamedTemporaryFile(dir=dossier, prefix=".reglages-", delete=False,
                        mode="w", encoding="ascii") as fichier:
    fichier.write(getpass("Jeton de réglages : ").strip() + "\n")
Path(fichier.name).replace(dossier / "pont-reglages.cle")
PY
```

Dans la configuration du profil Hermes dédié, ajoute le serveur `therese_reglages` sous la rubrique `mcp_servers`. Indique le chemin absolu de l’interpréteur Python du moteur THÉRÈSE et des sources de la même version. Indique aussi le chemin absolu du fichier de jeton. L’interpréteur doit avoir les dépendances du moteur installées. Garde THÉRÈSE et Hermes ouverts sur ce même ordinateur.

```yaml
mcp_servers:
  therese_reglages:
    command: /chemin/vers/therese/.venv/bin/python
    args: ["-m", "app.services.mcp_therese_server"]
    env:
      PYTHONPATH: /chemin/vers/therese/src/backend
      THERESE_MCP_REGLAGES_JETON_FICHIER: /chemin/vers/.config/therese-bot/pont-reglages.cle
```

Relance le profil Hermes et vérifie que le jeu d’outils `mcp-therese_reglages` propose `regler_modele_chat` et `regler_moteur_images`. Pour le premier essai, demande « Choisis Claude Sonnet 5.5 pour le chat dans THÉRÈSE ». Relis la notification dans THÉRÈSE. L’aperçu indique le choix précédent, le nouveau, Hermes et le fournisseur qui recevra les données à l’utilisation.

- Si la clé manque, le champ resté dans THÉRÈSE l’enregistre dans le coffre chiffré. L’accord cloud du fournisseur se donne séparément.
- **Appliquer une fois** applique ce seul changement. **Autoriser ce choix pour Hermes** permet ensuite à Hermes de reprendre exactement ce choix, dans les plafonds affichés pour le chat. Les autres choix du catalogue reviennent dans la liste des demandes. Une demande reste disponible dix minutes.
- **Révoquer l’accès aux réglages** coupe la délégation. **Derniers changements** conserve le journal. **Annuler ce changement** restaure le choix précédent tant qu’aucune autre modification locale n’est intervenue dans la même famille.
- Le pilote Telegram fourni avec le Bot reçoit des vocaux privés. La saisie de clé par Telegram et les autres canaux de messagerie attendent un récepteur de confiance qualifié. Utilise le champ dans THÉRÈSE. Une clé se révoque dans le compte créé chez son fournisseur.

### Contrat du relais de réglages

Le serveur MCP stdio démarre en mode réglages quand `THERESE_MCP_REGLAGES_JETON_FICHIER` est renseigné. Ce mode requiert Unix et le pilote a été essayé sous Linux. Sur Windows, le relais affiche ce prérequis puis s’arrête au démarrage. Il attend un fichier ordinaire privé du compte de confiance (mode `600`) et un backend à une adresse HTTP directe sur `127.0.0.1`. Le pilote utilise la valeur de `THERESE_API_URL` du moteur, ou son adresse locale par défaut.

- `regler_modele_chat` reçoit le fournisseur et le modèle exact du catalogue. Ce parcours prend en charge les fournisseurs cloud aux adresses par défaut. `regler_moteur_images` reçoit `gpt-image-2`, `nanobanan-pro` ou `fal-flux-pro`. La sélection configure le moteur par défaut du Studio Images.
- Le relais appelle `POST /api/bot/v1/reglages` avec le jeton dédié dans `X-Therese-Token` et une charge JSON `famille`, `fournisseur` et, pour le chat, `modele`. Un accord en attente retourne 202 avec `etat: accord_requis` et un identifiant. Le relais peut répéter le même choix pendant l’attente.
- Les retours 200 indiquent `applique`, `deja_applique`, `cle_requise` ou `accord_cloud_requis`. Deux indicateurs booléens résument la disponibilité de la clé et de l’accord cloud. La révocation répond 401. Une demande concurrente pour un autre choix dans la même famille répond 409. Le relais remonte des états et des erreurs génériques.
