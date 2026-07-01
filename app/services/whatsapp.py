import httpx

from app.config import get_settings
from app.models.schemas import ContactData


class WhatsAppService:
    def __init__(self) -> None:
        self.settings = get_settings()

    @property
    def enabled(self) -> bool:
        return bool(
            self.settings.whatsapp_api_token
            and self.settings.whatsapp_phone_number_id
            and self.settings.whatsapp_notify_to
        )

    async def send_new_contact_alert(self, contact: ContactData, row_id: str) -> bool:
        if not self.enabled:
            return False

        message = (
            f"New visiting card logged!\n"
            f"Name: {contact.name or 'N/A'}\n"
            f"Phone: {contact.phone or 'N/A'}\n"
            f"Email: {contact.email or 'N/A'}\n"
            f"Company: {contact.company or 'N/A'}\n"
            f"Row ID: {row_id}"
        )

        # Print/log the alert to the terminal for debugging / demonstration
        print("\n" + "="*50)
        print(" [WHATSAPP ALERT SIMULATION]")
        print(f" To: {self.settings.whatsapp_notify_to}")
        print(f" Message:\n{message}")
        print("="*50 + "\n")

        if self.settings.whatsapp_api_token.startswith("mock"):
            return True

        url = f"https://graph.facebook.com/v21.0/{self.settings.whatsapp_phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.settings.whatsapp_api_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "to": self.settings.whatsapp_notify_to,
            "type": "text",
            "text": {"body": message},
        }

        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(url, headers=headers, json=payload)
                return response.status_code in (200, 201)
        except Exception as exc:
            print(f"Error sending WhatsApp notification: {exc}")
            return False


_whatsapp_service: WhatsAppService | None = None


def get_whatsapp_service() -> WhatsAppService:
    global _whatsapp_service
    if _whatsapp_service is None:
        _whatsapp_service = WhatsAppService()
    return _whatsapp_service
