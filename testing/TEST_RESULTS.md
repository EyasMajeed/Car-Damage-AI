# AI System Testing and Evaluation

## Project
Car Damage Detection and Repair Cost Estimation Using AI

## Testing Lead
Omar Salamah — Group 17

## 1. Damage Model Performance

- Architecture: YOLO11s-seg
- Damage classes: 6
- Test Mask mAP@50: 73.23%
- Test Mask mAP@50–95: 57.72%

## 2. Combined System Testing

The integrated damage and vehicle-part segmentation
system was evaluated using 45 damaged vehicle images.

| Result | Images | Percentage |
|---|---:|---:|
| Pass | 34 | 75.56% |
| Partial | 7 | 15.56% |
| Fail | 4 | 8.89% |

Pass and partial results: 91.11%.

These results represent image-level visual assessment,
not object-level detection accuracy.

## 3. Undamaged Vehicle Testing

10 apparently undamaged vehicle images were evaluated.

- Clean results: 6
- Manual inspection required: 2
- Potential false-positive results: 2

## 4. Confidence Thresholds

- Minimum detection confidence: 25%
- Manual inspection threshold: 40%
- Unknown vehicle parts require manual inspection.

## 5. API Performance

- Total tested images: 55
- Successful API requests: 55
- Failed API requests: 0
- Damaged images average response time: 77.5 ms
- Undamaged images average response time: 115.3 ms

Response times were measured locally.

## 6. Repair Cost Testing

- Functional test cases: 21
- Passed test cases: 21
- Pricing consistency scenarios: 6
- Pricing-table consistency MAE: 0 SAR

The MAE measures consistency with the existing pricing
table, not independently verified workshop prices.

## 7. Limitations

- Potential false-positive tire and lamp detections.
- Limited external testing sample size.
- Repair prices require independent workshop validation.
- Low-confidence predictions require human inspection.

## Conclusion

The integrated system successfully combines damage
segmentation, vehicle-part segmentation, affected-area
calculation, confidence-based inspection and repair
cost estimation.
