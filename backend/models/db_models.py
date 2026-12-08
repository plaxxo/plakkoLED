from sqlalchemy import Column, String, Integer, Boolean, DateTime, ForeignKey, JSON, func
from sqlalchemy.orm import relationship, declarative_base
from sqlalchemy.sql import text
from datetime import datetime
import uuid

from database import Base


class DBDevice(Base):
    """
    Database model for a WLED device.

    Represents a physical WLED controller with its properties and state.
    """
    __tablename__ = "devices"

    id = Column(
        String(36),
        primary_key=True,
        index=True,
        default=lambda: str(uuid.uuid4())
    )
    name = Column(String(100), nullable=False)
    ip_address = Column(String(15), nullable=False, unique=True)
    port = Column(Integer, default=80, nullable=False)
    hostname = Column(String(255), nullable=True)
    mac_address = Column(String(17), nullable=True, unique=True)
    description = Column(String(500), nullable=True)

    wled_version = Column(String(20), nullable=True)
    led_count = Column(Integer, nullable=True)
    max_power = Column(Integer, nullable=True)

    wifi_ssid = Column(String(32), nullable=True)
    wifi_bssid = Column(String(17), nullable=True)
    wifi_channel = Column(Integer, nullable=True)
    wifi_rssi = Column(Integer, nullable=True)

    is_online = Column(Boolean, default=False, nullable=False)
    last_seen = Column(DateTime(timezone=True), nullable=True)
    last_error = Column(String(500), nullable=True)

    group_id = Column(
        String(36),
        ForeignKey("groups.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    group = relationship("DBGroup", back_populates="devices", lazy="joined")

    def __repr__(self):
        return f"<DBDevice(id={self.id}, name={self.name}, ip={self.ip_address})>"

class DBGroup(Base):
    """
    Database model for a device group.

    Groups allow controlling multiple devices together.
    """
    __tablename__ = "groups"

    id = Column(
        String(36),
        primary_key=True,
        index=True,
        default=lambda: str(uuid.uuid4())
    )
    name = Column(String(100), nullable=False, unique=True)
    description = Column(String(500), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    devices = relationship(
        "DBDevice",
        back_populates="group",
        cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<DBGroup(id={self.id}, name={self.name})>"

class DBScene(Base):
    """
    Database model for a 3D room scene.

    Stores the scene document (room dimensions, objects, LED strip
    positions, strip-to-device mapping) as JSON. The document structure
    is owned by the frontend scene editor; the backend only persists it.
    """

    __tablename__ = "scenes"

    id = Column(
        String(36),
        primary_key=True,
        index=True,
        default=lambda: str(uuid.uuid4())
    )
    name = Column(String(100), nullable=False, unique=True)

    data = Column(JSON, nullable=False, default=dict)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    def __repr__(self):
        return f"<DBScene(id={self.id}, name={self.name})>"

class DBWledLog(Base):
    """
    Database model for a backend log entry.

    Captured from the root logger by LogCaptureHandler (log_service.py) and
    persisted by the log flush loop; displayed on the /logs web page.
    """

    __tablename__ = "wled_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    level = Column(String(10), nullable=False)
    source = Column(String(100), nullable=True)
    message = Column(String(2000), nullable=False)

    def __repr__(self):
        return f"<DBWledLog(id={self.id}, level={self.level}, message={self.message[:40]})>"
