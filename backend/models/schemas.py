from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List
from datetime import datetime
from uuid import UUID, uuid4


class DeviceBase(BaseModel):
    """Base schema for Device with common fields."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="User-friendly name for the device"
    )
    ip_address: str = Field(
        ...,
        min_length=7,
        max_length=15,
        description="IPv4 address of the WLED device"
    )
    port: int = Field(
        default=80,
        ge=1,
        le=65535,
        description="HTTP port for WLED API"
    )
    hostname: Optional[str] = Field(
        default=None,
        max_length=255,
        description="mDNS hostname (e.g., wled-123456.local)"
    )
    mac_address: Optional[str] = Field(
        default=None,
        max_length=17,
        description="MAC address of the device"
    )
    description: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Optional description of the device"
    )
    group_id: Optional[UUID] = Field(
        default=None,
        description="ID of the group this device belongs to"
    )

class DeviceCreate(DeviceBase):
    """Schema for creating a new Device."""
    pass

class DeviceUpdate(BaseModel):
    """Schema for updating a Device."""

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100
    )
    ip_address: Optional[str] = Field(
        default=None,
        min_length=7,
        max_length=15
    )
    port: Optional[int] = Field(
        default=None,
        ge=1,
        le=65535
    )
    hostname: Optional[str] = Field(
        default=None,
        max_length=255
    )
    mac_address: Optional[str] = Field(
        default=None,
        max_length=17
    )
    description: Optional[str] = Field(
        default=None,
        max_length=500
    )
    group_id: Optional[UUID] = Field(default=None)

class DeviceInDB(DeviceBase):
    """Schema for Device as stored in database."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(
        default_factory=uuid4,
        description="Unique identifier for the device"
    )
    wled_version: Optional[str] = Field(
        default=None,
        max_length=20,
        description="WLED firmware version"
    )
    led_count: Optional[int] = Field(
        default=None,
        ge=0,
        description="Number of LEDs on the device"
    )
    max_power: Optional[int] = Field(
        default=None,
        ge=0,
        description="Maximum power in mW"
    )
    wifi_ssid: Optional[str] = Field(
        default=None,
        max_length=32,
        description="SSID of the WiFi network the device is connected to"
    )
    wifi_bssid: Optional[str] = Field(
        default=None,
        max_length=17,
        description="BSSID of the connected WiFi access point"
    )
    wifi_channel: Optional[int] = Field(
        default=None,
        ge=0,
        description="WiFi channel of the connected network"
    )
    wifi_rssi: Optional[int] = Field(
        default=None,
        description="WiFi signal strength in dBm"
    )
    is_online: bool = Field(
        default=False,
        description="Whether the device is currently online"
    )
    last_seen: Optional[datetime] = Field(
        default=None,
        description="Last time the device was seen online"
    )
    last_error: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Last error message"
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Creation timestamp"
    )
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Last update timestamp"
    )
    group: Optional["GroupInDB"] = Field(
        default=None,
        description="Group this device belongs to (when eager-loaded)"
    )

class DeviceState(BaseModel):
    """Schema for WLED device state."""

    on: bool = Field(description="Whether the device is on")
    brightness: int = Field(ge=0, le=255, description="Brightness level (0-255)")
    transition: int = Field(ge=0, description="Transition time in 100ms units")
    effect: Optional[str] = Field(default=None, description="Current effect ID")
    speed: Optional[int] = Field(default=None, ge=0, le=255, description="Effect speed")
    intensity: Optional[int] = Field(default=None, ge=0, le=255, description="Effect intensity")
    palette: Optional[str] = Field(default=None, description="Current palette ID")
    color: Optional[List[int]] = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="RGB color as [R, G, B]"
    )

class DeviceWithState(DeviceInDB):
    """Device with its current state."""
    state: Optional[DeviceState] = Field(default=None)

class DeviceSearchParams(BaseModel):
    """Parameters for searching devices."""

    q: str = Field(
        default="",
        description="Search query (searches name, ip_address, hostname, description)"
    )
    group_id: Optional[UUID] = Field(
        default=None,
        description="Filter by group ID"
    )
    is_online: Optional[bool] = Field(
        default=None,
        description="Filter by online status"
    )
    limit: int = Field(
        default=50,
        ge=1,
        le=100,
        description="Maximum number of items per page"
    )
    offset: int = Field(
        default=0,
        ge=0,
        description="Offset for pagination"
    )

class DeviceSearchResult(BaseModel):
    """Result of device search."""

    items: List[DeviceInDB] = Field(default_factory=list)
    total: int = Field(description="Total number of matching devices")
    limit: int = Field(description="Items per page")
    offset: int = Field(description="Current offset")

class GroupBase(BaseModel):
    """Base schema for Group."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Name of the group"
    )
    description: Optional[str] = Field(
        default=None,
        max_length=500,
        description="Optional description of the group"
    )

class GroupCreate(GroupBase):
    """Schema for creating a new Group."""
    pass

class GroupUpdate(BaseModel):
    """Schema for updating a Group."""

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100
    )
    description: Optional[str] = Field(
        default=None,
        max_length=500
    )

class GroupInDB(GroupBase):
    """Schema for Group as stored in database."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(
        default_factory=uuid4,
        description="Unique identifier for the group"
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Creation timestamp"
    )
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Last update timestamp"
    )

class GroupWithDevices(GroupInDB):
    """Group with its devices."""
    devices: List[DeviceInDB] = Field(default_factory=list)

DeviceInDB.model_rebuild()


class SceneCreate(BaseModel):
    """Schema for creating a scene."""

    name: str = Field(
        ...,
        min_length=1,
        max_length=100,
        description="Name of the scene"
    )
    data: dict = Field(
        default_factory=dict,
        description="Scene document (room, strips, objects) as JSON"
    )

class SceneUpdate(BaseModel):
    """Schema for updating a scene."""

    name: Optional[str] = Field(
        default=None,
        min_length=1,
        max_length=100
    )
    data: Optional[dict] = Field(
        default=None,
        description="Scene document (room, strips, objects) as JSON"
    )

class SceneInDB(BaseModel):
    """Schema for Scene as stored in database."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID = Field(
        default_factory=uuid4,
        description="Unique identifier for the scene"
    )
    name: str = Field(description="Name of the scene")
    data: dict = Field(
        default_factory=dict,
        description="Scene document (room, strips, objects) as JSON"
    )
    created_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Creation timestamp"
    )
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        description="Last update timestamp"
    )

class DiscoveredDevice(BaseModel):
    """Schema for a device discovered via mDNS."""

    name: str = Field(description="Service name")
    addresses: List[str] = Field(description="List of IP addresses")
    port: int = Field(description="Port number")
    hostname: Optional[str] = Field(default=None, description="Hostname")
    service_type: str = Field(description="Service type")

class DiscoveryScanResult(BaseModel):
    """Result of a discovery scan."""

    found_devices: List[DiscoveredDevice] = Field(default_factory=list)
    scan_duration: float = Field(description="Duration of scan in seconds")
    timestamp: datetime = Field(default_factory=datetime.utcnow)

class MessageResponse(BaseModel):
    """Generic message response."""
    status: str = Field(description="Status message")
    message: Optional[str] = Field(default=None, description="Additional message")

class ErrorResponse(BaseModel):
    """Error response schema."""
    detail: str = Field(description="Error detail message")
