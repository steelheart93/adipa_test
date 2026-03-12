from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)
headers = {"X-API-Key": "adipa_secret_key_2026"}

def test_health_check():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"

def test_unauthorized_access():
    # Enviamos una llave incorrecta para forzar el 401
    response = client.get("/api/v1/coupons", headers={"X-API-Key": "llave_falsa_123"})
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid API Key"

def test_coupon_amount_validation():
    # Prueba la Regla 5: Porcentaje mayor a 100
    payload = {
        "type": "partner",
        "discount_type": "percent",
        "amount": 150,
        "categories": [],
        "usage_limit": 1
    }
    response = client.post("/api/v1/coupons", json=payload, headers=headers)
    assert response.status_code == 400
    assert "Percent max 100" in response.json()["detail"]

def test_get_coupons_list():
    response = client.get("/api/v1/coupons", headers=headers)
    assert response.status_code == 200
    assert "data" in response.json()
    assert "meta" in response.json()

def test_get_nonexistent_coupon():
    response = client.get("/api/v1/coupons/FAKE-CODE-123", headers=headers)
    assert response.status_code == 404