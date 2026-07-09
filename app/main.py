from fastapi import FastAPI
from app.drons.controller import router as drons_router
from app.telemetria.router import router as telemetria_router

from app.rabbitmq_client import rabbitmq_client
from app.cassandra_client import cassandra_client

app = FastAPI(title="Dron Logistics API - Messaging Edition", version="0.5.0")

@app.on_event("startup")
async def startup():
    await rabbitmq_client.connect()
    await cassandra_client.connect()

@app.on_event("shutdown")
async def shutdown():
    await rabbitmq_client.close()
    cassandra_client.close()

app.include_router(drons_router)
app.include_router(telemetria_router)

@app.get("/")
def index():
    return {"name": app.title, "version": app.version}
