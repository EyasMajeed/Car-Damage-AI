# Car-Damage-AI

A capstone project that detects car damage and affected car parts from uploaded photos, using an AI model served through a FastAPI backend and a React frontend.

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
│   ├── requirements.txt
│   └── .env.example
└── AI/                        # Models and inference
    ├── ai_inference.py
    ├── models/
    │   ├── damage/
    │   └── car_parts/
    └── requirements.txt
```

## Frontend

**Owner:** TBD

React + Vite + Tailwind app: home, image upload, and results pages, plus the API client for talking to the backend.

## Backend

**Owner:** TBD

FastAPI service: exposes the HTTP API, validates requests/responses, and calls the AI module.

## AI

**Owner:** TBD

Damage and car-part models and the inference code. Model weights (`.pt`) and datasets are not committed to git.
