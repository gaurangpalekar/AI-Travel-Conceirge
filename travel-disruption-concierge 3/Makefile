.PHONY: up down logs seed test fmt reset

up:
	cp -n .env.example .env || true
	docker compose up --build

down:
	docker compose down -v

logs:
	docker compose logs -f backend

seed:
	docker compose exec backend python -m app.seed --reset

test:
	docker compose exec backend pytest -q

reset:
	curl -sX POST http://localhost:8000/api/demo/reset | head -c 200

demo:
	curl -sX POST http://localhost:8000/api/demo/scenario/missed-connection \
	  -H 'Content-Type: application/json' \
	  -d '{"trip_code":"TRIP-BOM-LHR-001"}' | head -c 400
