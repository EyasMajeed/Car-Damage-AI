# Running the Data Engineering Notebook in VS Code

> **In this repository:** the notebook is `data_engineering/notebooks/Data_Engineering_Master.ipynb` and the package is `data_engineering/pipeline/`. On the team Drive they live at `03_Notebooks_and_Scripts/SIC_Group17_Data_Engineering_Master.ipynb` and `03_Notebooks_and_Scripts/Data_Engineering_Package/`, next to the data the code reads.

AI Plus Group 17 - Data Engineering

The notebook `03_Notebooks_and_Scripts/SIC_Group17_Data_Engineering_Master.ipynb` runs unchanged in Google Colab
and locally in VS Code. Cell A.1 detects the environment. Locally, nothing is mounted: the notebook reads and writes
the project folder on your disk.

## 1. What you need

| Item | Notes |
|---|---|
| Python 3.11 (3.10 to 3.12 work) | `numpy==1.26.4` in `requirements.txt` has no wheels for Python 3.13 |
| VS Code with the **Python** and **Jupyter** extensions | The Stage 04 review widget needs `ipywidgets` (installed by A.1) |
| About 30 GB free disk | 9 GB of source archives, historical inputs, and this run's outputs and exports |
| The full project folder `SIC_AI_Plus_Group17` | This package holds the code, the workspace and run `20261117T235916Z`; the data comes from Drive (step 2) |

## 2. Get the data next to the code

The notebook needs these folders from the shared Drive project folder `SIC_AI_Plus_Group17`:

| Folder | Used by |
|---|---|
| `01_Raw_Dataset_References/` (all 8 sources, about 9 GB) | Stages 01 to 05 |
| `02_Preprocessed_Data/Data_Pipeline_Runs/20261114T215257Z/` | Candidate archives for preprocessing and export |
| `06_Reports_and_Licenses/Data_Pipeline_Runs/20261114T215257Z/` | Historical selection manifest and image inventory |
| `07_Dataset_Handover/20261116T175625054244Z/` | Historical split provenance and body-type screening |
| `07_Dataset_Handover/Sedan_Review_Decisions/` (if it exists) | Saved human sedan decisions |

**Option A (recommended): Google Drive for desktop.**
Install it, sign in, and set *My Drive syncing* to **Mirror files** (not *Stream files*, which reads every image
over the network and is as slow as Colab). Wait until `SIC_AI_Plus_Group17` has finished syncing. Outputs written by
the notebook then sync back to Drive for the team automatically.

**Option B: download.** Download the folders above from the Drive website (large folders arrive as several ZIP
parts; extract them all into the same place) and put them into the project folder from this package, keeping the
exact folder names.

In both cases the result must look like this:

```
SIC_AI_Plus_Group17/
  00_Data_Engineering_Workspace/
  01_Raw_Dataset_References/
  02_Preprocessed_Data/
  03_Notebooks_and_Scripts/
    SIC_Group17_Data_Engineering_Master.ipynb
    Data_Engineering_Package/
  06_Reports_and_Licenses/
  07_Dataset_Handover/
```

With Option A, copy only `03_Notebooks_and_Scripts/SIC_Group17_Data_Engineering_Master.ipynb` from this package into
the synced folder (it replaces the Colab-only version). Close any Colab tab that has the notebook open first, so
Colab does not save the older version over it.

## 3. Run

1. In VS Code: **File > Open Folder** and choose `SIC_AI_Plus_Group17`.
2. Open `03_Notebooks_and_Scripts/SIC_Group17_Data_Engineering_Master.ipynb`.
3. **Select Kernel** (top right) > Python Environments > Python 3.11. A virtual environment is recommended:
   ```
   py -3.11 -m venv .venv
   ```
   then pick `.venv` as the kernel.
4. Run **Part A** (A.1 to A.5). A.1 installs `requirements.txt` and prints `Environment: local` and the project
   folder. If it cannot find the folder, set `LOCAL_PROJECT_ROOT = r'D:\path\to\SIC_AI_Plus_Group17'` in A.1.
5. Run **Part B** stage by stage. Results go to
   `07_Dataset_Handover/Data_Engineering_Runs/<RUN_ID>/`.
6. To resume after a restart, paste the printed `RUN_ID` into `run_id` in A.2 and run Part A again. Stages 00 to
   03 and 05 are loaded instead of recomputed.

## 4. Sedan review (people, after Stage 04)

A photo becomes `verified_sedan` only through a person's decision. The fast review tool asks for one key per photo.

1. Run the notebook up to and including Stage 04 once, so `Review_Queues/Sedan_Review_Queue.csv` exists.
2. Double-click `Start_Sedan_Review.bat` in the project folder, type your name and how many reviewers share the
   queue. The browser opens at `http://127.0.0.1:8765/`. Each reviewer gets a fixed share of the queue, and all photos
   of the same vehicle group go to the same reviewer.
3. Keys:

| Key | Meaning |
|---|---|
| `1` | Sedan, whole car visible, and every mask, label and orientation is correct |
| `2` | Sedan, but masks / labels / orientation need correction |
| `3` | Body type cannot be seen (close-up, partial view) |
| `4` to `9` | SUV, hatchback, wagon, coupe, pickup, van |
| `0` | Not a vehicle photo |
| `L` | Sedan through another photo of the same vehicle (shown under the photo) already confirmed with `1` |
| `M` / `Space` / `Z` / `N` | Toggle masks / skip / go back / add a note |

4. Order is test, then val, then train. Every key press is saved at once to
   `07_Dataset_Handover/Sedan_Review_Decisions/Sedan_Review_Decisions.csv` (append-only; a new decision on the same
   photo replaces the earlier one). Close the window at any time and continue later.
5. Optional AI assistance: run
   `.venv\Scripts\python.exe 03_Notebooks_and_Scripts\Data_Engineering_Package\body_type_suggester.py`
   (needs `torch`, `transformers` and `scikit-learn`). It learns from the decisions already saved, measures its
   precision with 5-fold cross-validation, and writes `07_Dataset_Handover/Sedan_Review_AI_Suggestions/<UTC>/`. The
   review tool then pre-selects a key only where the cross-validated precision is at least 95% (97% for sedan);
   **Enter** accepts it after the photo has been visible, any other key overrides it. A person still decides every
   photo, and each saved reason records whether a suggestion was shown and accepted or overridden. Rerun the
   suggester after more reviews to improve it.
6. Afterwards, rerun the notebook from Stage 04 onwards (paste the `RUN_ID` into A.2) to build the sedan datasets.

Reviewers on other PCs need the same project folder. Merge their decision files by appending rows; the latest row
per photo wins.

## 5. Tips

- **Keep the project path short** (for example `D:\SIC17\SIC_AI_Plus_Group17`). Run folders nest deeply and Windows
  limits paths to 260 characters unless long paths are enabled.
- **Stop the computer from sleeping** during Stages 01 to 05; sleep pauses the kernel.
- **A Colab run and a local run are separate runs** with different `RUN_ID`s. Both are kept; nothing is overwritten.
- Estimated time on a local SSD (not yet measured on the full data): Stages 01 to 03 about 10 to 25 minutes, the
  whole of Part B under an hour, excluding the human sedan review.
