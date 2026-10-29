from datetime import date, datetime, timedelta
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, computed_field
from .config import settings

class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    passenger_code: str | None
    name: str
    email: str
    phone: str
    role: str
    photo_path: str | None

class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut

class RegisterOut(BaseModel):
    message: str
    email: str
    email_sent: bool          # False means DEV MODE (OTP printed in the backend terminal)

class OtpVerify(BaseModel):
    email: str
    otp: str

class OtpResend(BaseModel):
    email: str

class TrainOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    number: str
    name: str
    source: str
    destination: str
    departure_time: str
    arrival_time: str
    line: str | None = None
    service_type: str | None = None

class ServiceOut(BaseModel):
    train_id: int
    number: str
    name: str
    service_type: str
    direction: str
    departure: str
    arrival: str
    duration_min: int
    fare_second: float
    fare_first: float

class TicketCreate(BaseModel):
    train_id: int
    source: str
    destination: str
    journey_date: date
    travel_class: Literal["second", "first"]
    ticket_type: Literal["one-way", "return"]
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    consent_gps: bool
    second_train_id: int | None = None
    change_station: str | None = None

class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_code: str
    passenger_id: int
    train_id: int
    second_train_id: int | None = None
    line: str | None = None
    source: str
    destination: str
    journey_date: date
    dep_time: str | None = None
    arr_time: str | None = None
    change_station: str | None = None
    second_dep_time: str | None = None
    second_arr_time: str | None = None
    travel_class: str
    ticket_type: str
    fare: float
    payment_status: str
    status: str
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    delete_on: datetime | None = None
    payment_mode: str | None = None
    delivery: str | None = "online"
    consent_gps: bool = False
    created_at: datetime

class GateEvent(BaseModel):
    event: Literal["ENTRY", "EXIT"]
    station: str
    ticket_id: int | None = None
    train_id: int | None = None
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)

class LocationPing(BaseModel):
    ticket_id: int
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class ForgotIn(BaseModel):
    email: str

class ResetIn(BaseModel):
    email: str
    otp: str
    new_password: str

class ProfileOut(BaseModel):
    id: int
    passenger_code: str | None
    name: str
    email: str | None          # None when the passenger has no email (registered at a counter)
    phone: str
    role: str
    has_photo: bool
    registered_at_counter: bool
    created_at: datetime

class ProfileUpdate(BaseModel):
    name: str
    phone: str

class PasswordChange(BaseModel):
    current_password: str
    new_password: str

class PassengerBrief(BaseModel):
    id: int
    passenger_code: str | None
    name: str
    phone: str
    email: str | None
    registered_at_counter: bool
    has_photo: bool

class StaffTicketCreate(BaseModel):
    passenger_id: int
    train_id: int
    source: str
    destination: str
    journey_date: date
    travel_class: Literal["second", "first"]
    ticket_type: Literal["one-way", "return"]
    cash_received: bool
    delivery: Literal["online", "print"]
    second_train_id: int | None = None
    change_station: str | None = None
