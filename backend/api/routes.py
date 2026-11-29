# API routes: HTTP endpoint definitions (e.g. image upload and analysis).
import io
import os
import tempfile
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv
from fastapi import APIRouter, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps, UnidentifiedImageError

from schemas.analysis import AnalysisResponse
from services import ai_service

load_dotenv()

MAX_UPLOAD_MB = float(os.getenv("MAX_UPLOAD_MB", "10"))
FILE_TTL_MINUTES = float(os.getenv("FILE_TTL_MINUTES", "10"))
ALLOWED_TYPES = {"image/jpeg", "image/png"}
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png"}

# Privacy: images live only in a temporary folder and are deleted after FILE_TTL_MINUTES.
STORAGE_DIR = Path(os.getenv("STORAGE_DIR") or Path(tempfile.gettempdir()) / "car_damage_ai")
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

router = APIRouter()


class ApiError(Exception):
    """An error returned to the client as {"error": {"code": ..., "message": ...}}."""

    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message


def cleanup_expired_files() -> int:
    """Delete stored images older than FILE_TTL_MINUTES. Returns how many were deleted."""
    cutoff = time.time() - FILE_TTL_MINUTES * 60
    deleted = 0
    for path in STORAGE_DIR.iterdir():
        if path.is_file() and path.stat().st_mtime < cutoff:
            path.unlink(missing_ok=True)
            deleted += 1
    return deleted


async def read_and_validate(file: UploadFile) -> tuple[bytes, Image.Image, str]:
    """Check type, size and readability. Returns (raw bytes, image, file extension)."""
    extension = Path(file.filename or "").suffix.lower()
    if file.content_type not in ALLOWED_TYPES or extension not in ALLOWED_EXTENSIONS:
        raise ApiError(415, "invalid_file_type", "Only JPG, JPEG and PNG images are accepted.")

    max_bytes = int(MAX_UPLOAD_MB * 1024 * 1024)
    data = await file.read(max_bytes + 1)  # read one byte extra to detect oversize files
    if len(data) > max_bytes:
        raise ApiError(413, "file_too_large", f"The image must be {MAX_UPLOAD_MB:g} MB or smaller.")

    try:
        Image.open(io.BytesIO(data)).verify()              # detects corrupt files
        image = Image.open(io.BytesIO(data))               # verify() closes it, so reopen
        image = ImageOps.exif_transpose(image).convert("RGB")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ApiError(400, "unreadable_image", "The file could not be read as an image.")
    return data, image, extension


@router.get("/health")
def health():
    return {"status": "ok"}


@router.post("/api/analyze", response_model=AnalysisResponse)
async def analyze(file: UploadFile):
    start = time.perf_counter()
    data, image, extension = await read_and_validate(file)

    damages, warnings, annotated, costs = ai_service.analyze_image(image)
    total_min, total_max = ai_service.cost_totals(costs)

    result_id = str(uuid.uuid4())
    (STORAGE_DIR / f"{result_id}_original{extension}").write_bytes(data)
    annotated.save(STORAGE_DIR / f"{result_id}_annotated.jpg", quality=90)

    return AnalysisResponse(
        id=result_id,
        status="completed",
        image_url=f"/api/results/{result_id}/image",
        processing_ms=int((time.perf_counter() - start) * 1000),
        warnings=warnings,
        damages=damages,
        costs=costs,
        total_min_sar=total_min,
        total_max_sar=total_max,
    )


@router.get("/api/results/{result_id}/image")
def get_result_image(result_id: str):
    try:
        result_id = str(uuid.UUID(result_id))  # rejects anything that is not a UUID (no path tricks)
    except ValueError:
        raise ApiError(404, "not_found", "Result not found.")

    path = STORAGE_DIR / f"{result_id}_annotated.jpg"
    if not path.exists():
        raise ApiError(404, "not_found", "Result not found or already deleted (images are kept 10 minutes).")
    return FileResponse(path, media_type="image/jpeg")
