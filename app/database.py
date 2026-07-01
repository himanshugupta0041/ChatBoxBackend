import logging
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from app.config import get_settings

logger = logging.getLogger(__name__)

class MockCursor:
    def __init__(self, data):
        self.data = data
        self.index = 0

    def sort(self, key, direction=-1):
        reverse = direction == -1
        def get_key(x):
            val = x.get(key)
            if isinstance(val, str):
                return val
            if val is None:
                return ""
            return str(val)
        self.data = sorted(
            self.data,
            key=get_key,
            reverse=reverse
        )
        return self

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.index < len(self.data):
            val = self.data[self.index]
            self.index += 1
            return val
        raise StopAsyncIteration

class MockCollection:
    def __init__(self):
        self._data = {}

    async def insert_one(self, doc):
        id_ = doc.get("session_id")
        self._data[id_] = doc
        return doc

    def find(self, query=None):
        return MockCursor(list(self._data.values()))

    async def find_one(self, query):
        id_ = query.get("session_id")
        return self._data.get(id_)

    async def delete_one(self, query):
        id_ = query.get("session_id")
        if id_ in self._data:
            del self._data[id_]
            class Result:
                deleted_count = 1
            return Result()
        class Result:
            deleted_count = 0
        return Result()

    async def find_one_and_update(self, query, update, return_document=True):
        id_ = query.get("session_id")
        doc = self._data.get(id_)
        if not doc:
            return None
        
        # Apply updates
        if "$push" in update:
            for field, val in update["$push"].items():
                if field not in doc:
                    doc[field] = []
                doc[field].append(val)
        if "$set" in update:
            for field, val in update["$set"].items():
                doc[field] = val
        
        self._data[id_] = doc
        return doc

class MockDatabase:
    def __init__(self):
        self.collections = {}

    def __getitem__(self, name):
        if name not in self.collections:
            self.collections[name] = MockCollection()
        return self.collections[name]

    async def command(self, cmd, *args, **kwargs):
        if cmd == "ping":
            return {"ok": 1}
        raise NotImplementedError(f"Command {cmd} is not mocked")

class MockClient:
    def __init__(self, settings):
        self.db = MockDatabase()
        self.settings = settings

    def __getitem__(self, name):
        return self.db

    def close(self):
        pass

_client = None
_is_mock = False


async def connect_db() -> None:
    global _client, _is_mock
    settings = get_settings()
    try:
        # Attempt standard MongoDB connection and verify with ping
        temp_client = AsyncIOMotorClient(settings.mongodb_uri, serverSelectionTimeoutMS=2000)
        await temp_client[settings.mongodb_db].command("ping")
        _client = temp_client
        _is_mock = False
        logger.info("Successfully connected to MongoDB")
    except Exception as e:
        logger.warning(f"Could not connect to MongoDB ({e}). Falling back to In-Memory Mock Database.")
        _client = MockClient(settings)
        _is_mock = True


async def close_db() -> None:
    global _client
    if _client:
        _client.close()
        _client = None


def get_db():
    if _client is None:
        raise RuntimeError("Database not connected")
    settings = get_settings()
    return _client[settings.mongodb_db]

