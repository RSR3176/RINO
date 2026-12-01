<<<<<<< HEAD
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
=======
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from database import init_db
from routers import auth, github, repos


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # creates missing tables; does not alter existing ones (see schema.sql)
    yield


app = FastAPI(title="Rino API", version="0.2.0", lifespan=lifespan)

# Auth is a Bearer header, not a cookie, so credentials/cookies are not needed.
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
>>>>>>> eb22de7 (Add token auth, GitHub connect, repo CRUD, readiness checks, homepage UI)
    allow_methods=["*"],
    allow_headers=["*"],
)

<<<<<<< HEAD
=======
app.include_router(auth.router)
app.include_router(github.router)
app.include_router(repos.router)


>>>>>>> eb22de7 (Add token auth, GitHub connect, repo CRUD, readiness checks, homepage UI)
@app.get("/")
def home():
    return {"message": "Welcome to the API"}

<<<<<<< HEAD
=======

>>>>>>> eb22de7 (Add token auth, GitHub connect, repo CRUD, readiness checks, homepage UI)
@app.get("/health")
def health_check():
    return {"status": "Healthy"}
