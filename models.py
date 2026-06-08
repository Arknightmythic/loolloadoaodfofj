from sqlalchemy import Column, Integer, String, Text, DateTime, ForeignKey
from sqlalchemy.ext.declarative import declarative_base

Base = declarative_base()

class AppConfig(Base):
    __tablename__ = "app_configs"
    id = Column(Integer, primary_key=True, index=True)
    app_name = Column(String, unique=True, index=True)
    private_key = Column(Text)
    public_key = Column(Text)
    available_features = Column(Text) # <-- BARU: Untuk menyimpan list fitur

class LicenseRecord(Base):
    __tablename__ = "licenses"
    id = Column(Integer, primary_key=True, index=True)
    app_name = Column(String, ForeignKey("app_configs.app_name"))
    client_name = Column(String)
    valid_until = Column(DateTime)
    license_payload = Column(Text)