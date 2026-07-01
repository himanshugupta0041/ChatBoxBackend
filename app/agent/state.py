from typing import Annotated, Literal, TypedDict

from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    messages: Annotated[list, add_messages]
    session_id: str
    user_text: str
    image_path: str | None
    audio_path: str | None
    card_image_url: str | None
    extracted_contact: dict | None
    sheet_row_id: str | None
    is_duplicate: bool
    duplicate_info: dict | None
    audio_url: str | None
    reply: str
    action: Literal["idle", "process_card", "process_audio", "chat"]
