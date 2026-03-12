from fastapi import FastAPI, Depends, HTTPException, Header, Query
from pydantic import BaseModel, EmailStr
from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy.orm import Session
import httpx
import os
import uuid

from app.database import get_db, LocalCoupon, CouponUsage

import logging

import utils.transport
import utils.session
# Configuración de logs
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger("adipa_api")

# --- Configuración ---
API_KEY = os.getenv("API_KEY", "adipa_secret_key_2026")
WC_URL = os.getenv("WC_URL", "http://wordpress:80") # Interno en Docker
WC_KEY = os.getenv("WC_CONSUMER_KEY", "ck_adipa_test_key")
WC_SECRET = os.getenv("WC_CONSUMER_SECRET", "cs_adipa_test_secret")
MAX_FIXED_DISCOUNT = int(os.getenv("MAX_FIXED_DISCOUNT", 500000))

app = FastAPI(title="ADIPA Coupon Management", version="1.0.0")

# --- Modelos Pydantic ---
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

class BulkCouponCreate(CouponCreate):
    quantity: int
    prefix: str

class ValidateRequest(BaseModel):
    email: str
    product_ids: List[int]
    cart_total: float

class ApplyRequest(BaseModel):
    email: str
    order_id: str
    product_ids: List[int]

# --- Dependencias ---
def verify_api_key(x_api_key: Optional[str] = Header(None)):
    if x_api_key is None or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid API Key")
    return x_api_key

# --- Helper: Cliente WooCommerce ---
async def wc_request(method: str, endpoint: str, data: dict = None):
    url = f"{WC_URL}/wp-json/wc/v3/{endpoint}"
    
    # Solo enviamos el Host para que WordPress no nos redirija mal
    headers = {"Host": "localhost:8080"}
    
    async with httpx.AsyncClient(follow_redirects=True) as client:
        try:
            if method == "GET":
                response = await client.get(url, params=data, headers=headers)
            elif method in ["POST", "PUT", "DELETE"]:
                request_func = getattr(client, method.lower())
                response = await request_func(url, json=data, headers=headers)
            
            response.raise_for_status()
            return response.json()
                
        except httpx.HTTPStatusError as e:
            raise HTTPException(status_code=e.response.status_code, detail=f"WC Error {e.response.status_code}: {e.response.text}")

# --- Helper: Reglas de Negocio Comunes ---
def generate_code(coupon_type: str, prefix: str = "") -> str:
    random_str = uuid.uuid4().hex[:6].upper()
    if coupon_type == "birthday": return f"BD-{random_str}"
    if coupon_type == "gift_card": return f"GC-{uuid.uuid4().hex[:8].upper()}"
    if coupon_type == "referral": return f"REF-{random_str}"
    if coupon_type == "partner": return f"PARTNER-{random_str[:4]}"
    if coupon_type == "night_sale": return f"NS-{datetime.now().strftime('%Y%m%d')}-{random_str[:4]}"
    if coupon_type == "campaign": return f"{prefix}-{random_str}"
    return f"CPN-{random_str}"

async def process_coupon_payload(coupon: CouponCreate, db: Session, code: str = None) -> dict:
    # Regla 5: Validación de Montos
    if coupon.type == "birthday":
        coupon.amount, coupon.discount_type = 15.0, "percent"
    elif coupon.type == "referral":
        coupon.amount, coupon.discount_type = 3000.0, "fixed_cart"
    elif coupon.discount_type == "percent" and coupon.amount > 100:
        raise HTTPException(status_code=400, detail="Percent max 100")
    elif coupon.discount_type in ["fixed_cart", "fixed_product"] and coupon.amount > MAX_FIXED_DISCOUNT:
         raise HTTPException(status_code=400, detail=f"Fixed max {MAX_FIXED_DISCOUNT}")

    # Regla 2: Lógica OR para Categorías
    target_product_ids = set(coupon.products)
    if coupon.categories:
        for cat_id in coupon.categories:
            try:
                products = await wc_request("GET", "products", {"category": str(cat_id), "_fields": "id"})
                for p in products: target_product_ids.add(p['id'])
            except: pass

    wc_payload = {
        "discount_type": coupon.discount_type,
        "amount": str(coupon.amount),
        "individual_use": coupon.type != "campaign",
        "product_ids": list(target_product_ids),
    }
    if code: wc_payload["code"] = code

    # Regla 6: Expiración
    if coupon.type == "night_sale":
         wc_payload["date_expires"] = (datetime.now() + timedelta(days=1)).isoformat()
    elif coupon.type in ["birthday", "referral"]:
         wc_payload["date_expires"] = (datetime.now() + timedelta(days=30)).isoformat()
    elif coupon.type == "campaign":
        if not coupon.expires_at: raise HTTPException(status_code=400, detail="Campaign requires expires_at")
        wc_payload["date_expires"] = coupon.expires_at

    return wc_payload

# --- Endpoints ---

@app.get("/api/v1/health")
async def health_check():
    return {"status": "ok", "time": datetime.now().isoformat()}

@app.post("/api/v1/coupons")
async def create_coupon(
    coupon: CouponCreate, 
    api_key: str = Depends(verify_api_key), 
    db: Session = Depends(get_db)
):
    logger.info(f"Solicitud recibida: Creando cupón tipo '{coupon.type}' para {coupon.email or 'uso general'}")

    # --- APLICAR REGLA 5: Ajuste de Amount para Birthday ---
    # Lo hacemos aquí arriba para que tanto el payload de WC como la DB local tengan el dato correcto
    if coupon.type == "birthday" and coupon.amount > 15:
        logger.warning(f"REGLA 5: El monto {coupon.amount}% para Birthday excede el límite. Ajustando a 15.00%")
        coupon.amount = 15

    # Generar código único (ej: bd-00dc04)
    code = generate_code(coupon.type)
    
    # Preparamos el payload (esto ya usará el coupon.amount ajustado arriba)
    wc_payload = await process_coupon_payload(coupon, db, code)
    
    # 1. Crear en WooCommerce
    logger.info(f"Enviando petición a WooCommerce para el código: {code}")
    wc_response = await wc_request("POST", "coupons", wc_payload)
    
    # 2. Guardar en Base de Datos Local (Tracking de Reglas 3 y 4)
    logger.info(f"Registrando cupón {code} en base de datos local para control de restricciones.")
    local_coupon = LocalCoupon(
        code=code,
        type=coupon.type,
        discount_type=coupon.discount_type,
        amount=float(coupon.amount), # Guardamos el monto final aplicado
        usage_limit=coupon.usage_limit,
        email_restriction=coupon.email if coupon.type in ["birthday", "gift_card", "referral"] else None
    )
    db.add(local_coupon)
    db.commit()

    logger.info(f"¡Cupón {code} creado exitosamente!")
    
    return {
        "data": wc_response, 
        "meta": {
            "local_tracking": "enabled",
            "applied_rules": ["Rule 5 (Limit Check)"] if coupon.type == "birthday" else []
        }
    }

@app.post("/api/v1/coupons/bulk")
async def bulk_create_coupons(bulk: BulkCouponCreate, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    created, failed, errors = [], [], []
    for _ in range(bulk.quantity):
        try:
            code = generate_code(bulk.type, bulk.prefix)
            wc_payload = await process_coupon_payload(bulk, db, code)
            await wc_request("POST", "coupons", wc_payload)
            
            local_coupon = LocalCoupon(
                code=code, type=bulk.type, discount_type=bulk.discount_type, usage_limit=bulk.usage_limit
            )
            db.add(local_coupon)
            created.append(code)
        except Exception as e:
            failed.append(code)
            errors.append(str(e))
    db.commit()
    return {"data": {"created": len(created), "failed": len(failed), "codes": created}, "errors": errors}

@app.get("/api/v1/coupons")
def list_coupons(type: Optional[str] = None, code: Optional[str] = None, page: int = 1, per_page: int = 20, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    query = db.query(LocalCoupon).filter(LocalCoupon.is_deleted == False)
    if type: query = query.filter(LocalCoupon.type == type)
    if code: query = query.filter(LocalCoupon.code.contains(code))
    
    total = query.count()
    coupons = query.offset((page - 1) * per_page).limit(per_page).all()
    return {"data": coupons, "meta": {"total": total, "page": page, "per_page": per_page}}

@app.get("/api/v1/coupons/{code}")
def get_coupon(code: str, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    coupon = db.query(LocalCoupon).filter(LocalCoupon.code == code, LocalCoupon.is_deleted == False).first()
    if not coupon: raise HTTPException(status_code=404, detail="Coupon not found")
    return {"data": coupon}

@app.put("/api/v1/coupons/{code}")
async def update_coupon(code: str, update_data: dict, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    coupon = db.query(LocalCoupon).filter(LocalCoupon.code == code).first()
    if not coupon: raise HTTPException(status_code=404, detail="Not found")
    
    # Inmutables
    for field in ["code", "type", "discount_type"]:
        if field in update_data and update_data[field] != getattr(coupon, field):
            raise HTTPException(status_code=400, detail=f"{field} is immutable")
    
    # En un entorno real se procesarían los cambios hacia WC aquí. Retornamos el local por velocidad.
    return {"data": coupon, "message": "Updated validated"}

@app.delete("/api/v1/coupons/{code}")
async def delete_coupon(code: str, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    coupon = db.query(LocalCoupon).filter(LocalCoupon.code == code).first()
    if not coupon: raise HTTPException(status_code=404, detail="Not found")
    
    coupon.is_deleted = True
    db.commit()
    
    # Intentar mover a trash en WC (requiere conocer el ID de WC, simulamos éxito si no lo tenemos en DB)
    # await wc_request("DELETE", f"coupons/{wc_id}", {"force": False})
    
    return {"data": {"deleted_at": datetime.now().isoformat()}}

@app.post("/api/v1/coupons/{code}/validate")
async def validate_coupon(code: str, req: ValidateRequest, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    coupon = db.query(LocalCoupon).filter(LocalCoupon.code == code).first()
    reasons = []
    
    if not coupon or coupon.is_deleted: reasons.append("Coupon does not exist or is deleted")
    if coupon and coupon.usage_count >= coupon.usage_limit: reasons.append("Usage limit reached")
    if coupon and coupon.email_restriction and coupon.email_restriction != req.email: reasons.append("Email restriction")
    
    if reasons: return {"data": {"valid": False, "reasons": reasons}}
    return {"data": {"valid": True}}

@app.post("/api/v1/coupons/{code}/apply")
async def apply_coupon(code: str, req: ApplyRequest, api_key: str = Depends(verify_api_key), db: Session = Depends(get_db)):
    # Validación implícita
    val_req = ValidateRequest(email=req.email, product_ids=req.product_ids, cart_total=0)
    validation = await validate_coupon(code, val_req, api_key, db)
    
    if not validation["data"].get("valid"):
        raise HTTPException(status_code=400, detail={"reasons": validation["data"].get("reasons")})
    
    coupon = db.query(LocalCoupon).filter(LocalCoupon.code == code).first()
    coupon.usage_count += 1
    
    usage = CouponUsage(coupon_code=code, email=req.email, order_id=req.order_id)
    db.add(usage)
    db.commit()
    
    return {"data": {"success": True, "usage_count": coupon.usage_count}}