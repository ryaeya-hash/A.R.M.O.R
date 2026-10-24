import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from .database import Base, engine, SessionLocal
from .models import Train
from .routers import auth, tickets
from .config import settings

Base.metadata.create_all(bind=engine)
os.makedirs(settings.upload_dir, exist_ok=True)

app = FastAPI(title="A.R.M.O.R. API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.mount("/uploads", StaticFiles(directory=settings.upload_dir), name="uploads")
app.include_router(auth.router)
app.include_router(tickets.router)

@app.on_event("startup")
def seed_trains():
    db = SessionLocal()
    if db.query(Train).count() == 0:
        db.add_all([
            Train(number="12001", name="Mumbai Express", source="Thane", destination="Pune", departure_time="06:15", arrival_time="10:30", base_fare=150),
            Train(number="12002", name="Deccan Queen", source="Mumbai CSMT", destination="Pune", departure_time="07:10", arrival_time="10:25", base_fare=180),
            Train(number="12003", name="Konkan Link", source="Thane", destination="Ratnagiri", departure_time="08:00", arrival_time="14:45", base_fare=260),
            Train(number="12004", name="Nashik Passenger", source="Thane", destination="Nashik", departure_time="09:20", arrival_time="12:40", base_fare=120),
            Train(number="12005", name="Pune Return", source="Pune", destination="Thane", departure_time="16:00", arrival_time="20:15", base_fare=150),
        ])
        db.commit()
    db.close()
