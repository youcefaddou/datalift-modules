# API simulée Odoo (JSON-2)

Factures fournisseurs validées d'Odoo 19, pour la CI et les postes sans vrai Odoo (DL-124, ADR-014).

```bash
export ODOO_MOCK_API_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run uvicorn mocks.odoo.app:app --port 8005    # ou make mocks
curl -s -X POST localhost:8005/json/2/account.move/search_read \
  -H "Authorization: bearer $ODOO_MOCK_API_KEY" -H "Content-Type: application/json" \
  -d '{"domain": [["state", "=", "posted"]], "fields": ["name", "ref", "amount_total"], "limit": 3}'
```

- Modèles : `res.partner`, `account.move`, `account.move.line`. Méthodes : `search_read`, `search`, `search_count`, `read`.
- Domaines : liste de `[champ, opérateur, valeur]` reliés par ET (`=`, `!=`, `in`, `not in`, `>`, `>=`, `<`, `<=`) ; un many2one se compare sur son id.
- Données : jeu synthétique v2 régénéré au démarrage (`DATALIFT_MOCK_SEED`, `DATALIFT_MOCK_PROFILE` = `small` ou `full`, `DATALIFT_MOCK_DEFECTS=1` pour les défauts injectés). La clé doit être injectée dans `ODOO_MOCK_API_KEY` ; aucun secret n'est défini par défaut. Pour utiliser le connecteur local, renseigner la même valeur dans `ODOO_API_KEY`.
- Formats et erreurs relevés sur un vrai Odoo 19 le 16/12/2026 : 401 « Invalid apikey », 404 modèle inconnu, 500 champ invalide, corps `{name, message, arguments, context, debug}`.

Vrai Odoo : `make odoo`, créer une clé API, puis `make load-odoo` (charge le même jeu v2 en factures validées).
