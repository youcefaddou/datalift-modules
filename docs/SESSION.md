# État de la session — DataLift modules

> Fichier court (40 lignes max), réécrit à chaque `/handoff`. Ne pas y mettre d'historique.

**Mis à jour :** 2026-12-16 (Ydays 3, après l'oral)
**Phase :** Sprint 2 (16/12 → 20/01, données chargées et profilées, rapport de qualité v1). Branche : `develop` (vers `main` par PR). Commanditaire : FORTIL Infogérance.

## Où on en est

- DL-46 (Yannis) poussé sur `develop` : mock Yooz (`mocks/yooz/`, port 8003, service `mock-yooz`), jeton Keycloak, `dataReports` paginés. Option A : les commandes d'achat sont lues dans IFS (Yooz ne les expose pas), chaque facture porte `YZ_ORDER_NUMBER_YZ_INVOICE` (voir `mocks/specs/yooz/SOURCE.md`).
- DL-49 en cours (Youcef) : données synthétiques v2. AdventureWorks (lignes de facture), Faker `fr_FR` (collaborateurs), SIRENE stock du 01/12/2026 (raisons sociales, personnes morales 5xxx). Profils `small` (CI) et `full` (10 000 collaborateurs, 5 000 fournisseurs, 50 000 temps). Voir `synthetic_data/SOURCE.md`. `DATA_POLICY.md` mis à jour.
- Oral validé (16/12). Jira : DL-114 fermé, DL-70 « Airflow ou Dagster ». Stack : PostgreSQL seul (ADR-010).
- Qualité : `docs/QUALITY_RULES.md` (DL-43) ; `pipelines/quality.py` : doublons, incohérences, orphelins, sans commande, écart facture/commande (DL-55, 57, 56, 58), 100 % détectés. ADR-013 : `PurchaseOrderLine` (contrats 1.1.0). Rapport v1 (DL-59) : `make quality-report` → `reports/qualite/` (HTML, CSV, JSON).
- Chaîne flux 1 : connecteur Yooz (DL-50) → bronze (DL-52) → silver + `silver_identity_map` (DL-54, Yooz et Lucca).

## Prochaine étape

- ADR-012 : `assert_read_contract` pour les connecteurs sources (Lucca DL-51, Progessi DL-94).
- DL-49 : charger les données v2 dans les mocks Yooz, Lucca, IFS (après DL-47, DL-48).
- Sprint 2 : chacun choisit ses tickets. Youcef a fini DL-43, 50, 52, 54 à 59. Libres : DL-60, 118.
- Yasser : déploiement VPS (`make up`, `docker stats`), puis adopter l'ADR-009.
- DL-48 : saisie des temps IFS (`TimeCardManagerHandling`), quand Youcef aura accès à IFS.

## Points ouverts

- `.env.example` (non modifiable par Claude) : OpenRouter, `POSTGRES_PASSWORD`, `ODOO_DB_PASSWORD`, `YOOZ_MOCK_*`, `YOOZ_BASE_URL`, `YOOZ_USERNAME`, `YOOZ_PASSWORD`, `YOOZ_APPLICATION_ID` ; retirer Hugging Face.
- Jira : sortir DL-93 (terminé) du sprint 6 ; DL-91 « quota GPU » à reformuler en crédit OpenRouter.
- Chaque poste : `make sources` (~1 Go) ; sans lui, fournisseurs Faker. Raisons sociales SIRENE avec nom de personne acceptées pour l'instant.
- Branches distantes `feat/DL-34`, `feat/dl-34`, `feat/DL-48-mocks-ifs-progessi` : à supprimer si plus utilisées.
- SIREN/SIRET dans `Supplier` : ADR si besoin. Quantités non rapprochées (Yooz n'en a pas).
- OpenRouter : compte, crédit, clé avec limite. FORTIL : valider Odoo et Personio.
- Décisions en attente : orchestration (DL-70), interface (DL-62), fine-tuning (M2).
- Poste WSL de Yannis : `uv sync` derrière le proxy avec `SSL_CERT_FILE` ; `documentation/` ignoré en local.

## Fichiers touchés récemment

- `synthetic_data/` (`sources.py`, `generator.py`, `SOURCE.md`, `sources/aw_order_lines.csv`), `tests/unit/synthetic_data/`, `docs/DATA_POLICY.md`
- `mocks/yooz/`, `tests/unit/mocks/test_yooz_mock.py`, `mocks/specs/yooz/SOURCE.md`, `Makefile`, `infra/docker-compose.yml`

Tests : `make test` (ou `uv run pytest -q`) ; bronze : `DATALIFT_TEST_DATABASE_URL` (voir `pipelines/README.md`)
