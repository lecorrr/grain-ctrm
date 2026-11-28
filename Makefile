.PHONY: check up seed down

## Every check CI runs, backend and frontend.
check:
	$(MAKE) -C backend check
	cd frontend && npm run check

up:
	docker compose up -d --build

seed:
	docker compose exec web python manage.py seed_demo

down:
	docker compose down
