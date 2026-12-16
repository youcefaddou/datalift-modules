# ADR-015 — Orchestration des flux : Apache Airflow

- **Statut :** proposée
- **Date :** 2026-12-16
- **Auteur :** Youcef Addou

## Contexte

La chaîne d'un flux existe (`pipelines/`) : connecteur → bronze → silver (avec `silver_identity_map`) → contrôles qualité → rapport. Elle se lance aujourd'hui à la main. Il faut un orchestrateur pour exécuter les flux validés, à la demande ou selon un planning, dans l'ordre des dépendances (flux 2, collaborateurs, avant flux 3, temps), avec reprise des erreurs temporaires et journal de chaque exécution (DL-79 à DL-81, sprint 5). Ticket DL-70.

Contraintes : VPS de 2 Go déjà presque plein (ADR-009 : PostgreSQL 384 Mo, Odoo 640 Mo, mocks 128 Mo chacun), PostgreSQL seul (ADR-010), peu de journées de production, équipe qui découvre l'orchestration.

## Options étudiées

1. **Apache Airflow 3** (exécuteur local, métadonnées dans le PostgreSQL existant).
   - Avantages : outil le plus répandu en entreprise et le plus demandé en stage ou en alternance ; interface claire pour montrer une exécution à l'oral ; reprises, planning, dépendances entre DAG et journaux fournis ; très documenté.
   - Inconvénients : lourd en mémoire (planificateur, serveur d'API, processeur de DAG : environ 600 à 800 Mo au total) ; plus de concepts à apprendre (DAG, tâches, XCom).
2. **Dagster** (open source).
   - Avantages : pensé pour les données (« assets » qui collent aux tables bronze, silver, gold), lignage visible, plus léger qu'Airflow.
   - Inconvénients : moins répandu, moins de ressources d'apprentissage ; modèle « assets » à apprendre en plus.

## Décision

Option 1 : **Apache Airflow 3**, décidée par le chef de projet.

- Un DAG par flux (`flow_1_odoo_ifs`, `flow_2_lucca_ifs`, `flow_3_progessi_ifs`). Chaque tâche appelle le code existant de `pipelines/` et `connectors/` : Airflow orchestre, il ne contient pas la logique.
- Exécuteur local (`LocalExecutor`), sans Celery ni Redis.
- Métadonnées d'Airflow dans une base `airflow` du PostgreSQL existant (ADR-010).
- Un flux ne s'exécute que si sa définition est validée par un humain (`FlowDefinition`, règle 4) : première tâche de chaque DAG.
- Reprises : seules les erreurs marquées `retryable` par les connecteurs (`RateLimitError`, `SourceUnavailableError`) sont rejouées.

## Conséquences

- **Mémoire** : Airflow ne tient pas dans le budget actuel du VPS 2 Go (ADR-009). À trancher au sprint 5 : agrandir le VPS (*Rescale* vers 4 Go, prévu par l'ADR-009), ou ne lancer sur le VPS que les services de la démo (Airflow, PostgreSQL, Odoo) sans les API simulées.
- En local : service `airflow` dans `infra/docker-compose.yml`, démarré à la demande (`make airflow`), avec une limite de mémoire.
- Tâches : DL-79 (déploiement, à la demande et planifié), DL-80 (journal de chaque exécution), DL-81 (alertes), DL-96 (ordre collaborateurs puis temps).
- Les tests restent en pytest sur le code de `pipelines/` ; un test vérifie que chaque DAG se charge sans erreur.
