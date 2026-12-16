# État de la session — DataLift modules

> Fichier court (40 lignes max), réécrit à chaque `/handoff`. Ne pas y mettre d'historique.

**Mis à jour :** 2026-12-16
**Phase :** Sprint 2 (16/12 → 20/01, objectif : données chargées et profilées, rapport de qualité v1). Branche : `feat/DL-46-mock-yooz` depuis `develop`. Commanditaire : FORTIL Infogérance.

## Où on en est

- Sprint 1 terminé : contrats v1 (DL-34, DL-35, DL-36, DL-113), données synthétiques v1 (DL-37, passé à « Terminé » dans Jira) et défauts avec vérité terrain (DL-38). ADR 005, 007, 008, 010, 011 adoptées ; 009 proposée.
- DL-46 codé : mock Yooz (`mocks/yooz/`, port 8003, `make mocks`, service `mock-yooz`). Jeton Keycloak (grant `password`), `dataReports`, `dataReports/data/{id}` (pagination `pageOffset`/`pageSize`, `lastExecutionDatetime`). 3 factures fictives cohérentes avec IFS ; `PO-9999` = commande orpheline.
- Choix DL-46 (option A) : Yooz ne permet pas de lire les commandes d'achat (import seulement). Les commandes sont lues dans le mock IFS ; chaque facture porte `YZ_ORDER_NUMBER_YZ_INVOICE` (reconstitué, voir `mocks/specs/yooz/SOURCE.md`).
- Collection Yooz : même collection que l'espace Postman tiers « TRG-Yooz » ; aucune doc officielle Yooz trouvée.
- Mocks : IFS (sans saisie des temps), Progessi (congés), Yooz (factures). 115 tests verts.

## Prochaine étape

- DL-46 : pousser la branche, ouvrir la PR vers `develop`, la faire relire (définition de terminé), puis passer le ticket à « Terminé ». Confirmer l'option A avec Youcef.
- Sprint 2 : DL-47 (mock Lucca, Aida), DL-51 (connecteur Lucca, Aida), DL-50 (connecteur Yooz, sans assigné) au-dessus de `contracts/connector.py` et du mock Yooz.
- DL-48 : saisie des temps IFS (`TimeCardManagerHandling`, quand Youcef aura accès à IFS).

## Points ouverts

- `.env.example` (non modifiable par Claude) : ajouter `YOOZ_MOCK_USERNAME`, `YOOZ_MOCK_PASSWORD`, `YOOZ_MOCK_APPLICATION_ID` ; retirer Hugging Face.
- Jira : fermer DL-114 (Space Hugging Face) ; assigner les tickets High sans assigné (DL-43, DL-49, DL-50, DL-52, DL-54 à DL-60).
- Yasser : déployer la stack sur le VPS (`.env`, `make up`, `docker stats`).
- Slide 9 de l'oral : « Microsoft Fabric (repli DuckDB) » contredit l'ADR-010.
- `contracts/v1/schema.json` à régénérer (Pydantic 2.14).
- OpenRouter : compte, crédit, clé avec limite. FORTIL : valider Odoo et Personio.
- Décisions en attente : orchestration (DL-70), interface (DL-62), fine-tuning (M2).
- Poste WSL de Yannis : `uv sync` derrière le proxy avec `SSL_CERT_FILE=/mnt/c/Users/T0334283/.claude/thales-ca.pem` ; `documentation/` ignoré en local seulement (non commité).

## Fichiers touchés pendant cette session

- `mocks/yooz/` (`app.py`, `seed.json`, `README.md`), `tests/unit/mocks/test_yooz_mock.py`
- `mocks/specs/yooz/SOURCE.md`, `Makefile` (cible `mocks`, `up`), `infra/docker-compose.yml` (`mock-yooz`)

Tests : `make test` (ou `uv run pytest -q`) ; mock Yooz : `uv run pytest -q tests/unit/mocks/test_yooz_mock.py`
