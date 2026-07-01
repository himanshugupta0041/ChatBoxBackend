from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langgraph.graph import END, StateGraph

from app.agent.state import AgentState
from app.models.schemas import ContactData
from app.services.extraction import get_extraction_service
from app.services.sheets import get_sheets_service
from app.services.storage import file_to_public_url
from app.services.whatsapp import get_whatsapp_service


def route_input(state: AgentState) -> AgentState:
    if state.get("image_path"):
        return {**state, "action": "process_card"}
    if state.get("audio_path") and state.get("sheet_row_id"):
        return {**state, "action": "process_audio"}
    if state.get("audio_path") and not state.get("sheet_row_id"):
        return {
            **state,
            "action": "chat",
            "reply": (
                "Please upload a visiting card first before sending a voice note. "
                "I need an active contact entry to attach your audio."
            ),
        }
    return {**state, "action": "chat"}


async def process_card_node(state: AgentState) -> AgentState:
    extraction = get_extraction_service()
    sheets = get_sheets_service()
    whatsapp = get_whatsapp_service()

    image_path = state["image_path"]
    card_url = file_to_public_url(image_path) if image_path else None
    contact = extraction.extract_from_image(image_path or "")

    reply_parts = [
        f"I extracted the following from your visiting card:\n"
        f"- Name: {contact.name or 'N/A'}\n"
        f"- Phone: {contact.phone or 'N/A'}\n"
        f"- Email: {contact.email or 'N/A'}\n"
        f"- Company: {contact.company or 'N/A'}"
    ]

    is_duplicate = False
    duplicate_info = None
    sheet_row_id = state.get("sheet_row_id")
    audio_url = None

    if sheets.enabled:
        duplicate = sheets.find_duplicate(contact)
        if duplicate:
            is_duplicate = True
            duplicate_info = duplicate
            sheet_row_id = duplicate.get("row_id")
            reply_parts.append(
                "\nThis contact already exists in Google Sheets. "
                f"Matched Row ID: {sheet_row_id}. No new row was added."
            )
        else:
            try:
                saved = sheets.add_contact(contact, card_image_url=card_url or "")
                sheet_row_id = saved["row_id"]
                reply_parts.append(f"\nContact saved to Google Sheets (Row ID: {sheet_row_id}).")
                if await whatsapp.send_new_contact_alert(contact, sheet_row_id or ""):
                    reply_parts.append("\nWhatsApp notification sent for this new contact.")
                elif whatsapp.enabled:
                    reply_parts.append("\nWhatsApp notification could not be delivered.")
            except Exception as exc:
                reply_parts.append(f"\nCould not save to Google Sheets: {exc}")
    else:
        sheet_row_id = sheet_row_id or f"LOCAL-{state['session_id'][:8]}"
        reply_parts.append(
            "\nGoogle Sheets is not configured. Contact stored in session only (demo mode)."
        )
        if whatsapp.enabled:
            try:
                if await whatsapp.send_new_contact_alert(contact, sheet_row_id or ""):
                    reply_parts.append("\nWhatsApp notification sent for this new contact.")
                else:
                    reply_parts.append("\nWhatsApp notification could not be delivered.")
            except Exception as exc:
                reply_parts.append(f"\nCould not send WhatsApp notification: {exc}")


    reply = "".join(reply_parts)
    return {
        **state,
        "card_image_url": card_url,
        "extracted_contact": contact.model_dump(),
        "sheet_row_id": sheet_row_id,
        "is_duplicate": is_duplicate,
        "duplicate_info": duplicate_info,
        "reply": reply,
        "messages": state.get("messages", []) + [AIMessage(content=reply)],
    }


async def process_audio_node(state: AgentState) -> AgentState:
    sheets = get_sheets_service()
    audio_path = state["audio_path"]
    audio_url = file_to_public_url(audio_path or "")
    sheet_row_id = state.get("sheet_row_id")

    reply_parts = [f"Voice note received and processed. Audio URL: {audio_url}"]

    if sheets.enabled and sheet_row_id:
        updated = sheets.update_audio_url(sheet_row_id, audio_url)
        if updated:
            reply_parts.append(f"\nGoogle Sheets row {sheet_row_id} updated with audio URL.")
        else:
            reply_parts.append(f"\nCould not find row {sheet_row_id} in Google Sheets.")
    elif sheet_row_id:
        reply_parts.append(f"\nAudio linked to session contact (Row ID: {sheet_row_id}).")
    else:
        reply_parts.append("\nNo contact row found to attach this audio.")

    reply = "".join(reply_parts)
    return {
        **state,
        "audio_url": audio_url,
        "reply": reply,
        "messages": state.get("messages", []) + [AIMessage(content=reply)],
    }


async def chat_node(state: AgentState) -> AgentState:
    user_text = (state.get("user_text") or "").strip()
    contact = state.get("extracted_contact") or {}
    sheet_row_id = state.get("sheet_row_id")

    if not user_text:
        reply = state.get("reply") or "How can I help you? Upload a visiting card to get started."
    elif state.get("is_duplicate"):
        dup = state.get("duplicate_info") or {}
        reply = (
            f"This contact appears to be a duplicate of an existing entry "
            f"({dup.get('name', 'unknown')}, Row ID: {dup.get('row_id', 'N/A')}). "
            "You can still attach a voice note to update the existing record."
        )
    elif contact:
        reply = (
            f"Current contact in this session: {contact.get('name', 'N/A')} "
            f"({contact.get('company', 'N/A')}). Row ID: {sheet_row_id or 'pending'}. "
            "Send a voice note to attach audio, or upload another card."
        )
    else:
        reply = (
            "Welcome! Upload a visiting card image and I'll extract contact details, "
            "check for duplicates in Google Sheets, and log unique contacts."
        )

    if user_text and not state.get("reply"):
        reply = f"You said: {user_text}\n\n{reply}"

    return {
        **state,
        "reply": reply,
        "messages": state.get("messages", []) + [AIMessage(content=reply)],
    }


def pick_next(state: AgentState) -> str:
    action = state.get("action", "chat")
    if action == "process_card":
        return "process_card"
    if action == "process_audio":
        return "process_audio"
    return "chat"


def build_agent_graph():
    graph = StateGraph(AgentState)

    graph.add_node("route", route_input)
    graph.add_node("process_card", process_card_node)
    graph.add_node("process_audio", process_audio_node)
    graph.add_node("chat", chat_node)

    graph.set_entry_point("route")
    graph.add_conditional_edges("route", pick_next, {
        "process_card": "process_card",
        "process_audio": "process_audio",
        "chat": "chat",
    })
    graph.add_edge("process_card", END)
    graph.add_edge("process_audio", END)
    graph.add_edge("chat", END)

    return graph.compile()


_agent = None


def get_agent():
    global _agent
    if _agent is None:
        _agent = build_agent_graph()
    return _agent


async def run_agent(
    session_id: str,
    user_text: str = "",
    image_path: str | None = None,
    audio_path: str | None = None,
    card_image_url: str | None = None,
    sheet_row_id: str | None = None,
    extracted_contact: dict | None = None,
    history: list | None = None,
) -> dict[str, Any]:
    agent = get_agent()
    initial_state: AgentState = {
        "messages": history or [],
        "session_id": session_id,
        "user_text": user_text,
        "image_path": image_path,
        "audio_path": audio_path,
        "card_image_url": card_image_url,
        "extracted_contact": extracted_contact,
        "sheet_row_id": sheet_row_id,
        "is_duplicate": False,
        "duplicate_info": None,
        "audio_url": None,
        "reply": "",
        "action": "idle",
    }

    if user_text:
        initial_state["messages"] = initial_state["messages"] + [HumanMessage(content=user_text)]

    result = await agent.ainvoke(initial_state)
    return result
