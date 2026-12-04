PORT ?= 8080
export PORT

.PHONY: run test

run:
	@trap 'docker compose down -v --remove-orphans' EXIT INT TERM; \
	docker compose up --build

test:
	@docker compose build api; \
	docker compose run --rm api pytest -q; \
	status=$$?; \
	docker compose down -v --remove-orphans; \
	exit $$status
