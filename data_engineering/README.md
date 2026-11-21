# Data Engineering

**Owner:** Ahmed Almufarriji | AI Plus Group 17 - Data Engineering

Everything the damage and parts models need on the data side: clean YOLO segmentation datasets, leakage-free
splits, augmentation settings, EDA and a real-world test set. This folder holds the **code and documentation
only**. The datasets are on the team Google Drive in the project folder `SIC_AI_Plus_Group17`
([open](https://drive.google.com/drive/folders/1vvij-sDbwvQ4QrLq-9nWqWuyzhhI0Ymi); team members only).

## For modeling: start here

| Model | Dataset (on Drive) | Photos (train / val / test) |
|---|---|---|
| Damage | `02_Preprocessed_Data/Data_Pipeline_Runs/20261114T215257Z/CarDD_Damage_Candidate.zip` | 3,964 (2,793 / 801 / 370) |
| Parts | `02_Preprocessed_Data/Data_Pipeline_Runs/20261114T215257Z/Primary_Parts_Candidate.zip` | 1,487 (1,080 / 189 / 218) |
| Real-world pilot (test only) | `04_Independent_Test_Data/Pilot_RealWorld_Test_20261121T114746Z/` | 20 per model |

- **Classes:** damage (6) `dent, scratch, crack, glass_shatter, lamp_broken, tire_flat`; parts (13)
  `rear_bumper, rear_door, rear_windshield, taillight, front_bumper, front_door, windshield, headlight, hood, mirror,
  tailgate, trunk, wheel`. The pilot set's `data.yaml` files in [`configs/`](configs/) use the same order.
- **Augmentation:** training split only, at training time, with [`configs/Preprocessing_Config.yaml`](configs/Preprocessing_Config.yaml).
- **Targets (final action plan):** mask mAP50 of at least 70% on each test split and at least 60% on the real-world pilot.

Full details: [`docs/Handover_Note.md`](docs/Handover_Note.md). Pilot set rules and limits:
[`docs/Pilot_RealWorld_Test.md`](docs/Pilot_RealWorld_Test.md).

## What was done

![From raw data to verified records](docs/figures/1_Data_Funnel.png)

1. **Inventory and integrity:** 45,886 images from 8 source datasets listed, CRC-tested, decoded and hashed
   (45,870 open cleanly).
2. **Annotations:** COCO, YOLO and other formats parsed; every polygon checked for valid geometry; class names mapped
   to one shared list.
3. **Duplicates and leakage:** exact and perceptual-hash duplicates found across all sources, including CarDD vs its
   Roboflow copy. Splits are kept by vehicle group, so the same photo or car never sits in both train and test
   (leakage check: 0). In Carparts-Seg, 2,107 copies of photos that also appeared in held-out splits were removed.
4. **Preprocessing contract:** original image bytes kept; 640 px letterbox; train-only augmentation settings.
5. **Human review:** 1,513 photos checked by a person for body type and annotation quality with a bilingual review
   tool (388 sedans with correct masks). A small review assistant (image embeddings plus logistic regression,
   5-fold cross-validated against the human decisions) pre-selects answers; a person still decides every photo.
6. **Exports:** YOLO segmentation datasets with dataset cards, manifests and checksums; every export validated.
7. **Real-world pilot:** 20 photos per model from a source no model sees, checked against all 21,833 training-source
   photos for near-duplicates and drawn at random with a fixed seed.

## Folder contents

| Path | What it is |
|---|---|
| [`notebooks/Data_Engineering_Master.ipynb`](notebooks/Data_Engineering_Master.ipynb) | Runs all stages end to end, in Google Colab or VS Code (outputs stripped) |
| [`pipeline/`](pipeline/) | The pipeline package: `data_pipeline.py`, `annotation_utils.py`, `dataset_validation.py`, `dataset_export.py`, `stages.py`, `metadata_audit.py`, `review_tools.py` |
| `pipeline/sedan_review_app.py`, `Start_Sedan_Review.bat` | Bilingual one-key-per-photo review tool (local browser app) |
| `pipeline/body_type_suggester.py` | Review assistant: trains on human decisions, reports cross-validated precision |
| `pipeline/build_pilot_test_set.py` | Rebuilds the real-world pilot set (same selection every time, seed 17) |
| [`pipeline/tests/`](pipeline/tests/) | Unit and smoke tests on small artificial fixtures |
| [`configs/`](configs/) | Pipeline configuration, preprocessing and augmentation settings, pilot `data.yaml` files |
| [`docs/`](docs/) | Handover note, run guide, pilot set card, figures |

## Run it

The code reads and writes the project data folder from Drive, not this repository.

```bash
pip install -r data_engineering/pipeline/requirements.txt
```

```bash
python -m pytest data_engineering/pipeline/tests -q
```

- **Notebook:** open `notebooks/Data_Engineering_Master.ipynb` in Colab or VS Code and follow its first cell. Locally,
  set the environment variable `SIC17_PROJECT_ROOT` to the synced Drive project folder (see
  [`docs/Run_Locally.md`](docs/Run_Locally.md)).
- **Review tool:** `python data_engineering/pipeline/sedan_review_app.py --reviewer "Your Name" --root <project folder>`
- **Review assistant:** `python data_engineering/pipeline/body_type_suggester.py --root <project folder>` (needs
  `torch`, `transformers`, `scikit-learn`)
- **Pilot set:** set `SIC17_PROJECT_ROOT`, then `python data_engineering/pipeline/build_pilot_test_set.py`

## Not in git, on purpose

Datasets, ZIP archives, photos, review decisions and embedding caches stay on Drive: they are large, and the source
datasets' usage rights are still being confirmed.
