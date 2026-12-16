# Mock Lucca

API simulée de Lucca (source du flux 2, Lucca vers IFS), en lecture seule. Elle suit la spécification officielle `mocks/specs/lucca/real_openapi_specs.json` (version d'API `2024-11-01`) ; la source et la date de récupération sont dans `mocks/specs/lucca/SOURCE.md`.

## Lancer

```bash
uv run uvicorn mocks.lucca.app:app --port 8004   # seul
make mocks                                        # avec IFS, Progessi et Yooz
make up                                           # dans Docker, service mock-lucca
```

## Appeler

Toutes les routes demandent un jeton OAuth (client credentials). Le client id peut être défini par `LUCCA_MOCK_CLIENT_ID`. Le secret doit être injecté dans `LUCCA_MOCK_CLIENT_SECRET` ; aucun secret n'est défini par défaut. Pour utiliser le connecteur local, renseigner la même valeur dans `LUCCA_CLIENT_SECRET`.

```bash
TOKEN=$(curl -s -X POST http://localhost:8004/connect/token \
  -d grant_type=client_credentials -d "client_id=$LUCCA_MOCK_CLIENT_ID" -d "client_secret=$LUCCA_MOCK_CLIENT_SECRET" \
  | python3 -c "import json,sys; print(json.load(sys.stdin)['access_token'])")

curl -H "Authorization: Bearer $TOKEN" "http://localhost:8004/lucca-api/employees?status=active&limit=2"
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8004/lucca-api/employments?employee.id=1001"
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8004/lucca-api/departments/301"
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8004/lucca-api/job-positions?employment.id=2000,2001"
curl -H "Authorization: Bearer $TOKEN" "http://localhost:8004/lucca-api/employees?applicableJobPosition.department.id=301"
```

## Routes servies

| Route | Filtres | Tri (`-` = décroissant) | `limit` max |
| --- | --- | --- | --- |
| `GET /lucca-api/employees` | `id`, `email` (`null` = sans email), `status`, `applicableJobPosition.department.id`, `lastUpdatedAt` | `id`, `familyName`, `createdAt` (plusieurs, séparés par des virgules) | 1000 |
| `GET /lucca-api/employments` | `id`, `employee.id`, `legalEntity.id`, `status` | `id`, `start.date`, `end.date` | 1000 |
| `GET /lucca-api/departments` | `search` (nom), `isArchived` | une seule valeur : `id`, `name` | 100 |
| `GET /lucca-api/job-positions` | `id`, `employment.id`, `department.id`, `manager.id` (`null` = sans manager), `status` | `id`, `startsOn`, `endsOn` | 1000 |

Chaque liste a aussi sa lecture par identifiant : `/lucca-api/{ressource}/{id}`. Les filtres à plusieurs valeurs prennent une liste séparée par des virgules (`status=active,upcoming`). Un paramètre inconnu est ignoré.

`lastUpdatedAt` : intervalle `début--fin`, fin exclue, chaque borne au format `2026-10-01T00:00:00Z` (secondes et fuseau obligatoires) ou `..` pour une borne ouverte. Exemple : `lastUpdatedAt=2026-10-01T00:00:00Z--..` pour les collaborateurs modifiés depuis le 1er octobre.

Lien collaborateur vers service : le collaborateur pointe vers son poste actuel (`applicableJobPosition`), qui porte le service (`department`). Pour les postes d'un collaborateur, filtrer par contrat : `job-positions?employment.id=…`.

- Pagination : `limit` (25 par défaut) et `page`, un curseur à reprendre tel quel dans `links.next.href` ou `links.prev.href`.
- Erreurs au format `application/problem+json` : 400 (paramètre invalide), 401 (jeton absent ou expiré), 404 (identifiant inconnu).
- Chaque réponse porte l'en-tête `Api-Version: 2024-11-01`.

## Données

`seed.json`, rechargé à chaque démarrage : 5 collaborateurs (`EMP-0001` à `EMP-0005`, les deux premiers existent aussi dans le mock IFS), 6 contrats (Alice a un ancien contrat terminé et un contrat en cours), 4 services sur deux niveaux, dont un archivé, et 6 postes, un par contrat (Alice a donc un ancien poste au Support et un poste actuel à la Direction).

## Hors périmètre

- Écriture (`POST`, `PATCH`) et filtres de dates autres que `lastUpdatedAt` sur `employees` (`start.date.between`, `startsOn`…).
- Filtre `employment.employee.id` : absent de la liste des filtres de la spec, donc non servi. Le lien `links.jobPositions` d'un collaborateur, repris de l'exemple de la spec, l'utilise : le suivre renvoie tous les postes.
- `legal-entities`, `employment-templates`, `business-establishments` : simples références dans les contrats et les postes.
- `embedded` vaut toujours `null`.

## Tests

```bash
uv run pytest -q tests/unit/mocks/test_lucca_mock.py tests/contract/test_lucca_mock_contract.py
```

Le test de contrat valide chaque réponse contre le schéma déclaré dans la spécification officielle.
