# GreenTrack Desktop

A tiny Tkinter app to estimate shopping list CO₂ emissions using a local JSON dataset (dbx).

## Features
- Paste/type your shopping list or load a .txt receipt
- Calculates total kg CO₂e using `dbx` dataset
- Shows a bar chart breakdown (top items)
- Lists unknown items and lets you add your own estimates (persisted)

## Run
1. Optional: create a venv
2. Install deps
3. Run the app

```
python3 -m pip install -r requirements.txt
python3 main.py
```

## Input format
- One item per line. Optional quantity anywhere on the line:
  - `2 apples`, `apples x2`, `2x apples`, `apples 2`, or just `apples` (defaults to 1)
- Matching is case-insensitive; hyphens treated as spaces; plural forms are loosely matched.

## Dataset
- `dbx` is a JSON file in the project root. You can add items via the UI (saved under a `custom` category).
