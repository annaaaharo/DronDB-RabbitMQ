from fastapi import HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from uuid import UUID

from . import models, schemas
from ..redis_client import get_redis

BATTERY_LEADERBOARD_KEY = "drons_battery_leaderboard"
DRON_LOCATIONS_KEY = "drons_locations"


def get_dron(db: Session, dron_id: UUID) -> Optional[models.Dron]:
    return db.query(models.Dron).filter(models.Dron.id == dron_id).first()


def get_dron_by_name(db: Session, name: str) -> Optional[models.Dron]:
    return db.query(models.Dron).filter(models.Dron.name == name).first()


def get_drons(db: Session, skip: int = 0, limit: int = 100) -> List[models.Dron]:
    return db.query(models.Dron).offset(skip).limit(limit).all()


def create_dron(db: Session, dron: schemas.DronCreate) -> models.Dron:
    db_dron = models.Dron(
        name=dron.name,
        latitude=dron.latitude,
        longitude=dron.longitude,
    )
    db.add(db_dron)
    db.commit()
    db.refresh(db_dron)
    _save_dron_to_redis(db_dron)
    return db_dron


def record_data(db: Session, dron_id: UUID, data: schemas.DronData) -> models.Dron:
    db_dron = get_dron(db, dron_id)
    if db_dron is None:
        raise HTTPException(status_code=404, detail="Dron not found")

    if data.status == "en_vol" and data.battery_level < 20:
        raise HTTPException(status_code=400, detail="Cannot fly with battery below 20%")

    db_dron.battery_level = data.battery_level
    db_dron.last_seen = data.last_seen
    db_dron.status = data.status
    db_dron.last_telemetry = data.last_seen

    db.commit()
    db.refresh(db_dron)
    _save_dron_to_redis(db_dron)
    return db_dron


def delete_dron(db: Session, dron_id: UUID):
    db_dron = get_dron(db, dron_id)
    if db_dron is None:
        raise HTTPException(status_code=404, detail="Dron not found")

    dron_key = str(dron_id)
    redis = get_redis()
    redis.delete(f"dron:{dron_key}", f"dron:{dron_key}:last_position")
    redis.zrem(BATTERY_LEADERBOARD_KEY, dron_key)
    redis.zrem(DRON_LOCATIONS_KEY, dron_key)

    db.delete(db_dron)
    db.commit()
    return {"status": "deleted"}


def get_leaderboard(db: Session, limit: int = 10):
    redis = get_redis()
    ranked_ids = redis.zrevrange(BATTERY_LEADERBOARD_KEY, 0, limit - 1)
    if not ranked_ids:
        return []

    dron_uuids = [UUID(dron_id) for dron_id in ranked_ids]
    drons_by_id = {
        str(dron.id): dron
        for dron in db.query(models.Dron).filter(models.Dron.id.in_(dron_uuids)).all()
    }
    return [drons_by_id[dron_id] for dron_id in ranked_ids if dron_id in drons_by_id]


def search_by_location(db: Session, longitude: float, latitude: float, radius_km: float):
    redis = get_redis()
    raw_ids = redis.georadius(
        DRON_LOCATIONS_KEY,
        longitude,
        latitude,
        radius_km,
        unit="km",
        sort="ASC",
    )
    if not raw_ids:
        return []

    dron_uuids = [UUID(dron_id) for dron_id in raw_ids]
    drons_by_id = {
        str(dron.id): dron
        for dron in db.query(models.Dron).filter(models.Dron.id.in_(dron_uuids)).all()
    }
    return [drons_by_id[dron_id] for dron_id in raw_ids if dron_id in drons_by_id]


def _save_dron_to_redis(dron: models.Dron) -> None:
    redis = get_redis()
    dron_id = str(dron.id)
    redis.hset(
        f"dron:{dron_id}",
        mapping={
            "id": dron_id,
            "name": dron.name,
            "latitude": dron.latitude,
            "longitude": dron.longitude,
            "status": dron.status,
            "last_seen": dron.last_seen.isoformat(),
            "battery_level": dron.battery_level,
        },
    )
    redis.zadd(BATTERY_LEADERBOARD_KEY, {dron_id: dron.battery_level})
    redis.execute_command("GEOADD", DRON_LOCATIONS_KEY, dron.longitude, dron.latitude, dron_id)
