# Politique des données — DataLift (dépôt modules)

## Règle principale

**Aucune donnée réelle dans ce dépôt ni dans les environnements de l'équipe.**

## Données autorisées

- Données synthétiques générées par `synthetic_data/`.
- Données publiques sous licence ouverte qui servent à les générer : raisons sociales de la base SIRENE (personnes morales uniquement) et structure d'AdventureWorks. Sources et licences dans `synthetic_data/SOURCE.md`.
- Spécifications publiques des API (OpenAPI, JSON, collections Postman) dans `mocks/specs/`, avec leur source et leur date dans un `SOURCE.md`.
- Extraits anonymisés de FORTIL Infogérance pour le pilote, selon la procédure de l'ADR-011 : jamais commités, jamais envoyés à un LLM, supprimés après le pilote.

## Avant d'ajouter une spécification d'API

- Vérifier qu'elle provient de la documentation publique de l'éditeur ou d'une collection publique.
- Vérifier les conditions d'utilisation de la documentation.
- Ne jamais inclure de jeton, clé ou identifiant présent dans une collection Postman : les remplacer par des variables.

## Données personnelles

- Les noms de personnes sont inventés par Faker : réalistes, mais rattachés à aucune personne réelle.
- Les coordonnées ne permettent de joindre personne : emails sur le domaine réservé `exemple.invalid`, téléphones dans la plage ARCEP réservée à la fiction (06 39 98 xx xx), IBAN de test.
- SIRENE : jamais d'entrepreneur individuel (catégorie juridique 1xxx), dont la dénomination est un nom de personne.
- Les vraies données personnelles sont interdites, y compris "juste pour tester".

## Secrets

- Dans `.env` uniquement, jamais commité.
- Si un secret a été commité par erreur : le signaler immédiatement au chef de projet, le révoquer, puis nettoyer l'historique.

## Incident

Toute fuite ou suspicion de donnée réelle est signalée immédiatement au chef de projet.
