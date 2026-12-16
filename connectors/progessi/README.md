# Connecteur Progessi

Rôle : lecture des feuilles de temps validées (flux 3). Dépend du flux 2 : le collaborateur doit exister dans IFS.

Opérations : [à compléter depuis la spec]
Authentification : [à compléter]
Limites connues : [à compléter]

La clé est lue depuis `PROGESSI_API_KEY` via `connectors.config.progessi_credentials()`.
En déploiement, injecter cette variable depuis le coffre de secrets.
