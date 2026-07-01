import base64
import json
import re
from pathlib import Path
import httpx

from openai import OpenAI

from app.config import get_settings
from app.models.schemas import ContactData


class ExtractionService:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.client = OpenAI(api_key=self.settings.openai_api_key) if self.settings.openai_api_key else None

    def _mock_extract(self, image_path: str) -> ContactData:
        filename = Path(image_path).stem.lower()
        return ContactData(
            name="John Doe" if "john" not in filename else filename.replace("_", " ").title(),
            phone="+1-555-0100",
            email="john.doe@example.com",
            company="Acme Corp",
        )

    def _parse_json_response(self, text: str) -> ContactData:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return ContactData()
        data = json.loads(match.group())
        return ContactData(
            name=str(data.get("name", "") or ""),
            phone=str(data.get("phone", "") or data.get("phone_number", "") or ""),
            email=str(data.get("email", "") or data.get("email_address", "") or ""),
            company=str(data.get("company", "") or data.get("organization", "") or ""),
        )

    def _ocr_extract(self, image_path: str) -> ContactData | None:
        try:
            url = "https://api.ocr.space/parse/image"
            with open(image_path, "rb") as f:
                files = {"file": f}
                payload = {"apikey": "helloworld", "language": "eng"}
                r = httpx.post(url, files=files, data=payload, timeout=30)
                if r.status_code == 200:
                    res = r.json()
                    if "ParsedResults" in res and res["ParsedResults"]:
                        text = res["ParsedResults"][0].get("ParsedText", "")
                        if text.strip():
                            return self._parse_ocr_text(text)
        except Exception as e:
            import logging
            logging.getLogger("uvicorn.error").warning(f"Free OCR service failed: {e}")
        return None

    def _parse_ocr_text(self, text: str) -> ContactData:
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        email = ""
        phone = ""
        company = ""
        name = ""

        # 1. Extract email
        email_match = re.search(r"[\w\.-]+@[\w\.-]+\.\w+", text)
        if email_match:
            email = email_match.group(0)

        # 2. Extract phone
        phone_match = re.search(r"(?:Phone|Tel|Mobile|Ph|Cell|P)?\s*:?\s*(\+?\d[\d\s\(\)-]{8,}\d)", text, re.IGNORECASE)
        if phone_match:
            phone = phone_match.group(1).strip()
        else:
            for line in lines:
                if re.search(r"\+?\d[\d\s\(\)-]{8,}\d", line):
                    cleaned = re.sub(r"[^\d\+\(\)\s-]", "", line).strip()
                    if len([c for c in cleaned if c.isdigit()]) >= 9:
                        phone = cleaned
                        break

        # 3. Extract company
        company_match = re.search(r"Company\s*:\s*(.+)", text, re.IGNORECASE)
        if company_match:
            company = company_match.group(1).strip()
        else:
            if email:
                domain = email.split("@")[1].split(".")[0].lower()
                for line in lines[:3]:
                    if domain in line.lower():
                        company = line
                        break
                if not company:
                    company = domain.title()

        # 4. Extract name
        title_keywords = ["architect", "manager", "engineer", "director", "developer", "lead", "senior", "president", "vp", "executive"]
        name_candidates = []
        for line in lines[:3]:
            if company and line.lower() == company.lower():
                continue
            if "@" in line:
                continue
            if re.search(r"\+?\d[\d\s\(\)-]{8,}\d", line):
                continue
            if any(kw in line.lower() for kw in title_keywords):
                continue
            name_candidates.append(line)

        if name_candidates:
            name = name_candidates[0]
        else:
            name = lines[0] if lines else ""

        return ContactData(
            name=name,
            phone=phone,
            email=email,
            company=company
        )

    def extract_from_image(self, image_path: str) -> ContactData:
        if not self.client:
            ocr_res = self._ocr_extract(image_path)
            if ocr_res:
                return ocr_res
            return self._mock_extract(image_path)

        with open(image_path, "rb") as f:
            image_data = base64.b64encode(f.read()).decode("utf-8")

        ext = Path(image_path).suffix.lower().lstrip(".")
        mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext or 'png'}"

        response = self.client.chat.completions.create(
            model=self.settings.openai_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Extract contact details from visiting/business cards. "
                        "Return ONLY valid JSON with keys: name, phone, email, company. "
                        "Use empty strings for missing fields."
                    ),
                },
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Extract structured contact data from this visiting card."},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{image_data}"}},
                    ],
                },
            ],
            max_tokens=300,
        )

        content = response.choices[0].message.content or "{}"
        return self._parse_json_response(content)


_extraction_service: ExtractionService | None = None


def get_extraction_service() -> ExtractionService:
    global _extraction_service
    if _extraction_service is None:
        _extraction_service = ExtractionService()
    return _extraction_service
