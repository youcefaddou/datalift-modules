.PHONY: setup test lint format mocks sources synth synth-defects quality-report up down odoo load-odoo

setup: ## Installe les dépendances (prérequis : uv)
	@command -v uv >/dev/null || { echo "uv manquant : curl -LsSf https://astral.sh/uv/install.sh | sh"; exit 1; }
	uv sync --locked

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

mocks: ## IFS sur :8001, Progessi sur :8002, Yooz sur :8003, Lucca sur :8004, Odoo (simulé) sur :8005 (Ctrl+C pour tout arrêter)
	uv run uvicorn mocks.ifs.app:app --port 8001 & \
	uv run uvicorn mocks.progessi.app:app --port 8002 & \
	uv run uvicorn mocks.yooz.app:app --port 8003 & \
	uv run uvicorn mocks.lucca.app:app --port 8004 & \
	uv run uvicorn mocks.odoo.app:app --port 8005 & \
	wait

sources: ## Télécharge AdventureWorks et le stock SIRENE (~1 Go), construit les extraits
	uv run python -m synthetic_data.sources

synth: ## Données synthétiques v2 dans synthetic_data/output/v2/<PROFILE> (PROFILE=small|full, SEED=42)
	uv run python -m synthetic_data.generator --seed $(or $(SEED),42) --profile $(or $(PROFILE),small)

synth-defects: ## Données v1 avec défauts + ground_truth.json dans synthetic_data/output/v1_defects
	uv run python -m synthetic_data.build_defects --seed $(or $(SEED),42)

quality-report: synth-defects ## Rapport de qualité v1 (HTML, CSV, JSON) dans reports/qualite/
	uv run python -m pipelines.quality_report --data synthetic_data/output/v1_defects

COMPOSE := docker compose -f infra/docker-compose.yml --env-file .env

up: ## PostgreSQL + mocks dans Docker (variables lues dans .env)
	$(COMPOSE) up -d --build postgres mock-ifs mock-progessi mock-yooz mock-lucca mock-odoo

odoo: ## Odoo : installe Facturation et Notes de frais au premier lancement, puis démarre
	$(COMPOSE) run --rm odoo odoo -d odoo -i account,hr_expense --without-demo=all --stop-after-init
	$(COMPOSE) up -d odoo

down: ## Arrête la stack sans supprimer les données
	$(COMPOSE) down

load-odoo: ## Charge les factures fournisseurs du jeu v2 dans Odoo (ODOO_BASE_URL, ODOO_API_KEY dans .env)
	uv run python -m synthetic_data.load_odoo --profile $(or $(PROFILE),small)
