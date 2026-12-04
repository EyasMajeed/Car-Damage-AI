# Backend (FastAPI)

REST API for the car damage analysis capstone. It receives a car photo, runs damage
detection, and returns the damages found plus an annotated image.

> **Status:** connected to the real damage and car parts models (`AI/ai_inference.py`)
> and to the cost module (`cost/`). Each response also includes `costs`,
> `total_min_sar` and `total_max_sar`.

## Requirements

- Python 3.10 or newer (developed on 3.13)

## Install

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional: only needed to change the defaults
```

## Run

```bash
uvicorn main:app --reload
```

- API: http://localhost:8000
- Interactive docs (try the endpoints in the browser): http://localhost:8000/docs
- To use another port: `uvicorn main:app --reload --port 8001`

Always start it from inside the `backend/` folder.

## Project structure

```
backend/
├── main.py                 App setup: CORS, error handler, cleanup task
├── api/routes.py           The endpoints, upload validation, temp file storage
├── services/ai_service.py  AI bridge + confidence rule + annotated image
├── schemas/analysis.py     Response models (damage types and part names)
├── tests/test_api.py       pytest tests
├── requirements.txt
└── .env.example            Configuration template
```

## Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Health check, returns `{"status": "ok"}` |
| POST | `/api/analyze` | Upload an image, get the analysis |
| GET | `/api/results/{id}/image` | Download the annotated image of a result |

### `POST /api/analyze`

Send a `multipart/form-data` request with one field named `file`
(JPG, JPEG or PNG, max 10 MB).

```bash
curl -F "file=@car.jpg" http://localhost:8000/api/analyze
```

Example response:

```json
{
  "id": "6f1c2d0e-3b1a-4c55-9d7e-0a1b2c3d4e5f",
  "status": "completed",
  "image_url": "/api/results/6f1c2d0e-3b1a-4c55-9d7e-0a1b2c3d4e5f/image",
  "processing_ms": 42,
  "warnings": [],
  "damages": [
    {
      "type": "dent",
      "part": "rear_bumper",
      "confidence": 0.87,
      "area_percent": 4.2,
      "needs_inspection": false
    }
  ]
}
```

| Field | Meaning |
|---|---|
| `status` | Always `"completed"` on success |
| `image_url` | Path to download the annotated image (prefix it with the API address) |
| `processing_ms` | Time the request took, in milliseconds |
| `warnings` | Messages for the user, e.g. when no damage was detected |
| `damages[].confidence` | Model confidence, 0 to 1 |
| `damages[].area_percent` | Share of the image covered by the damage, 0 to 100 |
| `damages[].needs_inspection` | `true` when confidence is low, so a person should check |

**Damage types:** `dent`, `scratch`, `crack`, `glass_shatter`, `lamp_broken`, `tire_flat`

**Parts:** `rear_bumper`, `rear_door`, `rear_windshield`, `taillight`, `front_bumper`,
`front_door`, `windshield`, `headlight`, `hood`, `mirror`, `tailgate`, `trunk`, `wheel`, `unknown`

### `GET /api/results/{id}/image`

Returns the annotated image (JPEG) for a result id. Boxes are red, or orange when
`needs_inspection` is true.

## Confidence rule

| Confidence | What happens |
|---|---|
| below 0.25 | Detection is dropped |
| 0.25 to below 0.40 | Kept, `needs_inspection = true` |
| 0.40 and above | Kept, `needs_inspection = false` |

If nothing is left after filtering, `damages` is empty and `warnings` asks the user
for a clearer photo.

## Errors

All errors use the same JSON shape:

```json
{"error": {"code": "file_too_large", "message": "The image must be 10 MB or smaller."}}
```

| HTTP | `code` | Cause |
|---|---|---|
| 415 | `invalid_file_type` | Not a JPG, JPEG or PNG |
| 413 | `file_too_large` | File is over the size limit |
| 400 | `unreadable_image` | File is corrupt or not really an image |
| 404 | `not_found` | Unknown id, or the image was already deleted |

A request with no `file` field returns FastAPI's standard 422 validation error.

## Configuration (`.env`)

All values are optional. Defaults are shown.

| Variable | Default | Description |
|---|---|---|
| `CONFIDENCE_DROP_BELOW` | `0.25` | Detections under this are discarded |
| `CONFIDENCE_INSPECT_BELOW` | `0.40` | Detections under this are flagged `needs_inspection` |
| `MAX_UPLOAD_MB` | `10` | Maximum upload size |
| `FILE_TTL_MINUTES` | `10` | How long images are kept before deletion |
| `CORS_ORIGIN` | `http://localhost:5173` | Allowed frontend origin (React dev server) |
| `STORAGE_DIR` | system temp folder + `car_damage_ai` | Where images are stored temporarily |

Restart the server after changing `.env`.

## Privacy

Uploaded and annotated images are stored only in a temporary folder, never in a
database or the repo. A background task deletes every file older than 10 minutes
(checked every minute). After that, `/api/results/{id}/image` returns 404.

## How the AI and cost are connected

`services/ai_service.py` calls `run_inference(image)` from `AI/ai_inference.py`,
which runs both models and matches each damage to the parts it overlaps. The
service then applies the confidence rule, draws the annotated image, and prices
each damaged part once with `estimate()` from `cost/cost.py`, using the damaged
share of the part (`unique_affected_percent`).

## Tests

```bash
pytest
```

The tests cover the three endpoints, upload validation (type, size, unreadable
image), the confidence rule, the "no damage" warning and the 10-minute deletion.
They use a temporary folder, so they never touch real stored images.

## Troubleshooting

- **`ModuleNotFoundError: No module named 'api'`**: run the command from inside `backend/`.
- **CORS error in the browser**: the frontend must run at `http://localhost:5173`, or set `CORS_ORIGIN` to its address.
- **`Form data requires "python-multipart"`**: run `pip install -r requirements.txt` again.
