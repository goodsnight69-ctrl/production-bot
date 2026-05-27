import re
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image


@dataclass(frozen=True)
class OCRResult:
    text: str
    amount_paise: int | None
    upi_id: str | None
    reference_id: str | None
    date_text: str | None
    time_text: str | None


def _parse_amount(text: str) -> int | None:
    matches = re.findall(r"(?:₹|rs\.?|inr)?\s*([0-9]{1,7}(?:[,][0-9]{3})*(?:\.[0-9]{1,2})?)", text, flags=re.I)
    amounts = []
    for raw in matches:
        try:
            value = float(raw.replace(",", ""))
        except ValueError:
            continue
        if value >= 1:
            amounts.append(int(round(value * 100)))
    return max(amounts) if amounts else None


def _parse_upi(text: str) -> str | None:
    match = re.search(r"[\w.\-]{2,}@[a-zA-Z]{2,}", text)
    return match.group(0).lower() if match else None


def _parse_reference(text: str) -> str | None:
    patterns = [
        r"(?:utr|upi ref(?:erence)?|transaction id|ref(?:erence)? no\.?)\s*[:#-]?\s*([A-Z0-9]{8,24})",
        r"\b([0-9]{12,18})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return match.group(1).upper()
    return None


def _parse_date_time(text: str) -> tuple[str | None, str | None]:
    date_match = re.search(r"\b([0-3]?\d[-/ ][01]?\d[-/ ](?:20)?\d{2})\b", text)
    time_match = re.search(r"\b([0-2]?\d:[0-5]\d(?:\s?[AP]M)?)\b", text, flags=re.I)
    return (date_match.group(1) if date_match else None, time_match.group(1) if time_match else None)


def preprocess_image(path: str | Path) -> np.ndarray:
    image = cv2.imread(str(path))
    if image is None:
        raise ValueError("Unable to read screenshot")
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    denoised = cv2.fastNlMeansDenoising(gray, h=10)
    return cv2.threshold(denoised, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]


def extract_payment_text(path: str | Path) -> OCRResult:
    processed = preprocess_image(path)
    text = ""

    try:
        import pytesseract

        text = pytesseract.image_to_string(processed, config="--psm 6")
    except Exception:
        text = ""

    if len(text.strip()) < 20:
        try:
            import easyocr

            reader = easyocr.Reader(["en"], gpu=False)
            parts = reader.readtext(np.array(Image.open(path)), detail=0, paragraph=True)
            text = "\n".join(parts)
        except Exception:
            pass

    normalized = re.sub(r"[ \t]+", " ", text or "").strip()
    date_text, time_text = _parse_date_time(normalized)
    return OCRResult(
        text=normalized,
        amount_paise=_parse_amount(normalized),
        upi_id=_parse_upi(normalized),
        reference_id=_parse_reference(normalized),
        date_text=date_text,
        time_text=time_text,
    )

