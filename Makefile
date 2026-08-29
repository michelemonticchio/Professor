.PHONY: up down logs shell test lint ingest eval

up:      ; docker compose up -d --build
down:    ; docker compose down
logs:    ; docker compose logs -f api
shell:   ; docker compose exec api bash
test:    ; docker compose exec api pytest -q
lint:    ; ruff check professore app tests evals
eval:    ; docker compose exec api python -m evals.harness --course $(COURSE)
ingest:  ; docker compose exec api python -m scripts.ingest --path $(PATH_) --course "$(NAME)"
