import uuid
from datetime import datetime

from app.database import get_db
from app.models.schemas import ChatMessage, ContactData, SessionState, SessionSummary


class SessionService:
    def _collection(self):
        return get_db()["sessions"]

    async def create_session(self, title: str = "New Chat") -> SessionState:
        session_id = str(uuid.uuid4())
        session = SessionState(session_id=session_id, title=title)
        await self._collection().insert_one(session.model_dump(mode="json"))
        return session

    async def list_sessions(self) -> list[SessionSummary]:
        cursor = self._collection().find().sort("updated_at", -1)
        sessions = []
        async for doc in cursor:
            sessions.append(
                SessionSummary(
                    session_id=doc["session_id"],
                    title=doc.get("title", "New Chat"),
                    created_at=doc.get("created_at"),
                    updated_at=doc.get("updated_at"),
                    message_count=len(doc.get("messages", [])),
                )
            )
        return sessions

    async def get_session(self, session_id: str) -> SessionState | None:
        doc = await self._collection().find_one({"session_id": session_id})
        if not doc:
            return None
        return SessionState(**doc)

    async def delete_session(self, session_id: str) -> bool:
        result = await self._collection().delete_one({"session_id": session_id})
        return result.deleted_count > 0

    async def add_message(self, session_id: str, message: ChatMessage) -> SessionState | None:
        result = await self._collection().find_one_and_update(
            {"session_id": session_id},
            {
                "$push": {"messages": message.model_dump(mode="json")},
                "$set": {"updated_at": datetime.utcnow()},
            },
            return_document=True,
        )
        if not result:
            return None
        return SessionState(**result)

    async def update_session_context(
        self,
        session_id: str,
        *,
        pending_card_image_url: str | None = None,
        pending_contact: ContactData | None = None,
        sheet_row_id: str | None = None,
        title: str | None = None,
    ) -> SessionState | None:
        updates: dict = {"updated_at": datetime.utcnow()}
        if pending_card_image_url is not None:
            updates["pending_card_image_url"] = pending_card_image_url
        if pending_contact is not None:
            updates["pending_contact"] = pending_contact.model_dump()
        if sheet_row_id is not None:
            updates["sheet_row_id"] = sheet_row_id
        if title is not None:
            updates["title"] = title

        result = await self._collection().find_one_and_update(
            {"session_id": session_id},
            {"$set": updates},
            return_document=True,
        )
        if not result:
            return None
        return SessionState(**result)


def get_session_service() -> SessionService:
    return SessionService()
