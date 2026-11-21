# Car-Damage-AI

A capstone project that detects car damage and affected car parts from uploaded photos, using an AI model served through a FastAPI backend and a React frontend.

## How it works

```
Browser (React, :5173)  ──photo──▶  FastAPI backend (:8000)  ──▶  AI inference (damage + parts models)
                        ◀─ JSON + annotated image ─┘
```

1. The user uploads a JPG or PNG photo (max 10 MB) in the frontend.
2. The backend validates it and sends it to the AI module.
3. The backend returns the damages found (type, car part, confidence, area) and an annotated image.

## Status

| Part | State |
|---|---|
| Data engineering | Done: cleaned YOLO datasets, splits and a real-world test set (see `data_engineering/README.md`) |
| Backend | API working; returns **sample results** until the AI module is connected |
| AI | Placeholder: models and inference code to be added |
| Frontend | Placeholder: pages and API client to be added |

## Folder Structure

```
Car-Damage-AI/
├── frontend/                  # React + Vite + Tailwind
│   └── src/
│       ├── pages/
│       │   ├── Home.jsx
│       │   ├── Upload.jsx
│       │   └── Results.jsx
│       ├── services/
│       │   └── api.js
│       ├── App.jsx
│       ├── main.jsx
│       └── index.css
├── backend/                   # FastAPI
│   ├── main.py
│   ├── api/
│   │   └── routes.py
│   ├── services/
│   │   └── ai_service.py
│   ├── schemas/
│   │   └── analysis.py
│   ├── tests/
│   │   └── test_api.py
│   ├── requirements.txt
│   ├── .env.example
│   └── README.md
├── AI/                        # Models and inference
│   ├── ai_inference.py
│   ├── models/
│   │   ├── damage/
│   │   └── car_parts/
│   └── requirements.txt
└── data_engineering/          # Dataset pipeline, review tools, configs and docs
    ├── pipeline/
    ├── configs/
    ├── notebooks/
    ├── docs/
    └── README.md
```

## Getting Started

### Backend

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # optional
uvicorn main:app --reload          # http://localhost:8000/docs
pytest                             # run the tests
```

More details (endpoints, errors, configuration): [`backend/README.md`](backend/README.md).

### Frontend

Not set up yet. It will run at `http://localhost:5173`, which the backend already allows through CORS.

### AI

Not set up yet. To connect it, implement `run_inference()` as described in `backend/services/ai_service.py`.

## Frontend

**Owner:** TBD

React + Vite + Tailwind app: home, image upload, and results pages, plus the API client for talking to the backend.

## Backend

**Owner:** TBD

FastAPI service: exposes the HTTP API, validates requests/responses, and calls the AI module.

- `GET /health`, `POST /api/analyze`, `GET /api/results/{id}/image`
- Accepts JPG, JPEG and PNG up to 10 MB
- Drops detections below 0.25 confidence and flags 0.25 to 0.40 as `needs_inspection`
- Uploaded and annotated images are kept in a temporary folder and deleted after 10 minutes

## AI

**Owner:** TBD

Damage and car-part models and the inference code. Model weights (`.pt`) and datasets are not committed to git.

- Damage classes (6): `dent`, `scratch`, `crack`, `glass_shatter`, `lamp_broken`, `tire_flat`
- Part classes (13): `rear_bumper`, `rear_door`, `rear_windshield`, `taillight`, `front_bumper`, `front_door`, `windshield`, `headlight`, `hood`, `mirror`, `tailgate`, `trunk`, `wheel`

## Data Engineering

**Owner:** Ahmed Almufarriji

Everything the models need on the data side: clean segmentation datasets, leakage-free splits, augmentation settings and a real-world test set. The code and docs live in `data_engineering/`; the datasets themselves are on the team Google Drive. Start with [`data_engineering/README.md`](data_engineering/README.md).

## Git Workflow

- `main` is the stable branch. Work happens on a feature branch (`backend`, `data-engineering`, ...) and is merged through a pull request.
- Do not commit `.env` files, datasets or model weights (they are in `.gitignore`).
