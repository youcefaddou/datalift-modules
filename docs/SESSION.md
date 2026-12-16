# État de la session — DataLift modules

**Mis à jour :** 2026-12-16
**Phase :** Sprint 2 (16/12 → 20/01). Branche de référence : `develop` ; `main` reçoit les PR depuis `develop`.

## Où on en est

- Mocks : IFS, Progessi, Yooz (DL-46), Lucca (DL-47), Odoo. Connecteurs Yooz (DL-50), Lucca (DL-51) et Odoo (DL-125).
- Flux 1 : Odoo vers IFS (ADR-014). Flux 2 : Lucca vers IFS. PostgreSQL seul (ADR-010), orchestration Airflow (ADR-015).
- DL-49 : données synthétiques v2, profils `small` et `full`, sources AdventureWorks et SIRENE ; voir `synthetic_data/SOURCE.md`.
- Qualité : règles DL-43 et contrôles DL-55 à 58 ; rapport v1 DL-59 dans `reports/qualite/`.
- EF-81 / DL-44 : secrets des mocks dans `.env`, scan Gitleaks en CI (PR #11 fusionnée).

## Prochaine étape

- ADR-012 : `assert_read_contract` pour Progessi (DL-94). Lucca (DL-51) livré par l'équipe : à ajouter aux tests de contrat de DL-60.
- Sprint 2 : chacun choisit ses tickets. Youcef a fini DL-43, 50, 52, 54 à 59, 60 (`tests/contract/test_connectors_against_mocks.py`). DL-118 en cours : veille faite (Gemma 4 26B-A4B `:free` par défaut, GLM-5.3 à comparer, Qwen4-35B-A3B secours payant), mesure bloquée par DL-61 et le jeu de référence. Synchroniser les postes avec `develop` (DL-44 : secrets des mocks dans `.env`).
- VPS : accès équipe par tunnel SSH (ports locaux 15432, 18069), WireGuard abandonné (ADR-016 proposée). Comptes PostgreSQL personnels (rôle `equipe`) et Odoo créés. Odoo du VPS : profil `full` (12 000 factures, 5 000 fournisseurs) chargé en 8 min ; bronze → silver lancé depuis le poste de Youcef via le tunnel (lent : une écriture par aller-retour). Ne jamais lancer deux `load_odoo` en même temps (doublons de fournisseurs). Pas encore de commande de chargement (DAG Airflow à venir). Vérifier si `/opt/datalift/datalift-modules` est un clone git à jour.
- Yasser : déploiement VPS, un flux à la fois (`make up-flux1|2|3`, jamais `make up`), mesurer `docker stats`, puis adopter l'ADR-009. VPS reste en 2 Go.

## Points ouverts

- `.env.example` liste les variables de configuration ; ne jamais y mettre de secret réel. Les clés locales viennent de `.env`, les déploiements les injectent depuis le coffre.
- Faire valider Odoo et Personio par FORTIL. Interface : DL-62. Fine-tuning : M2.
- Chaque poste : `make sources` (~1 Go) pour obtenir les données sources locales.
- Conteneurs Podman locaux `dl-odoo` et `dl-odoo-db` : arrêt avec `podman stop dl-odoo dl-odoo-db`.
