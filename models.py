
from sqlalchemy import Column, Integer, String, Text, DateTime
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()


class AppConfig(Base):
    __tablename__ = "app_configs"

    id = Column(Integer, primary_key=True, index=True)
    app_name = Column(String, unique=True, index=True)
    app_id = Column(String, unique=True, index=True, nullable=True)   # ← BARU
    private_key = Column(Text)
    public_key = Column(Text)
    available_features = Column(Text)   # JSON string


class LicenseRecord(Base):
    __tablename__ = "licenses"

    id = Column(Integer, primary_key=True, index=True)
    app_name = Column(String)           # tidak pakai ForeignKey agar portable
    client_name = Column(String)
    valid_until = Column(DateTime)
    license_payload = Column(Text)      # JSON full license file