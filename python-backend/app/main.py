import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

logging.basicConfig(level=logging.INFO)

from .database import engine, Base
from .routers import auth, profile, skills, jobs, applications
from .seed_jobs import run as _seed_jobs

Base.metadata.create_all(bind=engine)
_seed_jobs()

app = FastAPI(title="GISMA Career Connect API", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(profile.router)
app.include_router(skills.router)
app.include_router(jobs.router)
app.include_router(applications.router)


@app.get("/health")
def health():
    return {"status": "ok"}
