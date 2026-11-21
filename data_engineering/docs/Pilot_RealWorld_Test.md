# Real-World Pilot Test Set

> The photos and labels are on the team Drive at `04_Independent_Test_Data/Pilot_RealWorld_Test_20261121T114746Z/`; this card and the `data.yaml` files (in `configs/`) are in the repository.

AI Plus Group 17 - Data Engineering | built 21 November 2026

This is the "approximately 20 realistic car photos, from a dataset the two models didn't train or test on" set from the
final action plan (Real-World Validation, target mask mAP50 of at least 60% for each model). **Use it only for final
evaluation. Never train or tune on it.**

## Contents

| Folder | Photos | Instances | Classes covered |
|---|---|---|---|
| `Damage/` | 20 | 143 | dent (18 photos), scratch (14), glass_shatter (2), lamp_broken (1) |
| `Parts/` | 20 | 157 | 12 of 13 parts (no tailgate) |

24 unique photos: 16 are in both folders (they also test damage-to-part matching on the same photo), 4 are
damage-only and 4 are parts-only. Each folder is YOLO segmentation with a `data.yaml` that uses **the same class
order as the training datasets** (6 damage classes, 13 part classes).

Other files: `Pilot_Test_Manifest.csv` (one row per photo: checksums, source file, classes, instance counts, distance
to the nearest training photo), `Pilot_Test_Summary.json`, `Contact_Sheet_Damage.jpg`, `Contact_Sheet_Parts.jpg`.
Builder: `data_engineering/pipeline/build_pilot_test_set.py` in the repository (on Drive: `03_Notebooks_and_Scripts/Data_Engineering_Package/`); rerunning it gives the same
selection (seed 17).

## How the photos were chosen

- **Source:** HITL "Car parts and car damages": real photos of damaged cars, never used for training or testing.
  Its two folders are named the wrong way round ("Car damages dataset" holds the part labels).
- **Not seen by the models:** every photo is compared with all 21,833 CarDD, Roboflow CarDD copy and Carparts-Seg
  photos by perceptual hash. Anything within 10 bits was excluded (15 photos). The closest selected photo is 14 bits
  away.
- **Complete labels for the model's classes:** photos with HITL damage classes the model doesn't have (Broken part,
  Paint chip, Flaking, Corrosion, Missing part) were skipped, so the model is never marked wrong on unlabeled damage.
  This removed most HITL photos (757).
- **Class mapping:** Dent -> dent, Scratch -> scratch. "Cracked" lying at least half on glass -> glass_shatter, at
  least half on a head- or tail-light -> lamp_broken, otherwise crack (CarDD's definitions; HITL's own part masks
  decide). Part names map to the 13 parts classes; HITL parts without a model class (fender, roof, windows, grille,
  plate) are ignored.
- **No hand-picking:** a random draw with a fixed seed from the photos that pass every rule.

## Evaluate

```bash
yolo segment val model=best_damage.pt data=Damage/data.yaml split=test
```

```bash
yolo segment val model=best_parts.pt data=Parts/data.yaml split=test
```

Report mask mAP50 (`metrics/mAP50(M)`), precision and recall. Use the default validation confidence for mAP; the 0.25
threshold in the action plan is for the web app's output, not for computing mAP.

## Limits (report these with the results)

- **Small:** 20 photos per model, so the results are preliminary, as the action plan already states.
- **Damage classes not covered:** crack and tire_flat (no eligible photo has them); glass_shatter and lamp_broken have
  only 2 and 1 photos. mAP50 is averaged over the classes present.
- **Parts:** tailgate not covered.
- **Two views of one car:** `pilot_05` and `pilot_14` show the same silver car from different angles.
- **Not Saudi photos:** the photos come from European salvage yards.
- **Different annotators:** HITL masks were drawn by other people than CarDD's and Carparts-Seg's, so boundary style
  can differ. This is part of what a real-world test measures.
- **Human check pending:** the selection and mapping were done by code and screened by eye on the contact sheets. A
  team member should look over both contact sheets (about 2 minutes) before results are reported.
