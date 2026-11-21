# Backend (FastAPI)

## Install

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # optional: change thresholds, limits, etc.
```

## Run

```bash
uvicorn main:app --reload
```

API at http://localhost:8000, interactive docs at http://localhost:8000/docs.

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/api/analyze` | Upload an image (`file` field, JPG/JPEG/PNG, max 10 MB) |
| GET | `/api/results/{id}/image` | Annotated image of a result |

```bash
curl -F "file=@car.jpg" http://localhost:8000/api/analyze
```

Errors look like `{"error": {"code": "file_too_large", "message": "..."}}`
(codes: `invalid_file_type` 415, `file_too_large` 413, `unreadable_image` 400, `not_found` 404).

## Notes

- Images are stored in a temporary folder and deleted automatically after 10 minutes.
- Results are currently sample data from `services/ai_service.py`. The AI team swaps
  `run_inference()` there for a call to `AI/ai_inference.py`.

## Test

```bash
pytest
```
