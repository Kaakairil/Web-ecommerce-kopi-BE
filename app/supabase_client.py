import os
from datetime import timedelta

from supabase import ClientOptions, create_client, Client
from datetime import datetime

class SupabaseDB:
    _instance = None
    
    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance.client = None
        return cls._instance
    
    def __init__(self):
        pass
    
    def _ensure_client(self):
        if self.client is None:
            url = os.environ.get("SUPABASE_URL")
            key = os.environ.get("SUPABASE_KEY")
            if not url or not key:
                raise ValueError("SUPABASE_URL and SUPABASE_KEY must be set in environment")
            # Timeouts: a hung Supabase call must never hold a gunicorn
            # worker past the request timeout (60s in Dockerfile). 10s covers
            # normal queries with headroom for cold starts.
            # postgrest wants int seconds; storage/function accept timedelta
            opts = ClientOptions(
                postgrest_client_timeout=10,
                storage_client_timeout=timedelta(seconds=10),
                function_client_timeout=timedelta(seconds=10),
            )
            self.client: Client = create_client(url, key, opts)
    
    def get_client(self) -> Client:
        self._ensure_client()
        return self.client
    
    def table(self, table_name: str):
        self._ensure_client()
        return self.client.table(table_name)

    def rpc(self, fn: str, params: dict):
        self._ensure_client()
        return self.client.rpc(fn, params).execute().data

db = SupabaseDB()

class QueryHelper:
    @staticmethod
    def dict_to_payload(data: dict) -> dict:
        payload = {}
        for key, value in data.items():
            if value is None:
                continue
            if isinstance(value, datetime):
                payload[key] = value.isoformat()
            else:
                payload[key] = value
        return payload
    
    @staticmethod
    def handle_response(response):
        if response.data:
            return response.data
        return None
    
    @staticmethod
    def execute_query(query, retries: int = 3):
        """Execute with exponential backoff + jitter on transient failures.

        Retries only what is safe to retry: SELECT-shaped queries (no client
        mutator chained). Writes must stay outside this path — a retried
        INSERT could double-commit.
        """
        import random
        import time

        if not hasattr(query, "insert") and not hasattr(query, "update"):
            delay = 0.5
            for attempt in range(retries):
                try:
                    return QueryHelper.handle_response(query.execute())
                except Exception:
                    if attempt == retries - 1:
                        raise
                    time.sleep(delay + random.uniform(0, delay / 2))
                    delay *= 2
        try:
            response = query.execute()
            return QueryHelper.handle_response(response)
        except Exception as e:
            raise Exception(f"Query error: {str(e)}")
