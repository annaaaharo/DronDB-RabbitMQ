import aio_pika
import asyncio
import json
from app.settings import Settings

settings = Settings()


class RabbitMQClient:
    def __init__(self):
        self.connection = None
        self.channel = None
        self.exchange = None
        self.dlx_exchange = None
        self.telemetria_queue = None
        self.telemetria_errors_queue = None
        self.loop = None

    async def connect(self):
        self._drop_stale_connection()
        if self.connection and not self.connection.is_closed and self.channel and not self.channel.is_closed:
            return

        self.connection = await aio_pika.connect_robust(
            f"amqp://{settings.rabbitmq_user}:{settings.rabbitmq_password}@{settings.rabbitmq_host}/"
        )
        self.loop = asyncio.get_running_loop()
        self.channel = await self.connection.channel()
        await self.channel.set_qos(prefetch_count=10)

        self.exchange = await self.channel.declare_exchange(
            "drone_topic_exchange",
            aio_pika.ExchangeType.TOPIC,
            durable=True,
        )

        self.dlx_exchange = await self.channel.declare_exchange(
            "telemetria_dlx",
            aio_pika.ExchangeType.DIRECT,
            durable=True,
        )

        self.telemetria_queue = await self.channel.declare_queue(
            "telemetria_queue",
            durable=True,
            arguments={
                "x-dead-letter-exchange": "telemetria_dlx",
                "x-dead-letter-routing-key": "telemetria.error",
            },
        )

        await self.telemetria_queue.bind(
            self.exchange,
            routing_key="drone.*.telemetria",
        )

        self.telemetria_errors_queue = await self.channel.declare_queue(
            "telemetria_errors",
            durable=True,
        )
        await self.telemetria_errors_queue.bind(
            self.dlx_exchange,
            routing_key="telemetria.error",
        )

    async def publish_telemetria(self, dron_id: int, data: dict):
        if self._needs_connection():
            await self.connect()

        message = aio_pika.Message(
            body=json.dumps(data).encode(),
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
        )

        await self.exchange.publish(
            message,
            routing_key=f"drone.{dron_id}.telemetria"
        )
        if settings.environment == "test":
            await self.close()

    async def close(self):
        if self.connection and not self.connection.is_closed:
            await self.connection.close()
        self.connection = None
        self.channel = None
        self.exchange = None
        self.dlx_exchange = None
        self.telemetria_queue = None
        self.telemetria_errors_queue = None
        self.loop = None

    def _needs_connection(self) -> bool:
        return (
            self.loop is not asyncio.get_running_loop()
            or self.connection is None
            or self.connection.is_closed
            or self.channel is None
            or self.channel.is_closed
            or self.exchange is None
        )

    def _drop_stale_connection(self) -> None:
        if self.loop is asyncio.get_running_loop():
            return

        self.connection = None
        self.channel = None
        self.exchange = None
        self.dlx_exchange = None
        self.telemetria_queue = None
        self.telemetria_errors_queue = None
        self.loop = None


rabbitmq_client = RabbitMQClient()
