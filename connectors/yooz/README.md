# Connecteur Yooz

Rôle : lecture des factures fournisseurs validées (source du flux 1, DL-50). Code : `connector.py`, classe `YoozConnector` (interface `contracts/connector.py`). Spec : collection officielle Yooz Rising Public API, `mocks/specs/yooz/`.

## Opérations

| Objet | Lecture | Écriture |
| --- | --- | --- |
| `supplier_invoice` | `GET /yooz/v2/api/dataReports/data/{id}`, une ligne par facture | Refusée : Yooz est une source au M1 (`WriteResult.rejected`) |

- Le rapport « DataLift - Factures fournisseurs validées » est retrouvé par son nom (`GET dataReports`), une seule fois. On peut aussi passer `report_id`.
- Chaque ligne porte le numéro de commande d'achat dans `YZ_ORDER_NUMBER_YZ_INVOICE`. La commande est lue dans IFS : Yooz ne permet pas de lire les commandes (seulement `importPurchaseOrders`).
- Les enregistrements sont bruts (noms de champs Yooz). La conversion vers le modèle commun se fait dans `pipelines/` (DL-54).

## Authentification

Jeton Keycloak, grant `password`, client `yooz-public-api`, plus l'en-tête `applicationId` sur chaque appel. Le jeton est renouvelé 30 s avant son expiration, et une fois de plus si l'API répond 401.

Configuration (`YoozConnector.from_env()`), dans `.env` :

| Variable | Contenu |
| --- | --- |
| `YOOZ_BASE_URL` | URL de l'API (mock local : `http://localhost:8003`) |
| `YOOZ_USERNAME`, `YOOZ_PASSWORD` | Compte Yooz ; le mot de passe vient de l'environnement ou du coffre de secrets |
| `YOOZ_APPLICATION_ID` | Identifiant d'application (mock : `YOOZ_MOCK_APPLICATION_ID`) |

Pour le mock local, définir `YOOZ_PASSWORD` et `YOOZ_MOCK_PASSWORD` dans `.env` avec la même valeur. Ne pas utiliser une valeur réelle dans le dépôt.

## Pagination et lecture incrémentale

- `cursor` = numéro de page Yooz (`pageOffset`) ; `page_size` de 1 à 1 000.
- Une page pleine annonce une page suivante ; si elle est vide, Yooz répond 404, traité comme la fin.
- `last_execution` (date et heure) : seules les factures créées après sont lues (`lastExecutionDatetime`).

## Erreurs

| Réponse | Exception | Rejouable |
| --- | --- | --- |
| 400/401 sur le jeton, 401, 409 (contexte `applicationId`) | `AuthenticationError` | non |
| 429 | `RateLimitError` | oui |
| 5xx, réseau, délai dépassé | `SourceUnavailableError` | oui |
| Autre 4xx | `ConnectorError` | non |

Délai de 10 s par appel, 2 nouvelles tentatives sur erreur de connexion.

## Tests

`uv run pytest -q tests/unit/connectors/test_yooz_connector.py` : contre le mock Yooz en mémoire, sans réseau. Le connecteur passe `assert_read_contract` (`contracts/connector_contract.py`, ADR-012).
