# ADR-014 — Odoo Facturation devient la source du flux 1

- **Statut :** adoptée
- **Date :** 2026-12-16
- **Auteur :** Youcef Addou

## Contexte

Le flux 1 (factures fournisseurs vers IFS) partait de Yooz. Yooz n'est accessible qu'avec un compte client : on n'en a pas. La chaîne Yooz fonctionne contre une API simulée, construite depuis la collection officielle (DL-46, DL-50), mais elle n'a jamais été confrontée au vrai logiciel. Odoo Community 19 est déjà dans le projet (ADR-007), gratuit, auto-hébergé, avec une API externe officielle (JSON-2) : un vrai logiciel qui tourne, sur lequel on peut tout vérifier.

## Options étudiées

1. **Garder Yooz** (API simulée) comme source du flux 1.
   - Avantages : correspond aux outils de FORTIL ; chaîne déjà faite.
   - Inconvénients : jamais testée contre le vrai Yooz ; démo sur une simulation seulement.
2. **Passer le flux 1 sur Odoo Facturation** (factures fournisseurs, `account.move`).
   - Avantages : vrai logiciel, vraie API, vraies règles (validation, taxes, arrondis) ; démo convaincante ; aucun compte à obtenir.
   - Inconvénients : FORTIL utilise Yooz, pas Odoo, pour ses factures ; Odoo consomme de la mémoire sur le VPS (640 Mo, ADR-009) ; connecteur et conversion à refaire.

## Décision

Option 2, décidée par le chef de projet. Le flux 1 devient « Odoo vers IFS » : factures fournisseurs validées (`account.move`, `move_type = in_invoice`, `state = posted`).

- Le fournisseur est rapproché par sa référence interne (`res.partner.ref`, égale au `SupplierId` IFS).
- La commande d'achat IFS est portée par le document d'origine de la facture (`invoice_origin`, égal à l'`OrderNo` IFS) : les commandes restent dans IFS, le module Achats d'Odoo n'est pas installé.
- Le numéro de facture du fournisseur est la référence de la facture (`ref`).

Yooz reste au catalogue (niveaux 1 et 2 : spec, API simulée, connecteur). Son code est conservé.

Pour la CI et les postes sans Odoo, une API JSON-2 simulée (`mocks/odoo/`) reproduit les réponses relevées sur un vrai Odoo 19.

## Conséquences

- Nouveaux tickets : DL-124 (instance, API simulée, données), DL-125 (connecteur et conversion).
- `docs/CONTEXT.md`, `README.md` et le support d'oral M1 à mettre à jour : source du flux 1 = Odoo.
- À présenter à FORTIL : le flux réel de FORTIL reste Yooz ; DataLift le couvre au niveau API simulée.
- Odoo sert maintenant deux flux : factures fournisseurs (M1) et notes de frais (M2, ADR-007).
- À surveiller : clé API Odoo valable 3 mois au plus ; XML-RPC et JSON-RPC retirés en Odoo 22, on n'utilise que JSON-2.
