# État de la session — DataLift modules

**Mis à jour :** 2026-12-16
**Phase :** Sprint 2 (16/12 → 20/01). Branche de référence : `develop` ; `main` reçoit les PR depuis `develop`.

## Où on en est

- Mocks : IFS, Progessi, Yooz (DL-46), Lucca (DL-47), Odoo. Connecteurs Yooz (DL-50), Lucca (DL-51) et Odoo (DL-125).
- Flux 1 : Odoo vers IFS (ADR-014). Flux 2 : Lucca vers IFS. PostgreSQL seul (ADR-010), orchestration Airflow (ADR-015).
- DL-49 : données synthétiques v2, profils `small` et `full`, sources AdventureWorks et SIRENE ; voir `synthetic_data/SOURCE.md`.
- Qualité : règles DL-43 et contrôles DL-55 à 58 ; rapport v1 DL-59 dans `reports/qualite/`.
- EF-81 / DL-44 : configuration des secrets et scan Gitleaks en CI en cours d’intégration ; valider en PR après résolution du conflit avec `develop`.

## Prochaine étape

- Ouvrir la PR de `feature/DL-44-hide-secrets` vers `develop`, puis attendre la revue et la CI pour EF-81 / DL-44.
- Yasser : déploiement VPS, un flux à la fois (`make up-flux1|2|3`), mesurer `docker stats` ; VPS limité à 2 Go.
- Sprint 2 : choisir les prochains tickets parmi DL-60 et DL-118 ; synchroniser les postes avec `develop`.

## Points ouverts

- `.env.example` liste les variables de configuration ; ne jamais y mettre de secret réel. Les clés locales viennent de `.env`, les déploiements les injectent depuis le coffre.
- Faire valider Odoo et Personio par FORTIL. Interface : DL-62. Fine-tuning : M2.
- Chaque poste : `make sources` (~1 Go) pour obtenir les données sources locales.
- Conteneurs Podman locaux `dl-odoo` et `dl-odoo-db` : arrêt avec `podman stop dl-odoo dl-odoo-db`.
