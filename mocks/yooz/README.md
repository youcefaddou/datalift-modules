# Mock Yooz

API simulée de Yooz Rising (source du flux 1 : factures fournisseurs vers IFS), limitée à la lecture des factures validées. Ce qui est vérifié et ce qui est reconstitué : `mocks/specs/yooz/SOURCE.md`.

```bash
export YOOZ_MOCK_PASSWORD="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
uv run uvicorn mocks.yooz.app:app --port 8003

TOKEN=$(curl -s -X POST http://localhost:8003/auth/realms/yooz/protocol/openid-connect/token \
  -d grant_type=password -d client_id=yooz-public-api \
  -d "username=$YOOZ_MOCK_USERNAME" -d "password=$YOOZ_MOCK_PASSWORD" | jq -r .access_token)
H=(-H "Authorization: Bearer $TOKEN" -H "applicationId: datalift-mock-application")

curl "${H[@]}" http://localhost:8003/yooz/v2/api/dataReports
curl "${H[@]}" "http://localhost:8003/yooz/v2/api/dataReports/data/0f6b5c2e-2b1d-4c7e-9a51-d47a1f000001?pageOffset=0&pageSize=50"
```

Ressources :

- `POST /auth/realms/yooz/protocol/openid-connect/token` : jeton (grant `password`, client `yooz-public-api`). Le mot de passe est obligatoire dans `YOOZ_MOCK_PASSWORD` ; le mock n'en définit aucun par défaut.
- `GET /yooz/v2/api/dataReports` : liste des rapports. Un seul rapport : « DataLift - Factures fournisseurs validées ».
- `GET /yooz/v2/api/dataReports/data/{id}` : une ligne par facture. Pagination `pageOffset` (numéro de page, 0 = première) et `pageSize` (1 à 1000, 1000 par défaut). `lastExecutionDatetime` ne garde que les factures créées après cette date (lecture incrémentale).

Chaque appel demande les en-têtes `Authorization: Bearer …` (sinon 401) et `applicationId` (sinon 409, comme dans la spec). Erreurs au format `{code, message, technicalDetails}`.

Commandes d'achat : Yooz les reçoit de l'ERP mais ne permet pas de les lire. Le flux 1 les lit dans le mock IFS (`PurchaseOrderSet`). Chaque facture porte le numéro de commande dans `YZ_ORDER_NUMBER_YZ_INVOICE`.

Données fictives dans `seed.json`, remises à zéro à chaque démarrage. Cohérence avec le mock IFS : fournisseurs `SUP-0001` et `SUP-0002`, commandes `PO-0001` et `PO-0002` présentes dans IFS ; `PO-9999` absente (cas « référence orpheline »).
