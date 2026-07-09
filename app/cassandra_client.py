from cassandra.cluster import Cluster
from app.settings import Settings

settings = Settings()


class CassandraClient:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super(CassandraClient, cls).__new__(cls)
            cls._instance.cluster = None
            cls._instance.session = None
        return cls._instance

    async def connect(self):
        self._connect()

    def _connect(self):
        if self.session:
            return self.session

        hosts = [host.strip() for host in settings.cassandra_hosts.split(",") if host.strip()]
        self.cluster = Cluster(hosts)
        try:
            self.session = self.cluster.connect()
            self._prepare_keyspace()
        except Exception:
            self.close()
            raise
        return self.session

    def _prepare_keyspace(self):
        self.session.execute(
            f"""
            CREATE KEYSPACE IF NOT EXISTS {settings.cassandra_keyspace}
            WITH replication = {{'class': 'SimpleStrategy', 'replication_factor': '1'}}
            """
        )
        self.session.set_keyspace(settings.cassandra_keyspace)

    def get_session(self):
        if self.session is None:
            return self._connect()
        return self.session

    def close(self):
        if self.cluster:
            self.cluster.shutdown()
            self.cluster = None
            self.session = None

cassandra_client = CassandraClient()
