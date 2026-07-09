from datetime import datetime
from typing import List, Optional

from cassandra import ConsistencyLevel
from cassandra.query import PreparedStatement, SimpleStatement

from app.cassandra_client import cassandra_client
from app.telemetria.models import Telemetria, TelemetriaCreate


class TelemetriaRepository:
    def __init__(self):
        self.session = cassandra_client.get_session()
        self._prepare_table()
        self.insert_stmt: PreparedStatement = self.session.prepare(
            """
            INSERT INTO telemetria (
                dron_id, timestamp, latitud, longitud, altitud, bateria,
                velocidad_viento, temperatura_motor
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """
        )

    def _prepare_table(self):
        """Create the telemetry table optimized by drone and descending timestamp."""
        self.session.execute(
            """
            CREATE TABLE IF NOT EXISTS telemetria (
                dron_id int,
                timestamp timestamp,
                latitud double,
                longitud double,
                altitud double,
                bateria double,
                velocidad_viento double,
                temperatura_motor double,
                PRIMARY KEY ((dron_id), timestamp)
            ) WITH CLUSTERING ORDER BY (timestamp DESC)
            """
        )

    def save(
        self,
        telemetria: TelemetriaCreate,
        consistency_level: ConsistencyLevel = ConsistencyLevel.ONE,
    ) -> Telemetria:
        """Persist one telemetry sample with the requested consistency level."""
        timestamp = datetime.utcnow()
        bound_stmt = self.insert_stmt.bind(
            (
                telemetria.dron_id,
                timestamp,
                telemetria.latitud,
                telemetria.longitud,
                telemetria.altitud,
                telemetria.bateria,
                telemetria.velocidad_viento,
                telemetria.temperatura_motor,
            )
        )
        bound_stmt.consistency_level = consistency_level
        self.session.execute(bound_stmt)

        return Telemetria(**telemetria.dict(), timestamp=timestamp)

    def get_by_dron(
        self,
        dron_id: int,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> List[Telemetria]:
        """Fetch telemetry for one drone, optionally filtered by timestamp range."""
        if start_time and end_time:
            query = SimpleStatement(
                """
                SELECT dron_id, timestamp, latitud, longitud, altitud, bateria,
                       velocidad_viento, temperatura_motor
                FROM telemetria
                WHERE dron_id = %s AND timestamp >= %s AND timestamp <= %s
                """,
                consistency_level=ConsistencyLevel.ONE,
            )
            rows = self.session.execute(query, (dron_id, start_time, end_time))
        elif start_time:
            query = SimpleStatement(
                """
                SELECT dron_id, timestamp, latitud, longitud, altitud, bateria,
                       velocidad_viento, temperatura_motor
                FROM telemetria
                WHERE dron_id = %s AND timestamp >= %s
                """,
                consistency_level=ConsistencyLevel.ONE,
            )
            rows = self.session.execute(query, (dron_id, start_time))
        elif end_time:
            query = SimpleStatement(
                """
                SELECT dron_id, timestamp, latitud, longitud, altitud, bateria,
                       velocidad_viento, temperatura_motor
                FROM telemetria
                WHERE dron_id = %s AND timestamp <= %s
                """,
                consistency_level=ConsistencyLevel.ONE,
            )
            rows = self.session.execute(query, (dron_id, end_time))
        else:
            query = SimpleStatement(
                """
                SELECT dron_id, timestamp, latitud, longitud, altitud, bateria,
                       velocidad_viento, temperatura_motor
                FROM telemetria
                WHERE dron_id = %s
                """,
                consistency_level=ConsistencyLevel.ONE,
            )
            rows = self.session.execute(query, (dron_id,))

        return [Telemetria(**row._asdict()) for row in rows]

    def get_stats(self, dron_id: int) -> dict:
        """Calculate aggregate telemetry stats for one drone in Cassandra."""
        query = SimpleStatement(
            """
            SELECT AVG(bateria) as avg_bateria, MAX(altitud) as max_altitud,
                   AVG(velocidad_viento) as avg_viento
            FROM telemetria
            WHERE dron_id = %s
            """,
            consistency_level=ConsistencyLevel.ONE,
        )
        row = self.session.execute(query, (dron_id,)).one()
        if not row:
            return {}
        return {
            "avg_bateria": row.avg_bateria,
            "max_altitud": row.max_altitud,
            "avg_viento": row.avg_viento,
        }
