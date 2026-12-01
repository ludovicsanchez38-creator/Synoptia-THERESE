# Isolation des essais Pytest

La campagne `j-defauts-040` mélange les cas dans chaque racine de collecte avec trois graines reproductibles. Chaque invocation dispose d’un profil neuf. Les racines `tests/` et `src/backend/tests/` tournent dans des processus distincts pour exercer leurs deux harnais.

| Famille d’état partagé | Exemples et isolation |
| --- | --- |
| Traitements et annulations | Le registre des adaptateurs et les demandes en attente vivent au niveau du processus. Les essais de traitements terminent leurs opérations fictives avant de rendre le client. Le témoin qui simule une écriture terminale impossible retire son adaptateur après avoir vérifié qu’il reste utilisable pendant la panne. |
| Compétences et fichiers générés | Les essais Word des avis créent leur propre registre de compétences et laissent `monkeypatch` rendre l’ancien. Les essais HTTP voisins retrouvent leur état de départ même sans initialisation du registre par le cycle de vie de test. |
| Installation vocale | Le test du téléchargement en arrière-plan restaure l’état du module après le passage à `running`. Les autres essais peuvent exercer séparément la double demande, l’installation en cours et l’erreur de transcription. |
| Qdrant | Les essais du verrou ouvrent une instance fictive réservée à leur cas. Les essais de purge peuvent ensuite créer un client embarqué réel et vérifier les vecteurs dans leur répertoire jetable. |
| Compteur de jetons | L’espion du refus de budget remplace temporairement `record_usage` sur la classe. L’instance partagée conserve sa liaison à la méthode de classe, utile aux autres essais qui mesurent le coût du chat. |
| Sessions, pools et boucles | Les clients de test ferment les accès à la base et attendent les indexations du profil qui en dépendent. Les verrous Agenda, profil, Board, synchronisation et le sémaphore d’indexation sont renouvelés par essai dans le harnais principal. |
| Caches, horloges et environnement | Le harnais principal remet le profil, l’autorisation de recherche, les clés de fournisseurs et la sonde de confinement en état de test. Les horloges et variables propres à un scénario passent par des substitutions réversibles. Les essais qui appellent `tzset()` rétablissent aussi le fuseau du processus. |

Une fuite se vérifie en jouant le consommateur seul puis immédiatement après le producteur présumé, dans deux processus neufs. Le rejeu après correction reprend les assertions et l’ordre du témoin rouge.
