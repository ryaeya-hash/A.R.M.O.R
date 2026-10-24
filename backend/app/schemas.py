from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict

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

class TrainOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    number: str
    name: str
    source: str
    destination: str
    departure_time: str
    arrival_time: str
    base_fare: float

class TicketCreate(BaseModel):
    train_id: int
    source: str
    destination: str
    journey_date: date
    travel_class: Literal["general", "sleeper", "ac"]
    ticket_type: Literal["one-way", "return"]
    latitude: float
    longitude: float

class TicketOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    ticket_code: str
    passenger_id: int
    train_id: int
    source: str
    destination: str
    journey_date: date
    travel_class: str
    ticket_type: str
    fare: float
    payment_status: str
    status: str
    created_at: datetime

class GateEvent(BaseModel):
    event: Literal["ENTRY", "EXIT"]
    station: str
    ticket_id: int | None = None
    train_id: int | None = None
    latitude: float
    longitude: float
