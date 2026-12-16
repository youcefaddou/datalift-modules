# État de la session — DataLift modules

> Fichier court (40 lignes max), réécrit à chaque `/handoff`. Ne pas y mettre d'historique.

**Mis à jour :** 2026-12-16 (fin de Ydays 3)
**Phase :** Sprint 2 clôturé par Youcef. Sprint 3 à démarrer. Branche : `develop` (vers `main` par PR). Commanditaire : FORTIL Infogérance.

## Où on en est

- Mocks : IFS, Progessi, Yooz, Lucca, Odoo. Connecteurs Yooz (DL-50), Lucca (DL-51, Aida), Odoo (DL-125). Secrets des mocks dans `.env`, Gitleaks en CI (DL-44, Ilyes).
- Chaîne du flux 1 (ADR-014) : connecteur → bronze → silver + `silver_identity_map` → qualité → rapport v1. Orchestration Airflow (ADR-015) pas encore codée.
- Tests de contrat (DL-60) : `tests/contract/test_connectors_against_mocks.py`, Yooz et Odoo ; un champ `required` absent fait échouer. Les schémas des connecteurs exigent tous les champs lus par silver.
- VPS (`2.29.165.60`, pile dans `/opt/datalift/datalift-modules`) : accès équipe par tunnel SSH, WireGuard retiré (ADR-016 **proposée**). Comptes SSH limités (5432, 8069), rôles PostgreSQL personnels (rôle `equipe`), comptes Odoo (droits complets, rôle User). Mot de passe `datalift` changé.
- Odoo du VPS (base `odoo`) : profil `full` chargé (12 000 factures, 5 000 fournisseurs, 0 doublon).
- DL-118 : veille OpenRouter postée sur Jira (Gemma 4 26B-A4B `:free` par défaut, GLM-5.3 à comparer, Qwen4-35B-A3B en secours payant). Mesure non faite : clé OpenRouter (DL-61) et jeu de référence absents.

## Prochaine étape

1. Vérifier la fin du chargement bronze → silver du profil `full` (lancé à 15:30 depuis le terminal de Youcef via le tunnel, encore en cours à 16:10). Contrôle : `SELECT count(*) FROM bronze_odoo_supplier_invoice;` (attendu : 50 + 12 000) et `silver_supplier_invoice` (12 000). S'il a été coupé, rien n'est écrit : relancer.
2. Fin de séance : PR de `feature/DL-53-bronze-profiler` (Asmae, ticket « Terminé » mais code hors `develop`) ; DL-70 à passer « Terminé » ; ticket VPS pour Yasser ; assignations Jira ≠ auteurs (DL-48, 50, 55 à 58, 60, 124, 125) à confirmer.
3. Sprint 3 : DAG Airflow du flux 1 (exécuté sur le VPS, pour éviter la lenteur du tunnel), DL-63 (catalogue des schémas), DL-62 (ADR interface, 2 options à proposer), ajouter Lucca aux tests de contrat (DL-60), `assert_read_contract` pour Progessi (DL-94).
4. Valider ou amender l'ADR-016.

## Points ouverts

- Yasser : comptes SSH des 3 derniers membres ; mises à jour système et redémarrage du VPS (28 paquets) ; `make down && make up-flux1` après `git pull` (Progessi tourne encore) ; mesurer `docker stats` puis adopter l'ADR-009.
- Vérifier que `/opt/datalift/datalift-modules` est un clone git à jour (`git status`, `git log -1`).
- Odoo du VPS : changer le mot de passe `admin` si ce n'est pas fait. Clé d'API de chargement dans `~/.config/datalift/vps-odoo.env` (poste de Youcef, hors dépôt).
- `load_odoo` : ne jamais lancer deux exemplaires en même temps (doublons de fournisseurs le 16/12, nettoyés).
- Clé SSH d'Ilyes régénérée (l'ancienne clé privée avait circulé).
- OpenRouter : compte, crédit, clé (DL-61). FORTIL : valider Odoo et Personio. Fine-tuning : M2.
- Chaque poste : `make sources` (~1 Go), sinon fournisseurs Faker. `make` absent sur le poste de Youcef (`sudo apt install make`).
- Conteneurs Podman locaux `dl-odoo` et `dl-odoo-db` arrêtés (données conservées) ; relance : `podman start dl-odoo-db dl-odoo`.

## Fichiers touchés récemment

- `tests/contract/test_connectors_against_mocks.py`, `connectors/odoo/connector.py`, `connectors/yooz/connector.py` (DL-60)
- `docs/decisions/ADR-016-acces-vps-tunnel-ssh.md`, `infra/docker-compose.yml` (commentaire tunnel)

Tests : `uv run pytest -q` (ou `make test`) ; contrats : `uv run pytest -q tests/contract`.
