from fastapi import FastAPI
from typing import Union
from app.routers.auth import router as auth_router

from app.routers.documents import router as documents_router

app = FastAPI()
app.include_router(auth_router)

app.include_router(documents_router)


@app.get("/")
def read_root():
    return{"Hello":"World"}


