from dataclasses import dataclass, field
from pathlib import Path

import cv2
import imagehash
import numpy as np
from PIL import Image
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.models import Payment, RiskLevel
from app.ocr.extractor import OCRResult


@dataclass(frozen=True)
class FraudReport:
    confidence: float
    risk_level: RiskLevel
    reasons: list[str] = field(default_factory=list)
    image_hash: str | None = None
    metadata: dict = field(default_factory=dict)


async def analyze_payment_screenshot(
    session: AsyncSession,
    path: str | Path,
    expected_amount_paise: int,
    expected_upi_id: str,
    ocr_result: OCRResult,
) -> FraudReport:
    reasons: list[str] = []
    metadata: dict = {}
    score = 0.94
    image_hash = None

    image_path = Path(path)
    with Image.open(image_path) as img:
        image_hash = str(imagehash.phash(img))
        metadata["format"] = img.format
        metadata["size"] = img.size
        metadata["mode"] = img.mode
        metadata["has_exif"] = bool(img.getexif())
        if img.size[0] < 600 or img.size[1] < 800:
            reasons.append("low_resolution_or_cropped")
            score -= 0.18

    duplicate = await session.scalar(select(Payment).where(Payment.image_hash == image_hash))
    if duplicate:
        reasons.append("duplicate_screenshot_hash")
        score -= 0.35
    else:
        recent_hashes = (await session.scalars(select(Payment.image_hash).where(Payment.image_hash.is_not(None)).order_by(Payment.created_at.desc()).limit(250))).all()
        current_hash = imagehash.hex_to_hash(image_hash)
        for stored_hash in recent_hashes:
            try:
                if current_hash - imagehash.hex_to_hash(stored_hash) <= 4:
                    reasons.append("near_duplicate_screenshot_cluster")
                    score -= 0.22
                    break
            except Exception:
                continue

    if ocr_result.amount_paise is None:
        reasons.append("amount_not_detected")
        score -= 0.25
    elif abs(ocr_result.amount_paise - expected_amount_paise) > 100:
        reasons.append("amount_mismatch")
        score -= 0.32

    if not ocr_result.upi_id:
        reasons.append("upi_id_not_detected")
        score -= 0.14
    elif expected_upi_id.lower() not in ocr_result.upi_id.lower():
        reasons.append("upi_id_mismatch")
        score -= 0.22

    if not ocr_result.reference_id:
        reasons.append("reference_id_missing")
        score -= 0.16
    else:
        reused_reference = await session.scalar(select(Payment.id).where(Payment.reference_id == ocr_result.reference_id).limit(1))
        if reused_reference:
            reasons.append("reused_transaction_reference")
            score -= 0.38

    ocr_quality = min(1.0, len((ocr_result.text or "").strip()) / 160)
    metadata["ocr_quality"] = round(ocr_quality, 3)
    if ocr_quality < 0.35:
        reasons.append("low_ocr_confidence")
        score -= 0.18
    if not ocr_result.date_text or not ocr_result.time_text:
        reasons.append("missing_or_suspicious_timestamp")
        score -= 0.12

    image = cv2.imread(str(image_path))
    if image is not None:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        laplacian_var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        edges = cv2.Canny(gray, 80, 160)
        edge_density = float(np.count_nonzero(edges) / edges.size)
        metadata["laplacian_var"] = round(laplacian_var, 2)
        metadata["edge_density"] = round(edge_density, 5)
        if laplacian_var < 35:
            reasons.append("blurred_or_compressed")
            score -= 0.1
        if edge_density > 0.21:
            reasons.append("possible_overlay_or_heavy_editing")
            score -= 0.14
        if edge_density < 0.015:
            reasons.append("possible_blank_or_fake_receipt")
            score -= 0.2

    confidence = max(0.0, min(0.99, score))
    if confidence >= 0.82 and len(reasons) <= 1:
        risk_level = RiskLevel.LOW
    elif confidence >= 0.62:
        risk_level = RiskLevel.MEDIUM
    elif confidence >= 0.42:
        risk_level = RiskLevel.HIGH
    else:
        risk_level = RiskLevel.HIGH

    return FraudReport(confidence=confidence, risk_level=risk_level, reasons=reasons, image_hash=image_hash, metadata=metadata)
