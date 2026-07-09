import asyncio
import json
import logging
import aio_pika
from app.settings import Settings
from app.telemetria.repository import TelemetriaRepository
from app.telemetria.models import TelemetriaCreate
from app.redis_client import get_redis
from app.cassandra_client import cassandra_client

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

settings = Settings()
redis_client = get_redis()


async def process_message(message: aio_pika.IncomingMessage):
    """
    Consumeix un missatge de telemetria, el desa a Cassandra i actualitza Redis.
    """
    try:
        payload = json.loads(message.body.decode())
        telemetria = TelemetriaCreate(**payload)
        telemetria_repo = TelemetriaRepository()
        telemetria_repo.save(telemetria)

        redis_client.hset(
            f"dron:{telemetria.dron_id}:last_position",
            mapping={
                "latitud": telemetria.latitud,
                "longitud": telemetria.longitud,
                "altitud": telemetria.altitud,
            },
        )
        redis_client.zadd("drons:bateria", {str(telemetria.dron_id): telemetria.bateria})

        await message.ack()
        logger.info("Telemetria processada per dron %s", telemetria.dron_id)
    except Exception as exc:
        logger.exception("Error processant missatge. Enviant a DLQ: %s", exc)
        await message.reject(requeue=False)


async def main():
    await connect_cassandra_with_retry()
    connection = await aio_pika.connect_robust(
        f"amqp://{settings.rabbitmq_user}:{settings.rabbitmq_password}@{settings.rabbitmq_host}/"
    )

    async with connection:
        channel = await connection.channel()
        await channel.set_qos(prefetch_count=10)

        exchange = await channel.declare_exchange(
            "drone_topic_exchange",
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )
        dlx_exchange = await channel.declare_exchange(
            "telemetria_dlx",
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )
        queue = await channel.declare_queue(
            "telemetria_queue",
            durable=True,
            arguments={
                "x-dead-letter-exchange": "telemetria_dlx",
                "x-dead-letter-routing-key": "telemetria.error",
            },
        )
        await queue.bind(exchange, routing_key="drone.*.telemetria")

        errors_queue = await channel.declare_queue("telemetria_errors", durable=True)
        await errors_queue.bind(dlx_exchange, routing_key="telemetria.error")

        await queue.consume(process_message)
        logger.info("Worker escoltant 'telemetria_queue'...")

        await asyncio.Future()


async def connect_cassandra_with_retry(retries: int = 30, delay_seconds: float = 2.0):
    for attempt in range(1, retries + 1):
        try:
            await cassandra_client.connect()
            return
        except Exception as exc:
            if attempt == retries:
                raise
            logger.warning(
                "Cassandra no disponible encara (%s/%s): %s",
                attempt,
                retries,
                exc,
            )
            await asyncio.sleep(delay_seconds)


if __name__ == "__main__":
    asyncio.run(main())
