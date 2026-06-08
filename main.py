from fastapi import FastAPI, HTTPException, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import serialization, hashes
from datetime import datetime, timedelta
import json
import base64

from database import get_db
from models import AppConfig, LicenseRecord

app = FastAPI(title="Centralized License Manager")

# --- SCHEMAS ---
class AppCreate(BaseModel):
    app_name: str
    available_features: list[str] # <-- BARU

class LicenseCreate(BaseModel):
    app_name: str
    client_name: str
    valid_days: int
    features: list[str]

# --- CRYPTOGRAPHY HELPERS ---
def generate_rsa_keypair():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    
    pem_private = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption()
    )
    pem_public = public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    return pem_private.decode('utf-8'), pem_public.decode('utf-8')

def sign_data(private_key_pem: str, data: dict) -> str:
    private_key = serialization.load_pem_private_key(
        private_key_pem.encode('utf-8'), password=None
    )
    data_bytes = json.dumps(data, sort_keys=True).encode('utf-8')
    
    signature = private_key.sign(
        data_bytes,
        padding.PKCS1v15(),
        hashes.SHA256()
    )
    return base64.b64encode(signature).decode('utf-8')

# --- API ENDPOINTS ---

@app.post("/api/apps", summary="Setup App & Generate Key Pair")
def setup_app(app_in: AppCreate, db: Session = Depends(get_db)):
    if db.query(AppConfig).filter(AppConfig.app_name == app_in.app_name).first():
        raise HTTPException(status_code=400, detail="Aplikasi sudah terdaftar.")
    
    priv_key, pub_key = generate_rsa_keypair()
    
    new_app = AppConfig(
        app_name=app_in.app_name,
        private_key=priv_key,
        public_key=pub_key,
        available_features=json.dumps(app_in.available_features) # Simpan sebagai JSON string
    )
    db.add(new_app)
    db.commit()
    
    return {"message": f"Aplikasi {app_in.app_name} berhasil didaftarkan.", "public_key": pub_key}

@app.get("/api/apps", summary="Get All Apps & License Count")
def get_apps(db: Session = Depends(get_db)):
    apps = db.query(AppConfig).all()
    result = []
    for a in apps:
        lic_count = db.query(LicenseRecord).filter(LicenseRecord.app_name == a.app_name).count()
        result.append({
            "app_name": a.app_name,
            "available_features": json.loads(a.available_features) if a.available_features else [],
            "public_key": a.public_key,
            "total_licenses": lic_count
        })
    return result

@app.get("/api/licenses/{app_name}", summary="Get Licenses by App")
def get_licenses_by_app(app_name: str, db: Session = Depends(get_db)):
    licenses = db.query(LicenseRecord).filter(LicenseRecord.app_name == app_name).all()
    return licenses

@app.post("/api/licenses/generate", summary="Generate license.key file")
def generate_license(lic_in: LicenseCreate, db: Session = Depends(get_db)):
    app_config = db.query(AppConfig).filter(AppConfig.app_name == lic_in.app_name).first()
    if not app_config:
        raise HTTPException(status_code=404, detail="Aplikasi tidak ditemukan.")
    
    valid_until_date = datetime.utcnow() + timedelta(days=lic_in.valid_days)
    
    license_data = {
        "app_name": lic_in.app_name,
        "client_name": lic_in.client_name,
        "valid_until": valid_until_date.isoformat(),
        "features": lic_in.features
    }
    
    signature = sign_data(app_config.private_key, license_data)
    
    final_license = {
        "data": license_data,
        "signature": signature
    }
    
    new_lic = LicenseRecord(
        app_name=lic_in.app_name,
        client_name=lic_in.client_name,
        valid_until=valid_until_date,
        license_payload=json.dumps(final_license)
    )
    db.add(new_lic)
    db.commit()
    
    return final_license