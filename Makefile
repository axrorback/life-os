# Short names for the commands in docs/development.md and docs/deployment.md.
export APP_VERSION ?= $(shell git describe --tags --always --dirty 2>/dev/null || echo dev)

.PHONY: help env-dev env-prod up deploy down logs ps test lint schema backup shell
help: ## Show this list
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | sed 's/:.*##/\t/'
env-dev: ## Create .env for development
	scripts/init-env.sh dev
env-prod: ## Create .env for a server
	scripts/init-env.sh prod
up: ## Build and start everything
	docker compose up -d --build
deploy: ## Update a server: pull, build, restart what changed
	git pull --ff-only
	$(MAKE) up
	docker image prune -f
down: ## Stop everything; data stays
	docker compose down
logs: ## Follow the logs
	docker compose logs -f --tail 100
ps: ## Show the state of every service
	docker compose ps
test: ## Run all tests (development setup)
	docker compose run --rm -e POSTGRES_DB=mylifeos django-api python -m pytest -q
	docker compose run --rm --no-deps telegram-bot python -m pytest -q
	docker compose run --rm --no-deps react-web npm test
lint: ## Check code style and types (development setup)
	docker compose run --rm --no-deps django-api ruff check .
	docker compose run --rm --no-deps telegram-bot ruff check .
	docker compose run --rm --no-deps react-web npm run typecheck
schema: ## Regenerate docs/openapi.yml and the TypeScript types after an API change
	docker compose run --rm --no-deps -T django-api python manage.py spectacular > docs/openapi.yml
	cd frontend && npm run api:types
backup: ## Make a database backup now
	docker compose exec django-api python manage.py backup_now
shell: ## Django shell
	docker compose exec django-api python manage.py shell
