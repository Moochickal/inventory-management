"""
Tests for restocking endpoints (demand forecast restock fields and restock orders).
"""
import pytest

import mock_data


@pytest.fixture(autouse=True)
def clear_submitted_orders():
    """submitted_orders is module-level in-memory state; isolate each test."""
    mock_data.submitted_orders.clear()
    yield
    mock_data.submitted_orders.clear()


def make_payload(budget=10000):
    return {
        "budget": budget,
        "items": [
            {"sku": "WDG-001", "name": "Industrial Widget Type A", "quantity": 10, "unit_cost": 42.5, "lead_time_days": 14},
            {"sku": "CTL-330", "name": "Controller", "quantity": 2, "unit_cost": 240.0, "lead_time_days": 28},
        ],
    }


class TestDemandRestockFields:
    """Forecasts expose the data the restocking tab needs."""

    def test_forecasts_have_restock_fields(self, client):
        """Every forecast has cost, stock and lead time."""
        data = client.get("/api/demand").json()
        assert len(data) > 0
        for forecast in data:
            assert forecast["unit_cost"] > 0
            assert forecast["quantity_on_hand"] >= 0
            assert forecast["lead_time_days"] > 0


class TestRestockOrderEndpoints:
    """Test suite for /api/restock-orders."""

    def test_create_restock_order(self, client):
        """Valid order returns 201 with computed total and max lead time."""
        response = client.post("/api/restock-orders", json=make_payload())
        assert response.status_code == 201

        order = response.json()
        assert order["total_cost"] == 905.0  # 10*42.5 + 2*240
        assert order["lead_time_days"] == 28
        assert order["status"] == "Submitted"
        assert order["order_number"].startswith("RST-")
        assert len(order["items"]) == 2
        assert "expected_delivery" in order

    def test_over_budget_rejected(self, client):
        """Total above budget returns 400."""
        response = client.post("/api/restock-orders", json=make_payload(budget=100))
        assert response.status_code == 400

    def test_empty_items_rejected(self, client):
        """Order with no items returns 400."""
        response = client.post("/api/restock-orders", json={"items": [], "budget": 1000})
        assert response.status_code == 400

    def test_non_positive_quantity_rejected(self, client):
        """Zero quantity returns 400."""
        payload = make_payload()
        payload["items"][0]["quantity"] = 0
        assert client.post("/api/restock-orders", json=payload).status_code == 400

    def test_get_restock_orders_newest_first(self, client):
        """Listing returns submitted orders, newest first."""
        assert client.get("/api/restock-orders").json() == []

        first = client.post("/api/restock-orders", json=make_payload()).json()
        second = client.post("/api/restock-orders", json=make_payload()).json()

        orders = client.get("/api/restock-orders").json()
        assert [o["id"] for o in orders] == [second["id"], first["id"]]
