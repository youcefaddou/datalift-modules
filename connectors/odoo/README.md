# Connecteur Odoo

Rôle : lecture des factures fournisseurs validées d'Odoo 19, source du flux 1 (DL-125, ADR-014). Code : `connector.py`, classe `OdooConnector`. API : JSON-2 (`mocks/specs/odoo/SOURCE.md`).

## Opérations

| Objet | Lecture | Écriture |
| --- | --- | --- |
| `supplier_invoice` | `account.move` (`move_type = in_invoice`, `state = posted`), avec ses lignes et la référence du fournisseur | Refusée : Odoo est une source |

Un enregistrement brut = la facture telle qu'Odoo la renvoie, plus deux clés ajoutées :

- `lines` : lignes produit (`account.move.line`, `display_type = product`) ;
- `partner_ref` : référence interne du fournisseur (`res.partner.ref`) = `SupplierId` IFS.

La commande d'achat IFS est le document d'origine (`invoice_origin`). Trois appels par page : factures, lignes, références fournisseurs.

## Configuration

| Variable | Contenu |
| --- | --- |
| `ODOO_BASE_URL` | Odoo réel : `http://localhost:8069` ; API simulée : `http://localhost:8005` |
| `ODOO_API_KEY` | Clé API lue depuis l'environnement ou un coffre (Odoo : Préférences > Sécurité du compte > Nouvelle clé API, 3 mois maximum) ; pour le mock, même valeur que `ODOO_MOCK_API_KEY` |
| `ODOO_DATABASE` | Nom de la base (en-tête `X-Odoo-Database`), facultatif s'il n'y en a qu'une |

## Pagination, lecture incrémentale, erreurs

- `cursor` = décalage (`offset`), tri par `id`, 1 à 1 000 factures par page.
- `last_execution` : seules les factures modifiées après (`write_date`, UTC).
- 401/403 : `AuthenticationError` ; 429 : `RateLimitError` ; 5xx et réseau : `SourceUnavailableError` (rejouables) ; autre 4xx : `ConnectorError`.

## Tests

- `uv run pytest -q tests/unit/connectors/test_odoo_connector.py` : contre l'API simulée, dont `assert_read_contract`.
- Contre un vrai Odoo : `ODOO_TEST_URL`, `ODOO_TEST_API_KEY`, `ODOO_TEST_DATABASE`, puis la même commande. Vérifié le 16/12/2026 sur Odoo 19.0 : 50 factures relues, montants identiques au jeu synthétique, même forme de données que l'API simulée.
