from __future__ import annotations

from app.seed import DEMO_TRIP_CODE


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] in {"ok", "degraded"}
    assert body["providers"]["flight"] == "mock"


def test_trip_detail_exposes_the_connection_maths(client, trip):
    body = client.get(f"/api/trips/{DEMO_TRIP_CODE}").json()
    assert body["code"] == DEMO_TRIP_CODE
    assert len(body["flights"]) == 2
    assert body["hotels"][0]["provider_ref"] == "HTL-LON-9021"
    connection = body["connections"][0]
    assert connection["available_minutes"] == 90
    assert connection["required_minutes"] == 85
    assert connection["feasible"] is True
    assert connection["risk"] == "TIGHT"  # legal on paper, five minutes of slack


def test_policy_round_trip(client, trip):
    updated = client.put(
        f"/api/policy/{DEMO_TRIP_CODE}", json={"max_stops": 2, "blocked_airlines": ["ek"]}
    ).json()
    assert updated["max_stops"] == 2
    assert updated["blocked_airlines"] == ["EK"]
    assert client.get(f"/api/policy/{DEMO_TRIP_CODE}").json()["max_stops"] == 2


def test_policy_weights_are_normalised(client, trip):
    updated = client.put(
        f"/api/policy/{DEMO_TRIP_CODE}",
        json={"weight_cost": 2, "weight_arrival": 2, "weight_stops": 2, "weight_airline": 2, "weight_risk": 2},
    ).json()
    total = sum(updated[k] for k in ("weight_cost", "weight_arrival", "weight_stops", "weight_airline", "weight_risk"))
    assert abs(total - 1.0) < 0.001


def test_core_demo_scenario_end_to_end(client, trip):
    response = client.post(
        "/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE}
    )
    assert response.status_code == 200
    first = response.json()["first_delivery"]
    assert first["duplicate"] is False
    assert first["disruption"]["type"] == "MISSED_CONNECTION"
    assert first["recovery_started"] is True

    run_id = first["run"]["id"]
    run = client.get(f"/api/recovery/runs/{run_id}").json()
    assert run["state"] == "COMPLETED"
    assert run["hotel_updated"] is True
    assert run["notified"] is True
    assert len(run["bookings"]) == 1

    offers = client.get(f"/api/recovery/runs/{run_id}/offers").json()
    assert offers["counts"]["searched"] >= 15
    assert len(offers["top"]) == 3
    assert offers["selected_offer_id"] == run["selected_offer_id"]
    assert any(o["rejections"] for o in offers["rejected"])


def test_duplicate_delivery_starts_only_one_recovery(client, trip):
    body = client.post(
        "/api/demo/scenario/duplicate-event", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    assert body["first_delivery"]["duplicate"] is False
    assert body["second_delivery"]["duplicate"] is True
    assert body["second_delivery"]["run"] is None

    runs = client.get("/api/recovery/runs").json()["runs"]
    assert len(runs) == 1


def test_partial_failure_screen_data_and_retry(client, trip):
    body = client.post(
        "/api/demo/scenario/hotel-failure", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    run_id = body["first_delivery"]["run"]["id"]
    run = client.get(f"/api/recovery/runs/{run_id}").json()
    assert run["state"] == "PARTIAL_SUCCESS"
    assert run["manual_actions"]

    client.put("/api/demo/config", json={"hotel_update_fails": False})
    retry = client.post(f"/api/recovery/runs/{run_id}/retry-hotel")
    assert retry.status_code == 200
    assert client.get(f"/api/recovery/runs/{run_id}").json()["state"] == "COMPLETED"


def test_no_alternatives_scenario(client, trip):
    body = client.post(
        "/api/demo/scenario/no-alternatives", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    run_id = body["first_delivery"]["run"]["id"]
    run = client.get(f"/api/recovery/runs/{run_id}").json()
    assert run["state"] == "FAILED_NO_OPTIONS"
    assert run["manual_actions"]


def test_cancellation_scenario(client, trip):
    body = client.post(
        "/api/demo/scenario/cancellation", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    disruption = body["first_delivery"]["disruption"]
    assert disruption["type"] == "CANCELLATION"
    run_id = body["first_delivery"]["run"]["id"]
    assert client.get(f"/api/recovery/runs/{run_id}").json()["state"] in {
        "COMPLETED",
        "PARTIAL_SUCCESS",
    }


def test_metrics_and_audit(client, trip):
    client.post("/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE})
    metrics = client.get("/api/metrics").json()
    assert metrics["runs"]["total"] == 1
    assert metrics["runs"]["completed"] == 1
    assert metrics["offers"]["evaluated"] >= 15
    assert metrics["offers"]["rejection_reasons"]
    assert metrics["notifications"]["sent"] == 1

    audit = client.get("/api/audit").json()["entries"]
    assert any(a["action"] == "disruption.detected" for a in audit)
    assert any(a["action"] == "run.finished" for a in audit)


def test_reset_restores_the_demo(client, trip):
    client.post("/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE})
    reset = client.post("/api/demo/reset").json()
    assert reset["reset"] is True
    assert client.get("/api/recovery/runs").json()["runs"] == []
    detail = client.get(f"/api/trips/{DEMO_TRIP_CODE}").json()
    assert detail["status"] == "ON_TRACK"
    assert len(detail["flights"]) == 2


def test_unknown_trip_returns_404(client):
    assert client.get("/api/trips/NOPE").status_code == 404


def test_stream_endpoint_emits_events(client, trip):
    client.post("/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE})
    with client.stream("GET", f"/api/stream/{DEMO_TRIP_CODE}?replay=50") as response:
        assert response.status_code == 200
        chunks = []
        for line in response.iter_lines():
            chunks.append(line)
            if "stream.ready" in str(line):
                break
        assert any("disruption.detected" in str(c) for c in chunks)
