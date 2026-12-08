from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


def _scene_document() -> dict:
    return {
        "version": 1,
        "room": {"width": 5, "depth": 4, "height": 2.8},
        "strips": [
            {
                "id": "strip-1",
                "name": "Wandstripe",
                "deviceId": None,
                "ledCount": 30,
                "points": [
                    {"x": 0, "y": 2.5, "z": 0},
                    {"x": 5, "y": 2.5, "z": 0},
                ],
                "segmentColors": ["#ff0000"],
            }
        ],
        "objects": [
            {
                "id": "box-1",
                "kind": "box",
                "name": "Regal",
                "center": {"x": 1, "y": 0.5, "z": 1},
                "size": {"x": 0.5, "y": 1.0, "z": 0.5},
            }
        ],
    }

class TestSceneEndpoints:
    """Test cases for scene API endpoints."""

    def test_get_default_scene_auto_creates(self):
        response = client.get("/api/v1/scenes/default")

        assert response.status_code == 200
        data = response.json()
        assert data["name"] == "default"
        assert data["data"] == {}

    def test_update_and_read_default_scene(self):
        document = _scene_document()

        response = client.put("/api/v1/scenes/default", json={"data": document})
        assert response.status_code == 200

        response = client.get("/api/v1/scenes/default")
        assert response.status_code == 200
        data = response.json()["data"]
        assert data["room"]["width"] == 5
        assert data["strips"][0]["name"] == "Wandstripe"
        assert data["strips"][0]["segmentColors"] == ["#ff0000"]
        assert data["objects"][0]["kind"] == "box"

    def test_create_list_and_delete_scene(self):
        response = client.post(
            "/api/v1/scenes/",
            json={"name": "Zweite Szene", "data": _scene_document()},
        )
        assert response.status_code == 201
        scene_id = response.json()["id"]

        response = client.get("/api/v1/scenes/")
        assert response.status_code == 200
        names = [scene["name"] for scene in response.json()]
        assert "Zweite Szene" in names

        response = client.get(f"/api/v1/scenes/{scene_id}")
        assert response.status_code == 200
        assert response.json()["name"] == "Zweite Szene"

        response = client.delete(f"/api/v1/scenes/{scene_id}")
        assert response.status_code == 200

        response = client.get(f"/api/v1/scenes/{scene_id}")
        assert response.status_code == 404

    def test_duplicate_scene_name_conflict(self):
        payload = {"name": "Konflikt-Szene", "data": {}}
        assert client.post("/api/v1/scenes/", json=payload).status_code == 201
        assert client.post("/api/v1/scenes/", json=payload).status_code == 409

    def test_update_unknown_scene_returns_404(self):
        response = client.put(
            "/api/v1/scenes/00000000-0000-0000-0000-000000000000",
            json={"data": {}},
        )
        assert response.status_code == 404
