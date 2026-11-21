# Data Engineering Package | AI Plus Group 17

> **In this repository:** the notebook is `data_engineering/notebooks/Data_Engineering_Master.ipynb` and the package is `data_engineering/pipeline/`. On the team Drive they live at `03_Notebooks_and_Scripts/SIC_Group17_Data_Engineering_Master.ipynb` and `03_Notebooks_and_Scripts/Data_Engineering_Package/`, next to the data the code reads.

Modules loaded by `SIC_Group17_Data_Engineering_Master.ipynb` (Part A.3 copies this folder from Drive to
`/content` and imports from there). Keep this folder next to the notebook on Drive.

| module | contents |
|---|---|
| `data_pipeline.py` | class orders, source register, `RunContext` (no-overwrite run folders), hashing, ZIP and notebook audits |
| `annotation_utils.py` | COCO, YOLO, VIA and classification readers; polygon validation; taxonomy crosswalk; rasterization |
| `dataset_validation.py` | strict decode, quality flags, pHash/dHash, duplicate components, leakage checks, sedan review gate, naming check, quality gates |
| `dataset_export.py` | letterbox/flip matrices, polygon clipping, capped train-only repeats, YOLO export, ZIP re-validation, association contract |
| `stages.py` | stage functions called by the notebook (00 to 07, 11, 13) |
| `review_tools.py` | overlays, contact sheets, sedan review widget |
| `metadata_audit.py` | metadata-level run on saved manifests (no archive bytes needed) |
| `sedan_review_app.py` | bilingual one-key-per-photo human review tool (local browser app); `Start_Sedan_Review.bat` starts it on Windows |
| `body_type_suggester.py` | review assistant: image embeddings plus logistic regression trained on human decisions, 5-fold cross-validated |
| `build_pilot_test_set.py` | builds the real-world pilot test set (seed 17); set `SIC17_PROJECT_ROOT` to the project data folder |

Tests: `python -m pytest tests` (24 tests; artificial fixtures only; also runnable from notebook cell A.5).

Pinned versions: see `requirements.txt`. Seed: 42.
