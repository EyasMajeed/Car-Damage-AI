# Car Damage AI

Car damage detection and repair cost estimation using AI. Capstone project of **Group 17 (AI Plus)**, Samsung Innovation Campus, 2026.

The user uploads one photo of a damaged car. The system finds each damage, identifies the car part it is on, measures how much of that part is damaged, and gives an estimated repair cost range in Saudi Riyals (SAR).

![Example of an annotated result from the backend](samples/test_car1.jpg)

## How it works

```
Photo ──▶ React website ──▶ FastAPI backend
                               │
                               ├─▶ Damage model (YOLO11s-seg, 6 classes)
                               ├─▶ Car parts model (YOLO11m-seg, 21 classes)
                               ├─▶ Mask matching: which part each damage is on, and % of the part damaged
                               └─▶ Cost module: severity, repair or replace, price range in SAR
                                                  │
Report on the website ◀── JSON + annotated image ◀┘
```

1. **Upload:** the website accepts one JPG or PNG photo (max 10 MB).
2. **Detection:** both segmentation models run on the photo.
3. **Matching:** each damage mask is matched with the part masks it overlaps. One damage can cover more than one part, and the damaged share of each part is calculated.
4. **Confidence rule:** detections below 25% confidence are dropped, and detections from 25% to 40% are shown with a "needs a human check" flag.
5. **Cost:** each damaged part is priced once, from Saudi workshop and parts prices (Sama Car Center, Repair2Care, Speero, KafaratPlus). See [`cost/README.md`](cost/README.md) for the rules.
6. **Report:** the website shows the annotated photo, each finding, a car diagram, the cost of each part and the total, in English and Arabic.

Uploaded and annotated images are deleted automatically after 10 minutes.

## Results

| Measure | Result |
|---|---|
| Damage model, test mask mAP@50 / mAP@50–95 | 73.23% / 57.72% |
| Car parts model, test mask mAP@50 / mAP@50–95 | 87.4% / 64.2% |
| Full system on 45 external damaged car photos | 34 pass, 7 partial, 4 fail |
| API requests in the final test (55 photos) | 55 / 55 succeeded |
| Cost module automated tests | 21 / 21 passed |

Details: [`testing/TEST_RESULTS.md`](testing/TEST_RESULTS.md). The cost is a preliminary estimate from published prices, not a workshop quotation.

## Run it locally

Requirements: Python 3.10 or newer, and Node.js 20.19 or newer.

**1. Backend and AI** (first terminal):

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r ../AI/requirements.txt
uvicorn main:app --port 8000           # API docs: http://localhost:8000/docs
```

**2. Website** (second terminal):

```bash
cd frontend
npm install
npm run dev
```

Then open http://localhost:5173 and upload a photo. Two test photos are in [`samples/`](samples/).

The trained model weights are in `AI/models/damage/best.pt` and `AI/models/car_parts/best.pt`.

**Tests:**

```bash
cd backend && pytest       # API tests
cd cost && pytest          # cost module tests
```

## Project structure

```
Car-Damage-AI/
├── frontend/           React + Vite + Tailwind website (English and Arabic)
├── backend/            FastAPI: upload validation, confidence rule, annotated image, API
├── AI/                 Inference code and the two trained YOLO models
├── cost/               Repair cost rules, price tables (CSV) and tests
├── data_engineering/   Dataset pipeline, review tools, EDA and docs
├── testing/            Final system test results
└── samples/            Test photos
```

## Team

| Member | Role |
|---|---|
| Omar Salamah | Team leader, damage segmentation model, model integration, testing and final report |
| Saeed Al Jaber Al Shahrani | Car parts segmentation model |
| Eyas Majeed | Backend API, GitHub repository, cost module, connecting cost estimation to the backend and website |
| Mohammed Alemad | Pricing research and replacement part prices, severity assessment, cost documentation |
| Ibrahim Alkhudairi | Frontend website, user interface and API connection |
| Ahmed Almufarriji | Data preparation, preprocessing, EDA and review tools |

## Limitations

- Only visible exterior damage is detected; hidden damage needs a physical inspection.
- The car model is not identified, so part prices are a range across four common sedans.
- The damaged area is measured on the photo, so it depends on the camera angle.
- Repair cost accuracy has not been validated against real workshop invoices.
