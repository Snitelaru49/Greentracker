import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple, Optional

# UI imports
import tkinter as tk
from tkinter import filedialog, messagebox

# Chart imports (embedded matplotlib)
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure


DBX_PATH = os.path.join(os.path.dirname(__file__), "dbx")  # JSON file without extension


# -------- Data layer --------
def _load_dbx(path: str = DBX_PATH) -> Dict[str, Dict[str, float]]:
	with open(path, "r", encoding="utf-8") as f:
		return json.load(f)


def _save_dbx(data: Dict[str, Dict[str, float]], path: str = DBX_PATH) -> None:
	with open(path, "w", encoding="utf-8") as f:
		json.dump(data, f, ensure_ascii=False, indent=2)


def _flatten_dbx(db: Dict[str, Dict[str, float]]) -> Tuple[Dict[str, float], Dict[str, str]]:
	# Returns: item->factor, item->category
	item_to_factor: Dict[str, float] = {}
	item_to_cat: Dict[str, str] = {}
	for cat, items in db.items():
		for name, factor in items.items():
			key = _normalize_item(name)
			item_to_factor[key] = float(factor)
			item_to_cat[key] = cat
	return item_to_factor, item_to_cat


def _normalize_item(s: str) -> str:
	s = s.strip().lower()
	# Replace hyphens and multiple spaces
	s = s.replace("-", " ")
	# Collapse whitespace
	s = re.sub(r"\s+", " ", s)
	return s


def _possible_keys(name: str) -> List[str]:
	# Generate a few lookup variants: original, singular, no spaces
	base = _normalize_item(name)
	variants = {base}
	# naive singularization
	if base.endswith("es") and len(base) > 2:
		variants.add(base[:-2])
	if base.endswith("s") and len(base) > 1:
		variants.add(base[:-1])
	# remove spaces variant
	variants.add(base.replace(" ", ""))
	return list(variants)


def _parse_line_to_item_qty(line: str) -> Optional[Tuple[str, float]]:
	# Supported patterns: "2 apples", "apples x2", "2x apples", "apples 2", "apples"
	raw = line.strip()
	if not raw:
		return None
	# Remove commas commonly used in receipts
	raw = raw.replace(",", " ")
	tokens = raw.split()
	qty: Optional[float] = None
	item_tokens: List[str] = []
	for tok in tokens:
		m = re.fullmatch(r"(\d+(?:[\.,]\d+)?)[xX]?", tok)
		m2 = re.fullmatch(r"[xX](\d+(?:[\.,]\d+)?)", tok)
		if m:
			qty = float(m.group(1).replace(",", "."))
		elif m2:
			qty = float(m2.group(1).replace(",", "."))
		else:
			item_tokens.append(tok)
	if not item_tokens:
		# If no item tokens, try entire raw as item
		item = raw
	else:
		item = " ".join(item_tokens)
	item = _normalize_item(item)
	if not item:
		return None
	return item, (qty if qty is not None else 1.0)


def parse_shopping_text(text: str) -> List[Tuple[str, float]]:
	pairs: List[Tuple[str, float]] = []
	for line in text.splitlines():
		res = _parse_line_to_item_qty(line)
		if res:
			pairs.append(res)
	return pairs


@dataclass
class CalcResult:
	total: float
	per_item: List[Tuple[str, float, float]]  # (item, qty, co2)
	unknown: List[Tuple[str, float]]  # (item, qty)
	per_category: Dict[str, float]


def calculate_emissions(pairs: List[Tuple[str, float]], item_map: Dict[str, float], item_cat: Dict[str, str]) -> CalcResult:
	total = 0.0
	per_item: List[Tuple[str, float, float]] = []
	unknown: List[Tuple[str, float]] = []
	per_category: Dict[str, float] = defaultdict(float)

	for item, qty in pairs:
		factor = None
		for key in _possible_keys(item):
			if key in item_map:
				factor = item_map[key]
				item_norm = key
				break
		if factor is None:
			unknown.append((item, qty))
			continue
		co2 = factor * qty
		total += co2
		per_item.append((item, qty, co2))
		cat = item_cat.get(item_norm, "unknown")
		per_category[cat] += co2

	# Sort per_item by descending CO2
	per_item.sort(key=lambda t: t[2], reverse=True)
	return CalcResult(total=total, per_item=per_item, unknown=unknown, per_category=dict(per_category))


# -------- UI layer --------
class GreenTrackApp(tk.Tk):
	def __init__(self):
		super().__init__()
		self.title("GreenTrack Desktop")
		self.geometry("900x650")
		self.minsize(800, 600)

		# Data
		self.dbx = _load_dbx(DBX_PATH)
		self.item_map, self.item_cat = _flatten_dbx(self.dbx)

		# Layout frames
		self._build_ui()

	def _build_ui(self):
		# Top controls
		toolbar = tk.Frame(self)
		toolbar.pack(side=tk.TOP, fill=tk.X, padx=8, pady=6)

		tk.Button(toolbar, text="Load .txt", command=self.on_load_file).pack(side=tk.LEFT)
		tk.Button(toolbar, text="Calculate", command=self.on_calculate).pack(side=tk.LEFT, padx=(6, 0))
		tk.Button(toolbar, text="Add new item…", command=self.on_add_unknown).pack(side=tk.LEFT, padx=(6, 0))
		tk.Button(toolbar, text="Clear", command=self.on_clear).pack(side=tk.LEFT, padx=(6, 0))

		self.total_var = tk.StringVar(value="Total CO₂: 0.00 kg")
		tk.Label(toolbar, textvariable=self.total_var, font=("Arial", 12, "bold")).pack(side=tk.RIGHT)

		# Main panes
		main = tk.PanedWindow(self, sashrelief=tk.RAISED, sashwidth=6)
		main.pack(fill=tk.BOTH, expand=True)

		# Left: input and unknowns
		left = tk.Frame(main)
		main.add(left, minsize=350)

		tk.Label(left, text="Shopping list (one item per line, optional qty)").pack(anchor="w", padx=8, pady=(8, 2))
		self.text = tk.Text(left, height=16)
		self.text.pack(fill=tk.BOTH, expand=True, padx=8)

		# Unknown items
		unknown_frame = tk.Frame(left)
		unknown_frame.pack(fill=tk.BOTH, expand=False, padx=8, pady=(8, 8))
		tk.Label(unknown_frame, text="Unknown items").pack(anchor="w")
		self.unknown_list = tk.Listbox(unknown_frame, height=6)
		self.unknown_list.pack(fill=tk.X, expand=False)

		# Right: chart and breakdown
		right = tk.Frame(main)
		main.add(right)

		chart_frame = tk.LabelFrame(right, text="Breakdown chart (per item)")
		chart_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

		self.figure = Figure(figsize=(5, 4), dpi=100)
		self.ax = self.figure.add_subplot(111)
		self.ax.set_ylabel("kg CO₂e")
		self.ax.set_xlabel("Item")
		self.ax.set_title("Emissions per item")
		self.canvas = FigureCanvasTkAgg(self.figure, master=chart_frame)
		self.canvas_widget = self.canvas.get_tk_widget()
		self.canvas_widget.pack(fill=tk.BOTH, expand=True)

		# Bottom: dataset path
		status = tk.Frame(self)
		status.pack(fill=tk.X)
		tk.Label(status, text=f"Dataset: {DBX_PATH}").pack(side=tk.LEFT, padx=8, pady=4)

	# ---- UI handlers ----
	def on_load_file(self):
		path = filedialog.askopenfilename(
			title="Open receipt .txt",
			filetypes=[("Text files", "*.txt"), ("All files", "*.*")],
		)
		if not path:
			return
		try:
			with open(path, "r", encoding="utf-8") as f:
				content = f.read()
			self.text.delete("1.0", tk.END)
			self.text.insert(tk.END, content)
		except Exception as e:
			messagebox.showerror("Error", f"Failed to read file:\n{e}")

	def on_clear(self):
		self.text.delete("1.0", tk.END)
		self.unknown_list.delete(0, tk.END)
		self.total_var.set("Total CO₂: 0.00 kg")
		self._render_chart([])

	def on_calculate(self):
		pairs = parse_shopping_text(self.text.get("1.0", tk.END))
		result = calculate_emissions(pairs, self.item_map, self.item_cat)
		self.total_var.set(f"Total CO₂: {result.total:.2f} kg")

		# Update unknown list
		self.unknown_list.delete(0, tk.END)
		for item, qty in result.unknown:
			self.unknown_list.insert(tk.END, f"{item} (x{qty:g})")

		# Update chart with top N items
		self._render_chart(result.per_item[:15])

	def _render_chart(self, per_item: List[Tuple[str, float, float]]):
		self.ax.clear()
		if per_item:
			labels = [f"{name}\n(x{qty:g})" for name, qty, _ in per_item]
			values = [co2 for _, _, co2 in per_item]
			self.ax.bar(range(len(values)), values, color="#4CAF50")
			self.ax.set_xticks(range(len(values)))
			self.ax.set_xticklabels(labels, rotation=45, ha="right")
			self.ax.set_ylabel("kg CO₂e")
			self.ax.set_title("Emissions per item")
		else:
			self.ax.text(0.5, 0.5, "No data", ha="center", va="center")
		self.figure.tight_layout()
		self.canvas.draw_idle()

	def on_add_unknown(self):
		# Prefill with selected unknown or empty
		selection = self.unknown_list.get(self.unknown_list.curselection()) if self.unknown_list.curselection() else ""
		prefill_name = selection.split(" (")[0] if selection else ""
		AddUnknownDialog(self, prefill_name, self._add_item_callback)

	def _add_item_callback(self, name: str, factor: float, category: str = "custom"):
		name_norm = _normalize_item(name)
		if not name_norm:
			messagebox.showwarning("Invalid name", "Please enter a valid item name.")
			return
		if factor <= 0:
			messagebox.showwarning("Invalid factor", "Factor must be > 0.")
			return
		# Update dbx structure
		if category not in self.dbx:
			self.dbx[category] = {}
		self.dbx[category][name_norm] = float(factor)
		try:
			_save_dbx(self.dbx, DBX_PATH)
		except Exception as e:
			messagebox.showerror("Save failed", f"Could not save dataset: {e}")
			return
		# Refresh maps
		self.item_map, self.item_cat = _flatten_dbx(self.dbx)
		# Recalculate if there's input
		self.on_calculate()
		messagebox.showinfo("Added", f"Added '{name_norm}' with {factor} kg CO₂e per unit to '{category}'.")


class AddUnknownDialog(tk.Toplevel):
	def __init__(self, master: GreenTrackApp, name_prefill: str, on_submit):
		super().__init__(master)
		self.title("Add item estimate")
		self.resizable(False, False)
		self.on_submit = on_submit
		self.transient(master)
		self.grab_set()

		tk.Label(self, text="Item name").grid(row=0, column=0, sticky="e", padx=8, pady=(10, 4))
		self.name_var = tk.StringVar(value=name_prefill)
		tk.Entry(self, textvariable=self.name_var, width=30).grid(row=0, column=1, padx=8, pady=(10, 4))

		tk.Label(self, text="CO₂ factor (kg per unit)").grid(row=1, column=0, sticky="e", padx=8, pady=4)
		self.factor_var = tk.StringVar(value="1.0")
		tk.Entry(self, textvariable=self.factor_var, width=20).grid(row=1, column=1, padx=8, pady=4, sticky="w")

		tk.Label(self, text="Category (optional)").grid(row=2, column=0, sticky="e", padx=8, pady=4)
		self.category_var = tk.StringVar(value="custom")
		tk.Entry(self, textvariable=self.category_var, width=20).grid(row=2, column=1, padx=8, pady=4, sticky="w")

		btns = tk.Frame(self)
		btns.grid(row=3, column=0, columnspan=2, pady=10)
		tk.Button(btns, text="Cancel", command=self.destroy).pack(side=tk.RIGHT, padx=6)
		tk.Button(btns, text="Add", command=self._submit).pack(side=tk.RIGHT)

		self.bind("<Return>", lambda e: self._submit())
		self.bind("<Escape>", lambda e: self.destroy())

	def _submit(self):
		name = self.name_var.get().strip()
		try:
			factor = float(self.factor_var.get().replace(",", "."))
		except ValueError:
			messagebox.showwarning("Invalid factor", "Enter a numeric value.")
			return
		category = _normalize_item(self.category_var.get().strip()) or "custom"
		self.on_submit(name, factor, category)
		self.destroy()


def main():
	app = GreenTrackApp()
	app.mainloop()


if __name__ == "__main__":
	main()
