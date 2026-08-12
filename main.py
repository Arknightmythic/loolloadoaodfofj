"""
main.py  ──  Centralized License Manager (Hardware-Bound Edition)
=================================================================
Perubahan dari versi sebelumnya:
  - AppCreate sekarang menerima `app_id` (UUID unik per deployment)
  - LicenseCreate sekarang menerima `hardware_ids` (dict) dan `app_id`
  - Signature mencakup hardware_ids + app_id → license benar-benar terikat ke mesin
  - Endpoint GET /api/apps menampilkan app_id
"""

from fastapi import FastAPI, HTTPException, Depends
from fastapi.responses import FileResponse
from pathlib import Path
import hashlib
import os
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import serialization, hashes
from datetime import datetime, timedelta
from typing import Optional
import json
import base64
import uuid

from database import get_db
from models import AppConfig, LicenseRecord

app = FastAPI(title="Centralized License Manager — Hardware Bound")


# ─────────────────────────────────────────────────────────────
# SCHEMAS
# ─────────────────────────────────────────────────────────────

class AppCreate(BaseModel):
    app_name: str
    available_features: list[str]
    app_id: Optional[str] = Field(
        default=None,
        description=(
            "UUID unik untuk deployment/instance aplikasi ini. "
            "Jika kosong, akan di-generate otomatis. "
            "Nilai ini harus ditanamkan di env APP_ID pada aplikasi target."
        )
    )


class HardwareIds(BaseModel):
    """
    Koleksi hardware identifier dari server target.
    Minimal satu field harus diisi.
    Jalankan `python hardware_id.py` di server target untuk mendapatkan nilai ini.
    """
    hardware_fingerprint: Optional[str] = Field(
        None,
        description="SHA-256 composite fingerprint (DIREKOMENDASIKAN — paling stabil)"
    )
    board_uuid: Optional[str] = Field(None, description="UUID motherboard / /etc/machine-id")
    cpu_id: Optional[str] = Field(None, description="CPU serial atau hash model")
    mac_address: Optional[str] = Field(None, description="MAC address NIC utama")
    disk_serial: Optional[str] = Field(None, description="Serial disk utama")

    def is_empty(self) -> bool:
        return not any([
            self.hardware_fingerprint,
            self.board_uuid,
            self.cpu_id,
            self.mac_address,
            self.disk_serial,
        ])


class LicenseCreate(BaseModel):
    app_name: str
    client_name: str
    valid_days: int = Field(..., ge=1, description="Masa berlaku dalam hari")
    features: list[str]
    app_id: str = Field(
        ...,
        description="App ID dari AppConfig yang akan dibinding ke license ini"
    )
    hardware_ids: HardwareIds = Field(
        ...,
        description=(
            "Hardware ID server target. "
            "Jalankan `python hardware_id.py` di server tersebut untuk mendapatkan nilainya."
        )
    )
    strict_hardware: bool = Field(
        default=True,
        description=(
            "Jika True, SEMUA field hardware_ids yang diisi harus cocok saat validasi. "
            "Jika False, cukup hardware_fingerprint saja yang dicek."
        )
    )


# ─────────────────────────────────────────────────────────────
# CRYPTOGRAPHY HELPERS
# ─────────────────────────────────────────────────────────────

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
    return pem_private.decode("utf-8"), pem_public.decode("utf-8")


def sign_data(private_key_pem: str, data: dict) -> str:
    """Sign dict dengan RSA-SHA256. Sort keys agar deterministik."""
    private_key = serialization.load_pem_private_key(
        private_key_pem.encode("utf-8"), password=None
    )
    data_bytes = json.dumps(data, sort_keys=True).encode("utf-8")
    signature = private_key.sign(data_bytes, padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(signature).decode("utf-8")


# ─────────────────────────────────────────────────────────────
# HARDWARE ID CHECKER  [B-53]
#
# Lisensi terikat ke hardware_fingerprint mesin target. Untuk menerbitkan
# lisensi, penerbit butuh fingerprint dari mesin itu -- jadi checker-nya harus
# bisa diunduh, disalin ke server target, lalu dijalankan di sana.
#
# ⚠️ SATU HAL YANG PALING MUDAH SALAH:
# Kalau aplikasi target berjalan di DALAM DOCKER, checker WAJIB dijalankan di
# dalam container yang sama, BUKAN di host. Alasannya fingerprint dihitung dari
#   board_uuid | cpu_id | mac_address | disk_serial | ram_gb
# dan di dalam container `mac_address` (MAC virtual) serta `board_uuid`
# (/etc/machine-id) BERBEDA dari host. Fingerprint host tidak akan pernah cocok
# dengan yang dilihat aplikasi, dan hasilnya HTTP 403 di semua endpoint.
#
# Script-nya TIDAK digandakan ke repo ini: ia dibaca dari satu berkas sumber
# (hardwareID/hardware_id.py) lewat env HARDWARE_ID_SCRIPT. Menggandakan berarti
# rumus fingerprint punya salinan ketiga -- dan kalau salah satu berubah,
# lisensi diam-diam tidak cocok.
# ─────────────────────────────────────────────────────────────

HARDWARE_ID_SCRIPT = os.getenv("HARDWARE_ID_SCRIPT", "/app/hardware_id.py")


@app.get("/api/hardware-id/script", summary="Unduh script pengecek Hardware ID")
def download_hardware_id_script():
    """
    Unduh `hardware_id.py` untuk dijalankan di mesin/container target.

    Cara pakai di server target:
        # kalau aplikasi jalan langsung di host
        python3 hardware_id.py --json

        # kalau aplikasi jalan di Docker (WAJIB dari dalam container)
        docker compose cp hardware_id.py kai-be:/app/hardware_id.py
        docker compose exec kai-be python hardware_id.py --json
    """
    path = Path(HARDWARE_ID_SCRIPT)
    if not path.is_file():
        raise HTTPException(
            status_code=500,
            detail=(
                f"Script hardware id tidak ditemukan di '{path}'. "
                "Set env HARDWARE_ID_SCRIPT, atau pastikan compose me-mount "
                "hardwareID/hardware_id.py ke path tersebut."
            ),
        )
    return FileResponse(
        path=str(path),
        media_type="text/x-python",
        filename="hardware_id.py",
    )


@app.post("/api/hardware-id/verify", summary="Cek hasil hardware id yang di-paste")
def verify_hardware_id(payload: dict):
    """
    Terima JSON keluaran `hardware_id.py`, hitung ulang fingerprint-nya, dan
    bandingkan dengan nilai yang dilaporkan.

    Gunanya menangkap JSON yang ter-copy sebagian atau sudah diubah SEBELUM
    lisensi terlanjut diterbitkan -- kalau salah, aplikasi target akan 403 dan
    penyebabnya sulit dilacak.
    """
    required = ["board_uuid", "cpu_id", "mac_address", "disk_serial", "ram_gb"]
    missing = [f for f in required if f not in payload]
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Field wajib tidak ada: {missing}. Pastikan seluruh output JSON di-copy.",
        )

    # Rumus HARUS identik dengan hardwareID/hardware_id.py dan
    # kai-be/src/utils/dependecies.py -- kalau salah satu berubah, lisensi
    # tidak akan cocok.
    raw = "|".join(str(payload.get(f, "")) for f in required)
    computed = hashlib.sha256(raw.encode()).hexdigest()
    reported = payload.get("hardware_fingerprint")

    warnings = []
    unknown = [f for f in required if str(payload.get(f, "")).lower() == "unknown"]
    if unknown:
        warnings.append(
            f"Field berikut bernilai 'unknown': {unknown}. Fingerprint tetap sah, "
            "tapi jadi kurang unik -- pastikan ini memang dari mesin yang benar."
        )
    if str(payload.get("mac_address", "")).lower() != "unknown":
        warnings.append(
            "Fingerprint ikut bergantung pada MAC address. Kalau adapter jaringan "
            "diganti (atau container dibuat ulang tanpa MAC tetap), lisensi akan "
            "berhenti berlaku dan perlu diterbitkan ulang."
        )

    return {
        "match": (reported == computed) if reported else None,
        "reported_fingerprint": reported,
        "computed_fingerprint": computed,
        "os_info": payload.get("os_info"),
        "warnings": warnings,
    }


# ─────────────────────────────────────────────────────────────
# API ENDPOINTS
# ─────────────────────────────────────────────────────────────

@app.post("/api/apps", summary="Setup App & Generate RSA Key Pair")
def setup_app(app_in: AppCreate, db: Session = Depends(get_db)):
    """
    Daftarkan aplikasi baru.
    - Generate RSA key pair
    - Generate app_id jika tidak disediakan
    - Simpan semua ke database
    """
    if db.query(AppConfig).filter(AppConfig.app_name == app_in.app_name).first():
        raise HTTPException(status_code=400, detail="Aplikasi sudah terdaftar.")

    priv_key, pub_key = generate_rsa_keypair()
    generated_app_id = app_in.app_id or str(uuid.uuid4())

    new_app = AppConfig(
        app_name=app_in.app_name,
        private_key=priv_key,
        public_key=pub_key,
        available_features=json.dumps(app_in.available_features),
        app_id=generated_app_id,
    )
    db.add(new_app)
    db.commit()
    db.refresh(new_app)

    return {
        "message": f"Aplikasi '{app_in.app_name}' berhasil didaftarkan.",
        "app_id": generated_app_id,
        "public_key": pub_key,
        "note": (
            f"Tambahkan APP_ID={generated_app_id} ke file .env aplikasi target, "
            "dan masukkan nilai ini saat generate license."
        )
    }


@app.get("/api/apps", summary="Get All Apps & License Count")
def get_apps(db: Session = Depends(get_db)):
    apps = db.query(AppConfig).all()
    result = []
    for a in apps:
        lic_count = db.query(LicenseRecord).filter(
            LicenseRecord.app_name == a.app_name
        ).count()
        result.append({
            "app_name": a.app_name,
            "app_id": a.app_id,
            "available_features": json.loads(a.available_features) if a.available_features else [],
            "public_key": a.public_key,
            "total_licenses": lic_count,
        })
    return result


@app.get("/api/licenses/{app_name}", summary="Get Licenses by App")
def get_licenses_by_app(app_name: str, db: Session = Depends(get_db)):
    licenses = db.query(LicenseRecord).filter(
        LicenseRecord.app_name == app_name
    ).all()
    return licenses


@app.post("/api/licenses/generate", summary="Generate hardware-bound license.key")
def generate_license(lic_in: LicenseCreate, db: Session = Depends(get_db)):
    """
    Generate license file yang terikat ke:
    - app_id  → instance spesifik aplikasi
    - hardware_ids → mesin / server spesifik

    Signature mencakup semua field di atas sehingga tidak bisa dimodifikasi.
    """
    # 1. Validasi app config
    app_config = db.query(AppConfig).filter(
        AppConfig.app_name == lic_in.app_name
    ).first()
    if not app_config:
        raise HTTPException(status_code=404, detail="Aplikasi tidak ditemukan.")

    # 2. Validasi app_id cocok dengan yang terdaftar
    if app_config.app_id != lic_in.app_id:
        raise HTTPException(
            status_code=400,
            detail=(
                f"App ID tidak cocok. "
                f"Terdaftar: {app_config.app_id}, "
                f"Diberikan: {lic_in.app_id}"
            )
        )

    # 3. Validasi hardware_ids tidak kosong
    if lic_in.hardware_ids.is_empty():
        raise HTTPException(
            status_code=400,
            detail=(
                "Minimal satu hardware ID harus diisi. "
                "Jalankan `python hardware_id.py` di server target."
            )
        )

    # 4. Rekomendasikan hardware_fingerprint jika tidak ada
    hw_dict = {
        k: v for k, v in lic_in.hardware_ids.model_dump().items()
        if v is not None
    }
    if not hw_dict.get("hardware_fingerprint"):
        import warnings
        warnings.warn(
            "hardware_fingerprint tidak diisi. Disarankan menggunakan composite fingerprint "
            "agar lebih stabil saat hardware minor berubah."
        )

    # 5. Bangun license_data yang akan di-sign
    valid_until_date = datetime.utcnow() + timedelta(days=lic_in.valid_days)

    license_data = {
        "app_name": lic_in.app_name,
        "app_id": lic_in.app_id,
        "client_name": lic_in.client_name,
        "valid_until": valid_until_date.isoformat(),
        "features": sorted(lic_in.features),   # sort agar konsisten
        "hardware_ids": hw_dict,
        "strict_hardware": lic_in.strict_hardware,
        "issued_at": datetime.utcnow().isoformat(),
    }

    # 6. Sign
    signature = sign_data(app_config.private_key, license_data)

    final_license = {
        "data": license_data,
        "signature": signature,
    }

    # 7. Simpan ke DB
    new_lic = LicenseRecord(
        app_name=lic_in.app_name,
        client_name=lic_in.client_name,
        valid_until=valid_until_date,
        license_payload=json.dumps(final_license),
    )
    db.add(new_lic)
    db.commit()

    return final_license