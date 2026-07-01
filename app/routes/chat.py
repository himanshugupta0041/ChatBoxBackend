import uuid
from datetime import datetime

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.agent.graph import run_agent
from app.models.schemas import (
    AgentResponse,
    ChatMessage,
    ChatRequest,
    ContactData,
    CreateSessionRequest,
    SessionState,
    SessionSummary,
)
from app.services.sessions import get_session_service
from app.services.storage import file_to_public_url, save_upload

router = APIRouter(prefix="/chat", tags=["chat"])
sessions = get_session_service()


@router.post("/sessions", response_model=SessionState)
async def create_session(body: CreateSessionRequest):
    return await sessions.create_session(body.title)


@router.get("/sessions", response_model=list[SessionSummary])
async def list_sessions():
    return await sessions.list_sessions()


@router.get("/sessions/{session_id}", response_model=SessionState)
async def get_session(session_id: str):
    session = await sessions.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    return session


@router.delete("/sessions/{session_id}")
async def delete_session(session_id: str):
    deleted = await sessions.delete_session(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"ok": True}


@router.post("/message", response_model=AgentResponse)
async def send_message(body: ChatRequest):
    session = await sessions.get_session(body.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    if body.message.strip():
        await sessions.add_message(
            body.session_id,
            ChatMessage(
                id=str(uuid.uuid4()),
                role="user",
                content=body.message,
                attachment_type="none",
            ),
        )

    result = await run_agent(
        session_id=body.session_id,
        user_text=body.message,
        card_image_url=session.pending_card_image_url,
        sheet_row_id=session.sheet_row_id,
        extracted_contact=session.pending_contact.model_dump() if session.pending_contact else None,
    )

    await sessions.add_message(
        body.session_id,
        ChatMessage(
            id=str(uuid.uuid4()),
            role="assistant",
            content=result.get("reply", ""),
            metadata={
                "is_duplicate": result.get("is_duplicate", False),
                "sheet_row_id": result.get("sheet_row_id"),
            },
        ),
    )

    contact = None
    if result.get("extracted_contact"):
        contact = ContactData(**result["extracted_contact"])

    return AgentResponse(
        session_id=body.session_id,
        reply=result.get("reply", ""),
        contact=contact,
        is_duplicate=result.get("is_duplicate", False),
        sheet_row_id=result.get("sheet_row_id"),
        audio_url=result.get("audio_url"),
    )


@router.post("/upload/card", response_model=AgentResponse)
async def upload_card(
    session_id: str = Form(...),
    file: UploadFile = File(...),
):
    session = await sessions.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    saved_path = await save_upload(file, "cards")
    public_url = file_to_public_url(saved_path)

    await sessions.add_message(
        session_id,
        ChatMessage(
            id=str(uuid.uuid4()),
            role="user",
            content="Uploaded visiting card",
            attachment_type="image",
            attachment_url=public_url,
        ),
    )

    result = await run_agent(
        session_id=session_id,
        image_path=saved_path,
        sheet_row_id=session.sheet_row_id,
    )

    contact = ContactData(**result["extracted_contact"]) if result.get("extracted_contact") else None
    title = contact.name if contact and contact.name else session.title

    await sessions.update_session_context(
        session_id,
        pending_card_image_url=result.get("card_image_url") or public_url,
        pending_contact=contact,
        sheet_row_id=result.get("sheet_row_id"),
        title=title if title != "New Chat" else None,
    )

    await sessions.add_message(
        session_id,
        ChatMessage(
            id=str(uuid.uuid4()),
            role="assistant",
            content=result.get("reply", ""),
            metadata={
                "is_duplicate": result.get("is_duplicate", False),
                "sheet_row_id": result.get("sheet_row_id"),
                "contact": result.get("extracted_contact"),
            },
        ),
    )

    return AgentResponse(
        session_id=session_id,
        reply=result.get("reply", ""),
        contact=contact,
        is_duplicate=result.get("is_duplicate", False),
        sheet_row_id=result.get("sheet_row_id"),
    )


@router.post("/upload/audio", response_model=AgentResponse)
async def upload_audio(
    session_id: str = Form(...),
    file: UploadFile = File(...),
):
    session = await sessions.get_session(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    saved_path = await save_upload(file, "audio")
    public_url = file_to_public_url(saved_path)

    await sessions.add_message(
        session_id,
        ChatMessage(
            id=str(uuid.uuid4()),
            role="user",
            content="Uploaded voice note",
            attachment_type="audio",
            attachment_url=public_url,
        ),
    )

    result = await run_agent(
        session_id=session_id,
        audio_path=saved_path,
        sheet_row_id=session.sheet_row_id,
        card_image_url=session.pending_card_image_url,
        extracted_contact=session.pending_contact.model_dump() if session.pending_contact else None,
    )

    await sessions.add_message(
        session_id,
        ChatMessage(
            id=str(uuid.uuid4()),
            role="assistant",
            content=result.get("reply", ""),
            metadata={"audio_url": result.get("audio_url"), "sheet_row_id": result.get("sheet_row_id")},
        ),
    )

    return AgentResponse(
        session_id=session_id,
        reply=result.get("reply", ""),
        contact=session.pending_contact,
        is_duplicate=result.get("is_duplicate", False),
        sheet_row_id=result.get("sheet_row_id"),
        audio_url=result.get("audio_url"),
    )
