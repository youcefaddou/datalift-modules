# État de la session — DataLift modules

> Fichier court (40 lignes max), réécrit à chaque `/handoff`. Ne pas y mettre d'historique.

**Mis à jour :** 2026-12-16 (Ydays 3, après l'oral)
**Phase :** Sprint 2 (16/12 → 20/01, données chargées et profilées, rapport de qualité v1). Branche : `develop` (vers `main` par PR). Commanditaire : FORTIL Infogérance.

## Où on en est

- Oral de validation passé (16/12), bien reçu. Sprint 1 fermé dans Jira (DL-37 terminé).
- DL-46 (Yannis) poussé sur `develop` : mock Yooz (`mocks/yooz/`, port 8003, service `mock-yooz`), jeton Keycloak, `dataReports` paginés. Option A : les commandes d'achat sont lues dans IFS (Yooz ne les expose pas), chaque facture porte `YZ_ORDER_NUMBER_YZ_INVOICE` (voir `mocks/specs/yooz/SOURCE.md`).
- DL-49 en cours (Youcef) : données synthétiques v2. AdventureWorks (lignes de facture), Faker `fr_FR` (collaborateurs), SIRENE stock du 01/12/2026 (raisons sociales, personnes morales 5xxx). Profils `small` (CI) et `full` (10 000 collaborateurs, 5 000 fournisseurs, 50 000 temps). Voir `synthetic_data/SOURCE.md`. `DATA_POLICY.md` mis à jour.
- Jira : DL-114 fermé (ADR-008), DL-70 renommé « Airflow ou Dagster ». Stack : PostgreSQL seul (ADR-010), pas de Fabric.
- DL-43 fait : `docs/QUALITY_RULES.md` (Q-DUP, Q-AMOUNT, Q-MISSING, Q-HOURS, Q-ORPHAN, Q-NO-PO ; détection ≥ 90 %, zéro faux positif). DL-55, DL-57 faits : `pipelines/quality.py`, 100 % détectés. Suite : DL-50, DL-52.

## Prochaine étape

- DL-50 fait : `connectors/yooz/` (jeton, pagination, incrémental, erreurs). ADR-012 : harnais `assert_read_contract` pour les connecteurs sources (Lucca, Progessi). DL-52 fait : `pipelines/bronze.py` (tables `bronze_*`, runs, `replay`), PostgreSQL dans la CI.
- DL-49 : charger les données v2 dans les mocks Yooz, Lucca, IFS (après DL-47, DL-48).
- Sprint 2 : chacun choisit ses tickets (Youcef : DL-43, 48, 49, 50, 52, 55, 57 ; Aida : DL-47, 51). Libres : DL-54, 56, 58, 59, 60, 118.
- Yasser : déploiement VPS (`make up`, `docker stats`), puis adopter l'ADR-009.
- DL-48 : saisie des temps IFS (`TimeCardManagerHandling`), quand Youcef aura accès à IFS.

## Points ouverts

- `.env.example` (non modifiable par Claude) : OpenRouter, `POSTGRES_PASSWORD`, `ODOO_DB_PASSWORD`, `YOOZ_MOCK_*`, `YOOZ_BASE_URL`, `YOOZ_USERNAME`, `YOOZ_PASSWORD`, `YOOZ_APPLICATION_ID` ; retirer Hugging Face.
- Jira : sortir DL-93 (terminé) du sprint 6 ; DL-91 « quota GPU » à reformuler en crédit OpenRouter.
- Chaque poste : `make sources` (~1 Go) ; sans lui, fournisseurs Faker. Raisons sociales SIRENE avec nom de personne acceptées pour l'instant.
- Branches distantes `feat/DL-34`, `feat/dl-34`, `feat/DL-48-mocks-ifs-progessi` : à supprimer si plus utilisées.
- `contracts/v1/schema.json` à régénérer (Pydantic 2.14). SIREN/SIRET dans `Supplier` : ADR si besoin.
- OpenRouter : compte, crédit, clé avec limite. FORTIL : valider Odoo et Personio.
- Décisions en attente : orchestration (DL-70), interface (DL-62), fine-tuning (M2).
- Poste WSL de Yannis : `uv sync` derrière le proxy avec `SSL_CERT_FILE` ; `documentation/` ignoré en local.

## Fichiers touchés récemment

- `synthetic_data/` (`sources.py`, `generator.py`, `SOURCE.md`, `sources/aw_order_lines.csv`), `tests/unit/synthetic_data/`, `docs/DATA_POLICY.md`
- `mocks/yooz/`, `tests/unit/mocks/test_yooz_mock.py`, `mocks/specs/yooz/SOURCE.md`, `Makefile`, `infra/docker-compose.yml`

Tests : `make test` (ou `uv run pytest -q`) ; bronze : `DATALIFT_TEST_DATABASE_URL` (voir `pipelines/README.md`)
