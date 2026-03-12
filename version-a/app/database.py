from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Boolean, JSON
from sqlalchemy.orm import declarative_base, sessionmaker
from datetime import datetime
import os

# Usamos SQLite para no complicar el Docker y mantenerlo autocontenido
SQLALCHEMY_DATABASE_URL = "sqlite:///./adipa_coupons.db"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False}
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

class LocalCoupon(Base):
    __tablename__ = "coupons"

    id = Column(Integer, primary_key=True, index=True)
    code = Column(String, unique=True, index=True)
    type = Column(String)
    discount_type = Column(String)
    usage_limit = Column(Integer, default=1)
    usage_count = Column(Integer, default=0)
    email_restriction = Column(String, nullable=True)
    is_deleted = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class CouponUsage(Base):
    __tablename__ = "coupon_usages"

    id = Column(Integer, primary_key=True, index=True)
    coupon_code = Column(String, index=True)
    email = Column(String)
    order_id = Column(String)
    used_at = Column(DateTime, default=datetime.utcnow)

# Crear las tablas automáticamente
Base.metadata.create_all(bind=engine)

# Dependencia para inyectar la sesión en FastAPI
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()