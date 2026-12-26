from typing import Literal
from pydantic import BaseModel, Field

class DeviceCreate(BaseModel):
    serial_number: str
    device_secret: str = Field(min_length=16)
    model: str = "LILY-V1"
    hardware_version: str | None = None

class DeviceClaim(BaseModel):
    serial_number: str
    name: str | None = None


class DeviceRename(BaseModel):
    name: str = Field(min_length=1, max_length=120)

class DeviceActivate(BaseModel):
    serial_number: str
    device_secret: str
    pairing_token: str
    firmware_version: str | None = None
    device_type_key: str | None = None

class LightCommand(BaseModel):
    enabled: bool
    animation: Literal["solid", "breathe", "rainbow"] | None = None
    brightness: int | None = Field(default=None, ge=0, le=100)
    r: int | None = Field(default=None, ge=0, le=255)
    g: int | None = Field(default=None, ge=0, le=255)
    b: int | None = Field(default=None, ge=0, le=255)

class VolumeCommand(BaseModel):
    volume: int = Field(ge=0, le=100)


class DeviceModelChange(BaseModel):
    model_key: str
