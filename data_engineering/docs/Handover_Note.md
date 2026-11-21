# Handover Note for Modeling, 21 November 2026

AI Plus Group 17 - Data Engineering

This note follows the **final action plan** and replaces `Handover_Note_20261118.md` (kept for the record). The final
plan names full CarDD and Carparts-Seg as the training data and does not restrict the project to sedans.

## 1. What to train on (Omar: damage, Saeed: parts)

| Model | Dataset | Photos (train / val / test) |
|---|---|---|
| Damage | `02_Preprocessed_Data/Data_Pipeline_Runs/20261114T215257Z/CarDD_Damage_Candidate.zip` | 3,964 (2,793 / 801 / 370) |
| Parts | `02_Preprocessed_Data/Data_Pipeline_Runs/20261114T215257Z/Primary_Parts_Candidate.zip` | 1,487 (1,080 / 189 / 218) |

Both are YOLO segmentation with `data.yaml`. After extracting, set `path:` in `data.yaml` to the extracted folder.

- **Damage classes (6):** dent, scratch, crack, glass_shatter, lamp_broken, tire_flat.
- **Parts classes (13):** rear_bumper, rear_door, rear_windshield, taillight, front_bumper, front_door, windshield,
  headlight, hood, mirror, tailgate, trunk, wheel. The action plan mentions Carparts-Seg's 23 classes; left/right
  variants are merged and classes that don't affect repair cost are left out, so the parts model outputs the 13 parts
  the cost module needs.
- **Why parts has 1,487 photos, not 3,833:** Carparts-Seg ships several copies of the same photo. 2,107 copies were
  removed because copies of the same photo sat in both training and test, which would leak the test set into
  training. The other 239 removed photos had empty or unverifiable labels, were further redundant copies, had
  unmapped classes or looked like mask images rather than photos.
- **Splits** are by vehicle group and leakage-free. **Duplicates** across CarDD and its Roboflow copy were checked.
- **Augmentation:** apply at training time, train split only, using
  `07_Dataset_Handover/Data_Engineering_Runs/20261118T050112Z/Technical_Documentation/Preprocessing_Config.yaml`
  (image size 640, horizontal flip 0.5, scale 0.9 to 1.1, translate 0.05, brightness and contrast 0.15, light blur
  and noise). Never augment val or test.

## 2. What to test on

| Test | Use | Location |
|---|---|---|
| Standard test split | mAP50, precision, recall (target: mask mAP50 of at least 70%) | `test` split inside each dataset above |
| **Real-world pilot** | The action plan's ~20 unseen photos (target: mask mAP50 of at least 60%) | `04_Independent_Test_Data/Pilot_RealWorld_Test_20261121T114746Z/` |
| Sedan subset (optional) | How well the models do on human-confirmed sedans | `07_Dataset_Handover/Data_Engineering_Runs/20261118T050112Z/Processed_Datasets/` |

The real-world pilot has 20 photos for each model from HITL, a source no model sees. Each photo was checked against
all training photos for near-duplicates. Its README has the evaluation commands and its limits: no crack or tire_flat
photos, and no tailgate. **Never train or tune on it.**

The sedan subset uses CarDD and Carparts-Seg test photos that a person confirmed as sedans. Evaluate on its `test`
split only. Its train and val photos overlap the full datasets' train and val.

## 3. Data quality, in short

- 45,886 images from 8 sources decoded and hashed; 45,870 open cleanly.
- Every mask checked for valid geometry; class names mapped to one list.
- 1,513 candidate photos reviewed by a person for body type and annotation quality (388 confirmed sedans).
  Decisions: `07_Dataset_Handover/Sedan_Review_Decisions/Sedan_Review_Decisions.csv`.
- Full candidate datasets passed the strict audit (decoding, image and label pairing, geometry, leakage). They are
  labelled "candidate" because no person reviewed all their labels.

## 4. Still open

| Item | Owner |
|---|---|
| A quick human look at the pilot set's two contact sheets before reporting results | Data team |
| Confirm usage rights for each source dataset | Team leader |
| Data section of the final report (by Dec 3) | Ahmed |

## 5. Runs and folders

| Item | Status |
|---|---|
| `Data_Engineering_Runs/20261118T050112Z` | Current full run (sedan review, QA tables, EDA, sedan subset) |
| `Data_Engineering_Runs/20261117T235916Z` | Metadata run |
| `Data_Engineering_Runs/20261118T011510Z`, `20261118T011930Z` | Unfinished Colab attempts; do not use |
| `Sedan_Review_AI_Suggestions/` | Review-assistant output; machine labels, never human-verified |

---

# ملاحظة التسليم للنمذجة، 21 نوفمبر 2026

- **التدريب حسب خطة العمل النهائية:** مجموعة CarDD الكاملة للأضرار (3,964 صورة)، ومجموعة Carparts-Seg للقطع (1,487 صورة فريدة بعد حذف النسخ المكررة التي كانت ستسبب تسرباً بين التدريب والاختبار).
- **اختبار الواقع:** مجموعة من 20 صورة لكل نموذج من مصدر لم يُستخدم في التدريب، في `04_Independent_Test_Data/Pilot_RealWorld_Test_20261121T114746Z`. لا تُستخدم أبداً للتدريب.
- **السيدان:** الصور المؤكدة كسيدان (388) أصبحت اختباراً إضافياً اختيارياً.
- **المتبقي:** مراجعة سريعة لصور اختبار الواقع، وتأكيد حقوق استخدام المصادر، وقسم البيانات في التقرير النهائي.
