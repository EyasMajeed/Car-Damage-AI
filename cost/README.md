# Cost estimation

Turns one detected damage into a repair cost range in SAR. Standard library only, no install needed.

## Use

```python
from cost.cost import estimate

estimate("front_bumper", "dent", 12.5)
# {"severity": "minor", "action": "repair", "min_sar": 800.0, "max_sar": 800.0,
#  "sources": [{"source": "Sama Car Center", "url": "..."}], "note": "..."}
```

- `part`: part name from the parts model (see `part_mapping.csv`). Unknown names use the general price.
- `damage_type`: dent, scratch, crack, glass_shatter, lamp_broken, tire_flat.
- `area_percent`: damaged area as a percentage of the part (0 to 100).

Call it once per damage and add the result fields to that damage in the API response.

## Rules

- Severity: below 20 % minor, 20 to 50 % moderate, above 50 % severe.
- Dent, scratch, crack: workshop price for the part group and severity. Severe means labour plus the new part price.
- Glass shatter and broken lamp: always replaced, at the part price range.
- Windshield crack: minor is repaired, otherwise replaced.
- Flat tire: price of a new 215/55R17 tire.
- License plate: not priced.
- If a part group has no price, the general price for that severity is used and the note says so.
- If nothing is found, `action` is "no price available" and the prices are `None`. No price is made up.

## Data

The three CSV files are exported from the team sheet "Car Damage AI - Repair Price Table":

| File | Sheet tab |
|---|---|
| `prices.csv` | Prices |
| `part_prices.csv` | Part Prices |
| `part_mapping.csv` | Part Mapping |

To refresh: in Google Sheets open the tab, File, Download, CSV, and replace the file with the same name. Keep the header row unchanged.

## Tests

```bash
cd cost
python -m pytest -q
```
