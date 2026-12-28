
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import config
from database import init_db
from logging_config import RequestLoggingMiddleware, configure_logging
from routers import auth, github, repos, scanner

configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging(force=True)
    init_db()
    yield


app = FastAPI(title="Rino API", version="0.2.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestLoggingMiddleware)

app.include_router(auth.router)
app.include_router(github.router)
app.include_router(repos.router)
app.include_router(scanner.router)


@app.get("/")
def home():
    return {"message": "Welcome to the API"}


@app.get("/health")
def health_check():
    return {"status": "Healthy"}
