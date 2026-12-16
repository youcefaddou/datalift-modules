# infra

Un seul Docker Compose, `infra/docker-compose.yml`, pour les postes et le VPS Hetzner CPX12. Limite de mémoire par service : ADR-009.

## Lancer

Depuis la racine du dépôt, avec un `.env` copié depuis [.env.example](../.env.example). `POSTGRES_PASSWORD`, `ODOO_DB_PASSWORD` et les secrets des mocks (IFS, Yooz, Lucca, Odoo) doivent être définis. Pour les tests de connecteurs locaux, faire correspondre les identifiants du connecteur avec ceux du mock.

```bash
cp .env.example .env
make up        # poste local : PostgreSQL + tous les mocks
make up-flux1  # VPS : PostgreSQL + Odoo + mock IFS (flux 1)
make up-flux2  # VPS : PostgreSQL + mocks Lucca et IFS (flux 2)
make up-flux3  # VPS : PostgreSQL + mocks Progessi et IFS (flux 3)
make odoo    # Odoo Notes de frais (installe ou met à jour le module, puis démarre)
make down    # arrête sans supprimer les données
```

Pour supprimer aussi les données : `docker compose -f infra/docker-compose.yml --env-file .env down -v`.

Ports, liés à `127.0.0.1` : PostgreSQL `${POSTGRES_PORT:-5432}`, mock IFS 8001, mock Progessi 8002, Odoo 8069. Sur le VPS, par tunnel SSH : `ssh -L 8069:127.0.0.1:8069 <utilisateur>@<IP>`.

Mémoire par service : `docker stats --no-stream`.
