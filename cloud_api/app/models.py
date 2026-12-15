from sqlalchemy import Column, String, Float, Integer, Boolean, DateTime, ForeignKey, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from .database import Base
import datetime
import uuid

class User(Base):
    __tablename__ = "users"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    tier = Column(String, server_default="free")
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))

class ApiKey(Base):
    __tablename__ = "api_keys"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    key_hash = Column(String, unique=True, nullable=False, index=True)
    prefix = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    daily_quota = Column(Integer, default=200)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))

class Camera(Base):
    __tablename__ = "cameras"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    roi_polygon = Column(String) # For SQLite compatibility or JSONB for Postgres
    sensitivity = Column(Float, default=0.7)
    cooldown_seconds = Column(Integer, default=15)
    active_hours = Column(String)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))

class Event(Base):
    __tablename__ = "events"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    camera_id = Column(UUID(as_uuid=True), ForeignKey("cameras.id", ondelete="CASCADE"), nullable=False)
    threat_level = Column(String, nullable=False)
    detected_objects = Column(String)
    action_summary = Column(String)
    is_intrusion = Column(Boolean, default=False)
    confidence = Column(Float)
    provider_used = Column(String)
    latency_ms = Column(Integer)
    grid_image_url = Column(String)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"), index=True)

class Webhook(Base):
    __tablename__ = "webhooks"
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    target_url = Column(String, nullable=False)
    secret_token = Column(String, nullable=False)
    min_threat_level = Column(String, nullable=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime(timezone=True), server_default=text("now()"))
