# État de la session — DataLift modules

> Fichier court (40 lignes max), réécrit à chaque `/handoff`. Ne pas y mettre d'historique.

**Mis à jour :** 2026-12-16 (Ydays 3, après l'oral)
**Phase :** Sprint 2 (16/12 → 20/01, données chargées et profilées, rapport de qualité v1). Branche : `develop` (vers `main` par PR). Commanditaire : FORTIL Infogérance.

## Où on en est

- Mocks : IFS, Progessi, Yooz (DL-46), Lucca (DL-47, Aida, fusionné), Odoo. Orchestration : Airflow (ADR-015).
- DL-49 en cours (Youcef) : données synthétiques v2. AdventureWorks (lignes de facture), Faker `fr_FR` (collaborateurs), SIRENE stock du 01/12/2026 (raisons sociales, personnes morales 5xxx). Profils `small` (CI) et `full` (10 000 collaborateurs, 5 000 fournisseurs, 50 000 temps). Voir `synthetic_data/SOURCE.md`. `DATA_POLICY.md` mis à jour.
- Oral validé (16/12). Jira : DL-114 fermé, DL-70 « Airflow ou Dagster ». Stack : PostgreSQL seul (ADR-010).
- Qualité : `docs/QUALITY_RULES.md` (DL-43) ; `pipelines/quality.py` : doublons, incohérences, orphelins, sans commande, écart facture/commande (DL-55, 57, 56, 58), 100 % détectés. ADR-013 : `PurchaseOrderLine` (contrats 1.1.0). Rapport v1 (DL-59) : `make quality-report` → `reports/qualite/` (HTML, CSV, JSON).
- Flux 1 = Odoo vers IFS (ADR-014, Yooz reste au catalogue). Odoo 19 réel + API simulée `mocks/odoo` (:8005), `make load-odoo`, connecteur Odoo (DL-124, DL-125). Chaîne : connecteur → bronze → silver + `silver_identity_map` → qualité → rapport.
- Profilage Bronze (DL-53) : `pipelines/profiling.py` découvre les tables `bronze_`, calcule volume, types, NULL et valeurs distinctes, puis exporte `reports/profiling/bronze_profile.csv`.

## Prochaine étape

- ADR-012 : `assert_read_contract` pour les connecteurs sources (Lucca DL-51, Progessi DL-94).
- DL-48 fait : temps IFS (`TimeCardManagerHandling`/`TimeCardDaySet`, nom confirmé, contenu reconstitué). DL-49 fait : `DATALIFT_MOCK_DATA=v2` (+ `DATALIFT_MOCK_DEFECTS=1`) pour IFS, Lucca, Odoo.
- Sprint 2 : chacun choisit ses tickets. Youcef a fini DL-43, 50, 52, 54 à 59. Libres : DL-60, 118.
- Yasser : déploiement VPS, un flux à la fois (`make up-flux1|2|3`, jamais `make up`), mesurer `docker stats`, puis adopter l'ADR-009. VPS reste en 2 Go.
- DL-48 : saisie des temps IFS (`TimeCardManagerHandling`), quand Youcef aura accès à IFS.

## Points ouverts

- Jira : sortir DL-93 (terminé) du sprint 6 ; DL-91 « quota GPU » à reformuler en crédit OpenRouter.
- Chaque poste : `make sources` (~1 Go) ; sans lui, fournisseurs Faker. Raisons sociales SIRENE avec nom de personne acceptées pour l'instant.
- Branches distantes `feat/DL-34`, `feat/dl-34`, `feat/DL-48-mocks-ifs-progessi` : à supprimer si plus utilisées.
- Poste de Youcef : conteneurs Podman `dl-odoo` (Odoo 19, http://localhost:8069, base `datalift`, 50 factures v2) et `dl-odoo-db` laissés ouverts ; arrêt : `podman stop dl-odoo dl-odoo-db`.
- SIREN/SIRET dans `Supplier` : ADR si besoin. Quantités non rapprochées (Yooz n'en a pas).
- OpenRouter : compte, crédit, clé. FORTIL : valider Odoo et Personio. ADR-015 Airflow (DL-70) adoptée. En attente : interface (DL-62), fine-tuning (M2).
- Poste WSL de Yannis : `uv sync` derrière le proxy avec `SSL_CERT_FILE` ; `documentation/` ignoré en local.

## Fichiers touchés récemment

- `connectors/odoo/`, `mocks/odoo/`, `synthetic_data/load_odoo.py`, `synthetic_data/mock_data.py`, `mocks/ifs/` (temps), ADR-014

Tests : `make test` (ou `uv run pytest -q`) ; bronze : `DATALIFT_TEST_DATABASE_URL` (voir `pipelines/README.md`)
- `pipelines/` (bronze, profiling, silver, quality, quality_report), `contracts/v1/purchase_order_line.py` (ADR-013), `.env.example`
