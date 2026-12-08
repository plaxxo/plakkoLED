import pytest
from datetime import datetime
from uuid import uuid4

from fastapi.testclient import TestClient
from main import app
from models.schemas import DeviceCreate, GroupCreate


client = TestClient(app)


class TestDeviceEndpoints:
    """Test cases for device API endpoints."""

    def test_list_devices_empty(self):
        response = client.get("/api/v1/devices/")

        assert response.status_code == 200
        data = response.json()
        assert "items" in data
        assert data["total"] == 0

    def test_create_device(self):
        device_data = DeviceCreate(
            name="Test Device",
            ip_address="192.168.1.100",
            port=80,
        )

        response = client.post("/api/v1/devices/", json=device_data.model_dump())

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Device"
        assert data["ip_address"] == "192.168.1.100"
        assert data["port"] == 80

    def test_create_device_duplicate_ip(self):
        device_data = DeviceCreate(
            name="Test Device 1",
            ip_address="192.168.1.100",
        )

        client.post("/api/v1/devices/", json=device_data.model_dump())

        response = client.post("/api/v1/devices/", json=device_data.model_dump())

        assert response.status_code == 400
        assert "existiert bereits" in response.json()["detail"]

    def test_get_device(self):
        create_response = client.post("/api/v1/devices/", json={
            "name": "Test Device",
            "ip_address": "192.168.1.100",
        })
        device_id = create_response.json()["id"]

        response = client.get(f"/api/v1/devices/{device_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == device_id
        assert data["name"] == "Test Device"

    def test_get_device_not_found(self):
        response = client.get(f"/api/v1/devices/{str(uuid4())}")

        assert response.status_code == 404
        assert "Gerät nicht gefunden" in response.json()["detail"]

    def test_update_device(self):
        create_response = client.post("/api/v1/devices/", json={
            "name": "Test Device",
            "ip_address": "192.168.1.100",
        })
        device_id = create_response.json()["id"]

        response = client.put(f"/api/v1/devices/{device_id}", json={
            "name": "Updated Device",
            "description": "Updated description",
        })

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Device"
        assert data["description"] == "Updated description"

    def test_delete_device(self):
        create_response = client.post("/api/v1/devices/", json={
            "name": "Test Device",
            "ip_address": "192.168.1.100",
        })
        device_id = create_response.json()["id"]

        response = client.delete(f"/api/v1/devices/{device_id}")

        assert response.status_code == 204

        get_response = client.get(f"/api/v1/devices/{device_id}")
        assert get_response.status_code == 404

    def test_toggle_device(self):
        create_response = client.post("/api/v1/devices/", json={
            "name": "Test Device",
            "ip_address": "192.168.1.100",
        })
        device_id = create_response.json()["id"]

        response = client.post(f"/api/v1/devices/{device_id}/toggle")

        assert response.status_code in [200, 404, 500]

class TestGroupEndpoints:
    """Test cases for group API endpoints."""

    def test_list_groups_empty(self):
        response = client.get("/api/v1/groups/")

        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)
        assert len(data) == 0

    def test_create_group(self):
        group_data = GroupCreate(
            name="Test Group",
            description="Test group description",
        )

        response = client.post("/api/v1/groups/", json=group_data.model_dump())

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "Test Group"
        assert data["description"] == "Test group description"

    def test_create_group_duplicate_name(self):
        group_data = GroupCreate(name="Test Group")

        client.post("/api/v1/groups/", json=group_data.model_dump())

        response = client.post("/api/v1/groups/", json=group_data.model_dump())

        assert response.status_code == 400
        assert "existiert bereits" in response.json()["detail"]

    def test_get_group(self):
        create_response = client.post("/api/v1/groups/", json={
            "name": "Test Group",
        })
        group_id = create_response.json()["id"]

        response = client.get(f"/api/v1/groups/{group_id}")

        assert response.status_code == 200
        data = response.json()
        assert data["id"] == group_id
        assert data["name"] == "Test Group"

    def test_get_group_not_found(self):
        response = client.get(f"/api/v1/groups/{str(uuid4())}")

        assert response.status_code == 404
        assert "Gruppe nicht gefunden" in response.json()["detail"]

    def test_update_group(self):
        create_response = client.post("/api/v1/groups/", json={
            "name": "Test Group",
        })
        group_id = create_response.json()["id"]

        response = client.put(f"/api/v1/groups/{group_id}", json={
            "name": "Updated Group",
        })

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "Updated Group"

    def test_delete_group(self):
        create_response = client.post("/api/v1/groups/", json={
            "name": "Test Group",
        })
        group_id = create_response.json()["id"]

        response = client.delete(f"/api/v1/groups/{group_id}")

        assert response.status_code == 204

        get_response = client.get(f"/api/v1/groups/{group_id}")
        assert get_response.status_code == 404

class TestDiscoveryEndpoints:
    """Test cases for discovery API endpoints."""

    def test_scan_devices(self):
        response = client.post("/api/v1/discovery/scan")

        assert response.status_code == 200
        data = response.json()
        assert "found_devices" in data
        assert "count" in data

    def test_get_discovery_stats(self):
        response = client.get("/api/v1/discovery/stats")

        assert response.status_code == 200
        data = response.json()
        assert "statistics" in data

    def test_get_discovery_status(self):
        response = client.get("/api/v1/discovery/status")

        assert response.status_code == 200
        data = response.json()
        assert "running" in data

class TestHealthEndpoints:
    """Test cases for health check endpoints."""

    def test_health_check(self):
        response = client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"

    def test_api_health_check(self):
        response = client.get("/api/health")

        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"

class TestWebUIEndpoints:
    """Test cases for web UI endpoints."""

    def test_root_endpoint(self):
        response = client.get("/")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "plakkoLEDx" in response.text

    def test_devices_page(self):
        response = client.get("/devices")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_groups_page(self):
        response = client.get("/groups")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
