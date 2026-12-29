# Google Health - Séances

Intégration pour Home Assistant qui ajoute les **séances de sport** de Google Health (Fitbit, Pixel Watch) et des détails sur le sommeil et le cœur, que l'intégration officielle ne lit pas encore.

*Home Assistant integration adding Google Health exercise sessions, using the sign-in of the built-in Google Health integration.*

## Aperçu

Exemples de tableaux de bord faits avec ces capteurs, avec des **données inventées**. Les tableaux ne sont pas installés avec l'intégration. Deux graphiques utilisent la carte [ApexCharts](https://github.com/RomRider/apexcharts-card), et l'onglet Sommeil montre aussi des capteurs de l'intégration officielle.

**Séances**

![Onglet Séances : objectif du jour, dernière séance, zones cardiaques et historique sur 30 jours](images/seances.png)

**Sommeil**

![Onglet Sommeil : dernière nuit et son déroulé, récupération et courbes sur 30 jours](images/sommeil.png)

## Capteurs

- **Dernière séance** (celle qui s'est terminée en dernier) **:** sport, début, durée, pouls moyen, distance, dénivelé montant, vitesse, calories, minutes dans chaque zone cardiaque.
- **Sur 7 jours :** nombre de séances, minutes en zone intense ou maximum, minutes de tennis de table et de vélo.
- **Dernière séance, pouls maximum**, en plus du pouls moyen. Son attribut `heart_rate` donne le pouls de chaque minute.
- **Kilomètre par kilomètre**, pour les séances avec GPS : vitesse et pouls moyen, dans l'attribut `splits` du capteur « Dernière séance distance ».
- **Cœur :** seuils personnels des zones modérée, intense et maximum, calculés par Google.
- **Sommeil :** efficacité, réveils, durée moyenne et régularité du coucher sur 7 jours, siestes, température de la peau et écart avec l'habitude, pouls et variabilité en sommeil calme, respiration par phase. Le déroulé de la nuit est dans l'attribut `stages` du capteur « Efficacité ».

Les données que la montre ou le compte ne fournissent pas restent à « Inconnu ».

La liste des séances des 30 derniers jours est dans l'attribut `sessions` du capteur « Séances sur 7 jours ».

## Objectif d'effort par jour (en option)

Paramètres > Appareils et services > Google Health - Séances > Configurer : indiquer, pour chaque jour de la semaine, les minutes à passer en zone intense ou maximum. 0 correspond à un jour de repos.

Des entités apparaissent alors : objectif du jour, effort intense aujourd'hui, reste à faire, objectif du jour atteint, objectif d'hier manqué.

Pour être prévenu, importer le [modèle d'automatisation](blueprints/automation/google_health_seances/alerte_objectif.yaml) (Paramètres > Automatisations > Blueprints > Importer) : un rappel le soir s'il reste des minutes à faire, un constat le lendemain matin si l'objectif a été manqué.

## Diagnostic

Le menu de l'intégration permet de télécharger un diagnostic : ce que Google fournit pour les cinq dernières séances. Il contient des **données de santé** (pouls, horaires) : à relire avant de le partager.

## Prérequis

- Home Assistant 2026.12 ou plus récent.
- L'intégration officielle [Google Health](https://www.home-assistant.io/integrations/google_health) déjà configurée, avec l'accès à l'activité (et au sommeil et aux mesures de santé pour les capteurs correspondants).

Il n'y a aucun identifiant à saisir : la connexion existante est réutilisée, en lecture seule. Le tracé GPS n'est jamais demandé.

## Installation

1. Dans le Marketplace de Home Assistant, ajouter ce dépôt avec la catégorie « Intégration », puis l'installer.
2. Redémarrer Home Assistant si cela est demandé.
3. Paramètres > Appareils et services > Ajouter une intégration > « Google Health - Séances ».

## Limites

- Les données sont actualisées toutes les 15 minutes, après la synchronisation de la montre.
- Les séances de moins d'une minute ou de plus de 12 heures sont ignorées.
- Le type « Tennis » est compté comme du tennis de table, et le vélo elliptique comme du vélo : c'est ainsi que la montre de l'auteur les enregistre. À modifier au début de `sensor.py`.
- L'intégration s'appuie sur le fonctionnement interne de l'intégration officielle : une mise à jour de Home Assistant peut la casser.

## Tests

`tests/lancer.sh` lance les tests dans un conteneur Docker jetable. Les séances utilisées sont inventées.

Projet personnel, sans lien avec Google, Fitbit ou Home Assistant. Écrit avec l'aide de Claude. Ce n'est pas un outil médical.
