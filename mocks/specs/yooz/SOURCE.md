# Source de la spécification

- Éditeur : Yooz
- Format : collection Postman v2.1 (`yooz_public_api.postman_collection.json`, « Yooz Rising Public API », 222 requêtes, préfixe `yooz/v2/api`)
- Authentification : OAuth2 (Keycloak, realm `yooz`, grant password)
- Lien : collection officielle « Yooz Rising Public API », fournie par Youcef Addou. Également publiée dans l'espace Postman public « TRG-Yooz » (https://www.postman.com/trgwareenan/trg-yooz/collection/beveb3f/yooz-rising-public-api-of-your-application-certifadmintrgwareenanboonchan).
- Date de récupération : [à compléter, ajoutée au dépôt le 2026-10-14]
- Conditions d'utilisation vérifiées : [à vérifier]
- Jetons et identifiants retirés de la collection : oui (vérifié les 2026-10-14 et 2026-10-15 : uniquement des valeurs fictives `<token>`, `<string>`, aucun JWT ni email en clair)

## Périmètre utile (flux 1 : factures fournisseurs vers IFS)

- Exports des factures traitées : `exportResults`, `exportResults/{generatedFileId}`, `dataReports`.
- Référentiels à rapprocher d'IFS : `YZ_SUPPLIER`, `YZ_CURRENCY`, `YZ_TAX_PROFILE`, `YZ_ACCOUNT`, `YZ_PAYMENT_METHOD`, `YZ_INVOICE_CATEGORY` (`/referentials/{referentialCode}`).
- Organisation : `orgUnits`, `users`, `userGroups`, `dimensionSets` (axes analytiques).

## Mock (`mocks/yooz/`)

Vérifié dans la collection :

- Jeton Keycloak `POST /auth/realms/yooz/protocol/openid-connect/token`, grant `password`, `client_id=yooz-public-api`.
- En-têtes `Authorization` et `applicationId` ; 409 quand `applicationId` manque.
- `GET dataReports` (champs `reportId`, `name`, `isMultiTenant`, `creator`).
- `GET dataReports/data/{dataReportId}` : champs d'une ligne « document », pagination `pageOffset` / `pageSize` (1000 maximum et par défaut), `lastExecutionDatetime`, 404 si rapport inconnu ou pagination invalide, 500 si `pageOffset` négatif.
- Aucune lecture des commandes d'achat : seulement `POST orgUnits/{orgUnitCode}/importPurchaseOrders`.

Reconstitué (absent de la collection) :

- Le rapport « factures validées » : le filtre sur la validation est supposé configuré côté Yooz.
- Champs `YZ_INVOICE_NUMBER_YZ_INVOICE`, `YZ_INVOICE_DATE_YZ_INVOICE`, `YZ_DUE_DATE_YZ_INVOICE`, `YZ_ORDER_NUMBER_YZ_INVOICE` (nommés sur le modèle `YZ_<CHAMP>_YZ_<BLOC>`).
- Contenu de `YZ_INVOICE_LINE` (`lineNumber`, `description`, `amount`, `taxCode`, `taxAmount`) : la collection ne détaille pas cette structure.
- `lastExecutionDatetime` filtre sur `creationDate` (sans fuseau horaire : lu en UTC ; date invalide : 400 `INVALID_DATETIME`) ; 404 quand `pageOffset` dépasse la dernière page.
- Codes d'erreur (`DATA_REPORT_NOT_FOUND`, `INVALID_PAGINATION`, `PAGE_NOT_FOUND`, `NEGATIVE_PAGE_OFFSET`, `UNAUTHORIZED`, `USER_CONTEXT`, `INVALID_DATETIME`) : la collection ne donne que `"code": "<string>"`.
- Erreurs du jeton au format Keycloak standard `{error, error_description}` : absentes de la collection.
