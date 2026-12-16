"""HTTP API. Milestone 1 exposes only the health check; /ask arrives in milestone 4."""

from fastapi import FastAPI
from pydantic import BaseModel

from pitwall import __version__


class Health(BaseModel):
    status: str
    version: str


app = FastAPI(title="PitWall", version=__version__)


@app.get("/health", response_model=Health)
def health() -> Health:
    return Health(status="ok", version=__version__)
