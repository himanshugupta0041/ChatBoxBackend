import json
import os
import re
from typing import Any

from google.oauth2 import service_account
from googleapiclient.discovery import build

from app.config import get_settings
from app.models.schemas import ContactData

SHEET_HEADERS = ["Row ID", "Name", "Phone", "Email", "Company", "Card Image URL", "Audio URL", "Created At"]


class GoogleSheetsService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self._service = None

    def _get_service(self):
        if self._service is not None:
            return self._service

        scopes = ["https://www.googleapis.com/auth/spreadsheets"]
        if self.settings.google_service_account_file and os.path.exists(self.settings.google_service_account_file):
            creds = service_account.Credentials.from_service_account_file(
                self.settings.google_service_account_file, scopes=scopes
            )
        elif self.settings.google_service_account_json:
            info = json.loads(self.settings.google_service_account_json)
            creds = service_account.Credentials.from_service_account_info(info, scopes=scopes)
        else:
            return None

        self._service = build("sheets", "v4", credentials=creds, cache_discovery=False)
        return self._service

    @property
    def enabled(self) -> bool:
        return True

    @property
    def is_simulation(self) -> bool:
        return not (bool(self.settings.google_sheets_spreadsheet_id) and self._get_service() is not None)

    def _get_csv_path(self) -> str:
        path = os.path.join(self.settings.upload_dir, "contacts_sheets_mock.csv")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            import csv
            with open(path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(SHEET_HEADERS)
        return path

    def _read_local_csv(self) -> list[dict[str, Any]]:
        import csv
        path = self._get_csv_path()
        contacts = []
        try:
            with open(path, "r", newline="", encoding="utf-8") as f:
                reader = csv.reader(f)
                next(reader, None)  # skip header
                for row in reader:
                    if not row:
                        continue
                    padded = row + [""] * (8 - len(row))
                    contacts.append(
                        {
                            "row_id": padded[0],
                            "name": padded[1],
                            "phone": padded[2],
                            "email": padded[3],
                            "company": padded[4],
                            "card_image_url": padded[5],
                            "audio_url": padded[6],
                            "created_at": padded[7],
                        }
                    )
        except Exception as e:
            import logging
            logging.getLogger("uvicorn.error").error(f"Error reading local CSV sheet mock: {e}")
        return contacts

    def _add_local_csv(
        self,
        contact: ContactData,
        card_image_url: str = "",
        audio_url: str = "",
        row_id: str | None = None,
    ) -> dict[str, Any]:
        import csv
        from datetime import datetime
        contacts = self._read_local_csv()
        new_row_num = len(contacts) + 2
        assigned_row_id = row_id or f"ROW-{new_row_num}"

        row = [
            assigned_row_id,
            contact.name,
            contact.phone,
            contact.email,
            contact.company,
            card_image_url,
            audio_url,
            datetime.utcnow().isoformat(),
        ]

        path = self._get_csv_path()
        with open(path, "a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(row)

        return {
            "row_id": assigned_row_id,
            "name": contact.name,
            "phone": contact.phone,
            "email": contact.email,
            "company": contact.company,
            "card_image_url": card_image_url,
            "audio_url": audio_url,
        }

    def _update_local_csv_audio(self, row_id: str, audio_url: str) -> dict[str, Any] | None:
        import csv
        path = self._get_csv_path()
        contacts = self._read_local_csv()
        updated_contact = None

        rows = [SHEET_HEADERS]
        for c in contacts:
            if c["row_id"] == row_id:
                c["audio_url"] = audio_url
                updated_contact = c
            rows.append([
                c["row_id"],
                c["name"],
                c["phone"],
                c["email"],
                c["company"],
                c["card_image_url"],
                c["audio_url"],
                c["created_at"],
            ])

        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerows(rows)

        return updated_contact

    def _normalize_phone(self, phone: str) -> str:
        return re.sub(r"\D", "", phone or "")

    def _normalize_email(self, email: str) -> str:
        return (email or "").strip().lower()

    def ensure_headers(self) -> None:
        if self.is_simulation:
            return
        service = self._get_service()
        if not service:
            return
        sheet_id = self.settings.google_sheets_spreadsheet_id
        result = service.spreadsheets().values().get(spreadsheetId=sheet_id, range="A1:H1").execute()
        values = result.get("values", [])
        if not values or values[0] != SHEET_HEADERS:
            service.spreadsheets().values().update(
                spreadsheetId=sheet_id,
                range="A1:H1",
                valueInputOption="RAW",
                body={"values": [SHEET_HEADERS]},
            ).execute()

    def get_all_contacts(self) -> list[dict[str, Any]]:
        if self.is_simulation:
            return self._read_local_csv()
        service = self._get_service()
        if not service:
            return []
        self.ensure_headers()
        sheet_id = self.settings.google_sheets_spreadsheet_id
        result = service.spreadsheets().values().get(spreadsheetId=sheet_id, range="A2:H").execute()
        rows = result.get("values", [])
        contacts = []
        for row in rows:
            padded = row + [""] * (8 - len(row))
            contacts.append(
                {
                    "row_id": padded[0],
                    "name": padded[1],
                    "phone": padded[2],
                    "email": padded[3],
                    "company": padded[4],
                    "card_image_url": padded[5],
                    "audio_url": padded[6],
                    "created_at": padded[7],
                }
            )
        return contacts

    def find_duplicate(self, contact: ContactData) -> dict[str, Any] | None:
        norm_phone = self._normalize_phone(contact.phone)
        norm_email = self._normalize_email(contact.email)
        norm_name = (contact.name or "").strip().lower()

        for existing in self.get_all_contacts():
            if norm_phone and self._normalize_phone(existing.get("phone", "")) == norm_phone:
                return existing
            if norm_email and self._normalize_email(existing.get("email", "")) == norm_email:
                return existing
            if norm_name and norm_name == (existing.get("name", "") or "").strip().lower():
                if norm_phone or norm_email:
                    continue
                return existing
        return None

    def add_contact(
        self,
        contact: ContactData,
        card_image_url: str = "",
        audio_url: str = "",
        row_id: str | None = None,
    ) -> dict[str, Any]:
        if self.is_simulation:
            return self._add_local_csv(contact, card_image_url, audio_url, row_id)
        service = self._get_service()
        if not service:
            raise RuntimeError("Google Sheets is not configured")

        self.ensure_headers()
        from datetime import datetime

        contacts = self.get_all_contacts()
        new_row_num = len(contacts) + 2
        assigned_row_id = row_id or f"ROW-{new_row_num}"

        row = [
            assigned_row_id,
            contact.name,
            contact.phone,
            contact.email,
            contact.company,
            card_image_url,
            audio_url,
            datetime.utcnow().isoformat(),
        ]

        service.spreadsheets().values().append(
            spreadsheetId=self.settings.google_sheets_spreadsheet_id,
            range="A:H",
            valueInputOption="RAW",
            insertDataOption="INSERT_ROWS",
            body={"values": [row]},
        ).execute()

        return {
            "row_id": assigned_row_id,
            "name": contact.name,
            "phone": contact.phone,
            "email": contact.email,
            "company": contact.company,
            "card_image_url": card_image_url,
            "audio_url": audio_url,
        }

    def update_audio_url(self, row_id: str, audio_url: str) -> dict[str, Any] | None:
        if self.is_simulation:
            return self._update_local_csv_audio(row_id, audio_url)
        service = self._get_service()
        if not service:
            raise RuntimeError("Google Sheets is not configured")

        contacts = self.get_all_contacts()
        for idx, contact in enumerate(contacts):
            if contact.get("row_id") == row_id:
                sheet_row = idx + 2
                service.spreadsheets().values().update(
                    spreadsheetId=self.settings.google_sheets_spreadsheet_id,
                    range=f"G{sheet_row}",
                    valueInputOption="RAW",
                    body={"values": [[audio_url]]},
                ).execute()
                contact["audio_url"] = audio_url
                return contact
        return None


_sheets_service: GoogleSheetsService | None = None


def get_sheets_service() -> GoogleSheetsService:
    global _sheets_service
    if _sheets_service is None:
        _sheets_service = GoogleSheetsService()
    return _sheets_service
