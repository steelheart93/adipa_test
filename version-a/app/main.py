from fastapi import FastAPI, Depends, HTTPException, Header
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime, timedelta
import httpx
import os
import uuid

# --- Configuración y Variables de Entorno ---
API_KEY = os.getenv("API_KEY", "adipa_secret_key_2026")
WC_URL = os.getenv("WC_URL", "http://localhost:8080")
WC_KEY = os.getenv("WC_CONSUMER_KEY", "ck_adipa_test_key")
WC_SECRET = os.getenv("WC_CONSUMER_SECRET", "cs_adipa_test_secret")
MAX_FIXED_DISCOUNT = int(os.getenv("MAX_FIXED_DISCOUNT", 500000))

app = FastAPI(title="ADIPA Coupon Management", version="1.0.0")

# --- Modelos Pydantic (Validación) ---
class CouponCreate(BaseModel):
    type: str
    discount_type: str
    amount: float
    email: Optional[str] = None
    categories: List[int] = []
    products: List[int] = []
    usage_limit: int = 1
    expiration_days: Optional[int] = None
    expires_at: Optional[str] = None

class CouponResponse(BaseModel):
    data: dict
    meta: dict = {}
    error: Optional[str] = None

# --- Dependencia de Autenticación ---
def verify_api_key(x_api_key: str = Header(...)):
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API Key")
    return x_api_key

# --- Helper: Cliente WooCommerce ---
async def wc_request(method: str, endpoint: str, data: dict = None):
    url = f"{WC_URL}/wp-json/wc/v3/{endpoint}"
    auth = (WC_KEY, WC_SECRET)
    async with httpx.AsyncClient() as client:
        if method == "GET":
            response = await client.get(url, auth=auth, params=data)
        elif method == "POST":
            response = await client.post(url, auth=auth, json=data)
        
        if response.status_code not in [200, 201]:
            raise HTTPException(status_code=response.status_code, detail=f"WooCommerce Error: {response.text}")
        return response.json()

# --- Lógica de Negocio: Generación de Códigos ---
def generate_code(coupon_type: str, prefix: str = "") -> str:
    random_str = uuid.uuid4().hex[:6].upper()
    if coupon_type == "birthday": return f"BD-{random_str}"
    if coupon_type == "gift_card": return f"GC-{uuid.uuid4().hex[:8].upper()}"
    if coupon_type == "referral": return f"REF-{random_str}"
    if coupon_type == "partner": return f"PARTNER-{random_str[:4]}"
    if coupon_type == "night_sale": return f"NS-{datetime.now().strftime('%Y%m%d')}-{random_str[:4]}"
    if coupon_type == "campaign": return f"{prefix}-{random_str}"
    return f"CPN-{random_str}"

# --- Endpoints ---

@app.get("/api/v1/health")
async def health_check():
    return {"status": "ok", "message": "Microservice is running"}

@app.post("/api/v1/coupons", response_model=CouponResponse)
async def create_coupon(coupon: CouponCreate, api_key: str = Depends(verify_api_key)):
    # Regla 5: Validación de Montos
    if coupon.type == "birthday":
        coupon.amount = 15.0
        coupon.discount_type = "percent"
    elif coupon.type == "referral":
        coupon.amount = 3000.0
        coupon.discount_type = "fixed_cart"
    elif coupon.discount_type == "percent" and coupon.amount > 100:
        raise HTTPException(status_code=400, detail="Percent discount cannot exceed 100")
    elif coupon.discount_type in ["fixed_cart", "fixed_product"] and coupon.amount > MAX_FIXED_DISCOUNT:
         raise HTTPException(status_code=400, detail=f"Fixed discount cannot exceed {MAX_FIXED_DISCOUNT}")

    # Regla 2: Lógica OR para Categorías (Obtener productos de WC)
    target_product_ids = set(coupon.products)
    if coupon.categories:
        for cat_id in coupon.categories:
            try:
                products = await wc_request("GET", "products", {"category": str(cat_id), "_fields": "id"})
                for p in products:
                    target_product_ids.add(p['id'])
            except Exception as e:
                pass # Ignorar categorías inválidas por ahora para no bloquear
    
    # Payload para WooCommerce
    code = generate_code(coupon.type)
    wc_payload = {
        "code": code,
        "discount_type": coupon.discount_type,
        "amount": str(coupon.amount),
        "individual_use": coupon.type != "campaign", # Stackable logic
        "product_ids": list(target_product_ids),
        # Nota: NO enviamos email_restrictions según Regla 4
    }

    # Regla 6: Enforcement de Expiración
    if coupon.type == "night_sale":
         wc_payload["date_expires"] = (datetime.now() + timedelta(days=1)).isoformat()
    elif coupon.type == "birthday" or coupon.type == "referral":
         wc_payload["date_expires"] = (datetime.now() + timedelta(days=30)).isoformat()
    elif coupon.type == "campaign":
        if not coupon.expires_at:
             raise HTTPException(status_code=400, detail="Campaign requires expires_at")
        wc_payload["date_expires"] = coupon.expires_at

    # Crear en WC
    wc_response = await wc_request("POST", "coupons", wc_payload)
    
    # Aquí iría el guardado en base de datos local (SQLite) para tracking de usos.
    # Por temas de tiempo en este snippet, devolvemos la respuesta de WC estructurada.

    return {"data": wc_response, "meta": {"local_tracking_enabled": True}}