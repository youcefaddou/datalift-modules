# Connecteur Lucca

Rôle : lecture des collaborateurs (créations, modifications, départs). Lucca est l'outil maître des collaborateurs (flux 2, Lucca vers IFS). Code : `connector.py`, classe `LuccaConnector` (DL-51). API : Lucca `2024-11-01` (`mocks/specs/lucca/real_openapi_specs.json`), simulée par `mocks/lucca/`.

## Opérations

| Objet | Lecture | Écriture |
| --- | --- | --- |
| `employee` | `GET /lucca-api/employees`, trié par `id` | Refusée : Lucca est une source |

Un enregistrement brut = le collaborateur tel que Lucca le renvoie, sans transformation. La conversion vers le modèle commun est faite par `pipelines/silver.py` (`lucca_employee`) ; `employeeNumber` est le matricule IFS (`EmpNo`).

## Créations, modifications, départs

Le connecteur ne les distingue pas : il lit les collaborateurs modifiés et chaque enregistrement porte de quoi décider en aval.

| Cas | Comment le reconnaître |
| --- | --- |
| Création | `createdAt` postérieur à la dernière exécution |
| Modification | `lastUpdatedAt` postérieur à la dernière exécution, `createdAt` antérieur |
| Départ | `status = deactivated` (plus de contrat en cours) |
| Arrivée à venir | `status = upcoming` (contrat qui commence plus tard) |

## Configuration

| Variable | Contenu |
| --- | --- |
| `LUCCA_BASE_URL` | URL du compte Lucca (`https://<compte>.ilucca.net`) ; API simulée : `http://localhost:8004` |
| `LUCCA_CLIENT_ID` | Identifiant du client OAuth ; API simulée : `datalift-mock` |
| `LUCCA_CLIENT_SECRET` | Secret du client OAuth, fourni par l'environnement ou le coffre de secrets |
| `LUCCA_TOKEN_URL` | Facultatif. Par défaut `<LUCCA_BASE_URL>/connect/token` (API simulée) ; Lucca réel : `https://accounts.world.luccasoftware.com/connect/token` |

Portée nécessaire côté Lucca : `employees.readonly`. Pour le mock local, définir `LUCCA_CLIENT_SECRET` et `LUCCA_MOCK_CLIENT_SECRET` dans `.env` avec la même valeur. Ne pas utiliser une valeur réelle dans le dépôt.

```python
from connectors.lucca.connector import EMPLOYEE, LuccaConnector

connector = LuccaConnector.from_env()  # lecture complète
connector = LuccaConnector.from_env(last_execution=since)  # lecture incrémentale
for employee in connector.read(EMPLOYEE):
    ...
```

## Authentification, pagination, lecture incrémentale, erreurs

- Jeton OAuth (client credentials), gardé en mémoire et renouvelé 30 s avant son expiration ; un 401 le renouvelle une fois. En-tête `Api-Version: 2024-11-01` sur chaque appel.
- `cursor` = valeur `page` de `links.next.href` (curseur opaque de Lucca), 1 à 1 000 collaborateurs par page.
- `last_execution` : seuls les collaborateurs modifiés depuis (filtre `lastUpdatedAt=<date UTC>--..`). La date est arrondie à la seconde inférieure : un collaborateur peut être relu, jamais oublié. Une date sans fuseau est lue comme UTC.
- 401/403 : `AuthenticationError` ; 429 : `RateLimitError` ; 5xx et réseau : `SourceUnavailableError` (rejouables) ; autre 4xx : `ConnectorError`.

## Limites connues

- Seuls les collaborateurs sont lus : contrats (`employments`), services (`departments`) et postes (`job-positions`) ne le sont pas encore.
- Testé contre l'API simulée uniquement, pas contre un vrai compte Lucca.

## Tests

`uv run pytest -q tests/unit/connectors/test_lucca_connector.py` : contre l'API simulée, dont `assert_read_contract` et la lecture de tous les collaborateurs du jeu synthétique v2 (avec et sans défauts).
