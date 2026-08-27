from __future__ import annotations

from app.models import OfferRecord
from app.seed import DEMO_TRIP_CODE


def start_and_approve(client, run_id: str) -> dict:
    started = client.post(f"/api/recovery/runs/{run_id}/start")
    assert started.status_code == 200
    run = client.get(f"/api/recovery/runs/{run_id}").json()
    if run["state"] == "AWAITING_APPROVAL":
        approved = client.post(
            f"/api/recovery/runs/{run_id}/approve",
            json={"approved_by": "traveller", "note": "test approval"},
        )
        assert approved.status_code == 200
        run = client.get(f"/api/recovery/runs/{run_id}").json()
    return run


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


def test_new_frontend_profile_contract(client, trip):
    traveller = client.put(
        f"/api/trips/{DEMO_TRIP_CODE}/traveller",
        json={"full_name": "Pulkit Garg", "phone": "+91 90000 00000"},
    )
    assert traveller.status_code == 200
    assert traveller.json()["full_name"] == "Pulkit Garg"

    policy = client.put(
        f"/api/policy/{DEMO_TRIP_CODE}",
        json={"require_traveller_consent": True},
    )
    assert policy.status_code == 200
    assert policy.json()["require_traveller_consent"] is True


def test_business_metrics_contract(client, trip):
    response = client.get("/api/metrics/business?days=7")
    assert response.status_code == 200
    body = response.json()
    assert body["window_days"] == 7
    assert body["adoption"]["trips"] == 3
    assert len(body["demand"]["series"]) == 7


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
    assert first["recovery_started"] is False
    assert first["awaiting_user_action"] is True

    run_id = first["run"]["id"]
    run = client.get(f"/api/recovery/runs/{run_id}").json()
    assert run["state"] == "DETECTED"
    assert run["agent_runs"] == []
    notices = client.get(f"/api/notifications?trip_id={run['trip_id']}").json()["notifications"]
    assert len(notices) == 1
    assert notices[0]["channel"] == "in_app"
    assert "not changed your booking" in notices[0]["body"]

    run = start_and_approve(client, run_id)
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


def test_consecutive_scenarios_are_isolated_but_history_is_preserved(client, trip):
    first = client.post(
        "/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    first_run_id = first["first_delivery"]["run"]["id"]

    second = client.post(
        "/api/demo/scenario/cancellation", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    second_run_id = second["first_delivery"]["run"]["id"]

    assert second["fresh_demo_state"] is True
    assert second_run_id != first_run_id
    assert second["first_delivery"]["duplicate"] is False
    assert second["first_delivery"]["disruption"]["type"] == "CANCELLATION"
    assert [run["id"] for run in client.get("/api/recovery/runs").json()["runs"]] == [
        second_run_id
    ]

    history = client.get("/api/demo/history").json()["history"]
    assert [row["scenario_key"] for row in history] == [
        "cancellation",
        "missed-connection",
    ]
    assert history[0]["status"] == "DETECTED"
    assert history[1]["status"] == "RESET_OR_REMOVED"


def test_traveller_can_choose_any_current_top_three_option(client, trip):
    body = client.post(
        "/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    run_id = body["first_delivery"]["run"]["id"]
    client.post(f"/api/recovery/runs/{run_id}/start")

    options = client.get(f"/api/recovery/runs/{run_id}/offers").json()["top"]
    assert len(options) == 3
    chosen = options[2]["offer_id"]
    response = client.post(
        f"/api/recovery/runs/{run_id}/approve",
        json={
            "approved_by": "traveller",
            "note": "traveller selected option card",
            "offer_id": chosen,
        },
    )
    assert response.status_code == 200
    assert response.json()["offer_id"] == chosen

    run = client.get(f"/api/recovery/runs/{run_id}").json()
    assert run["state"] in {"COMPLETED", "PARTIAL_SUCCESS"}
    assert run["selected_offer_id"] == chosen
    assert [booking["offer_id"] for booking in run["bookings"] if booking["status"] == "CONFIRMED"] == [
        chosen
    ]


def test_traveller_cannot_book_an_offer_outside_current_top_three(client, trip):
    body = client.post(
        "/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    run_id = body["first_delivery"]["run"]["id"]
    client.post(f"/api/recovery/runs/{run_id}/start")
    response = client.post(
        f"/api/recovery/runs/{run_id}/approve",
        json={"approved_by": "traveller", "offer_id": "not-a-shown-offer"},
    )
    assert response.status_code == 422


def test_retried_analysis_does_not_show_duplicate_option_cards(client, trip, db):
    body = client.post(
        "/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    run_id = body["first_delivery"]["run"]["id"]
    client.post(f"/api/recovery/runs/{run_id}/start")

    first = (
        db.query(OfferRecord)
        .filter(OfferRecord.run_id == run_id, OfferRecord.valid.is_(True))
        .order_by(OfferRecord.rank)
        .first()
    )
    db.add(
        OfferRecord(
            run_id=run_id,
            offer_id=first.offer_id,
            rank=first.rank,
            score=first.score,
            valid=True,
            rejections=first.rejections,
            breakdown=first.breakdown,
            payload=first.payload,
            outcome=first.outcome,
        )
    )
    db.commit()

    options = client.get(f"/api/recovery/runs/{run_id}/offers").json()["top"]
    offer_ids = [option["offer_id"] for option in options]
    assert len(offer_ids) == 3
    assert len(set(offer_ids)) == 3


def test_partial_failure_screen_data_and_retry(client, trip):
    body = client.post(
        "/api/demo/scenario/hotel-failure", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    run_id = body["first_delivery"]["run"]["id"]
    run = start_and_approve(client, run_id)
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
    run = start_and_approve(client, run_id)
    assert run["state"] == "FAILED_NO_OPTIONS"
    assert run["manual_actions"]


def test_cancellation_scenario(client, trip):
    body = client.post(
        "/api/demo/scenario/cancellation", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    disruption = body["first_delivery"]["disruption"]
    assert disruption["type"] == "CANCELLATION"
    run_id = body["first_delivery"]["run"]["id"]
    assert start_and_approve(client, run_id)["state"] in {
        "COMPLETED",
        "PARTIAL_SUCCESS",
    }


def test_metrics_and_audit(client, trip):
    body = client.post(
        "/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE}
    ).json()
    start_and_approve(client, body["first_delivery"]["run"]["id"])
    metrics = client.get("/api/metrics").json()
    assert metrics["runs"]["total"] == 1
    assert metrics["runs"]["completed"] == 1
    assert metrics["offers"]["evaluated"] >= 15
    assert metrics["offers"]["rejection_reasons"]
    assert metrics["notifications"]["sent"] == 2

    audit = client.get("/api/audit").json()["entries"]
    assert any(a["action"] == "disruption.detected" for a in audit)
    assert any(a["action"] == "run.finished" for a in audit)


def test_reset_restores_the_demo(client, trip):
    client.post("/api/demo/scenario/missed-connection", json={"trip_code": DEMO_TRIP_CODE})
    before = client.get("/api/demo/history").json()["history"]
    assert len(before) == 1
    reset = client.post("/api/demo/reset").json()
    assert reset["reset"] is True
    assert client.get("/api/recovery/runs").json()["runs"] == []
    detail = client.get(f"/api/trips/{DEMO_TRIP_CODE}").json()
    assert detail["status"] == "ON_TRACK"
    assert len(detail["flights"]) == 2
    after = client.get("/api/demo/history").json()["history"]
    assert len(after) == 1
    assert after[0]["status"] == "RESET_OR_REMOVED"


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
