# Brancher son agent à THÉRÈSE

Cette notice relie THÉRÈSE Bot sur Hermes au profil de THÉRÈSE ouvert sur le même ordinateur. Le pilote commence avec une fiche fictive et une note datée. Hermes cherche la fiche et prépare la proposition. Tu la relis dans la salle avant que le guichet l’enregistre dans THÉRÈSE.

## Préparer le Bot

Utilise le Bot avec le raccord Hermes du commit `44822d0` et Hermes `v0.23.5` (commit `a428f5344f77`). Le pilote utilise le profil Hermes dédié et les huit outils métier du Bot. Pour le parcours vocal du Bot, prépare un modèle Ollama local et les poids Whisper locaux. Active le mode local d’Ollama avant de charger des données métier. [Version Hermes](https://github.com/NousResearch/hermes-agent/releases/tag/v0.23.5) · [Installation d’Hermes](https://hermes-agent.nousresearch.com/docs/getting-started/installation) · [Mode local d’Ollama](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

Sous Linux, dans le dossier du Bot qui contient `install.sh`, pars de la configuration du Bot et utilise le Python de ton environnement Hermes. Si le Bot est déjà installé, conserve son fichier de réglages et mets à jour son profil dédié. Le plan à blanc affiche les opérations prévues avant l’installation.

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

Pour un essai texte, lance Hermes avec le profil installé du Bot. L’exemple utilise Ollama à son adresse locale habituelle et un modèle capable d’appeler des outils. Charge ce modèle et configure Ollama pour servir au moins 64 000 jetons de contexte. Remplace le chemin du binaire et le nom du modèle si nécessaire. La chaîne `ollama-local` est une valeur de convention pour ce serveur local. [Hermes avec Ollama](https://hermes-agent.nousresearch.com/docs/guides/local-ollama-setup)

```bash
HERMES_HOME="$HOME/.local/share/therese-bot/hermes" /chemin/vers/hermes/bin/hermes chat \
  --provider custom --base-url http://127.0.0.1:11434/v1 --api-key ollama-local \
  --model qwen3.5:2b --toolsets mcp-therese
```

1. Dans THÉRÈSE, crée une fiche fictive dans le carnet général, par exemple **Camille Exemple**. Demande à Hermes de retrouver cette fiche. Vérifie le nom et la société si plusieurs fiches apparaissent.
2. Demande une note de visite datée sur la fiche. Hermes doit te renvoyer vers la salle avec une proposition. Pour ouvrir la salle d’un pilote fraîchement installé, pose le mot de passe dans le terminal avec `~/.local/bin/therese salle mot-de-passe`, puis démarre la salle avec `~/.local/bin/therese salle servir`. Ouvre l’adresse locale annoncée et contrôle la fiche, la date, le texte et les prochaines étapes. Avant ton accord, la note est encore en attente.
3. Donne ton accord dans la salle. Le guichet traite les décisions au passage prévu du Bot. Pour ce premier essai, tu peux lui demander de traiter immédiatement la proposition approuvée avec `~/.local/bin/therese guichet ecrire-dans-therese IDENTIFIANT_DU_GESTE`. Il affiche le reçu, et la note apparaît dans la chronologie de la fiche dans THÉRÈSE. Les prochaines étapes restent du texte dans la note. Une tâche éventuelle fait l’objet d’une proposition distincte.
4. Pour essayer l’agenda en cache, la préparation d’un brouillon ou les tâches, ajoute les portées correspondantes depuis le panneau. Le choix de l’agenda demande de sélectionner les calendriers à partager. Les brouillons préparés se relisent dans Mémoire et leur envoi se fait dans l’application après ta validation.

Si THÉRÈSE est fermée, rouvre-la avant de reprendre une proposition. Si le guichet annonce un reçu incertain, cherche le geste sur la fiche dans THÉRÈSE avant de formuler une nouvelle demande. En cas de perte d’un jeton, **Renouveler les jetons** remplace les deux valeurs et conserve l’identité de l’accès pour reconnaître les gestes déjà reçus. **Révoquer l’accès** coupe les deux. Après restauration d’une sauvegarde, recrée un accès si THÉRÈSE le demande. Avant un retour à une version à jeton unique, révoque la paire depuis la 0.88.
