"""EcoRacing retrospective telemetry viewer.

    python telemetryViewer.py                      # then use "Add CSV files..."
    python telemetryViewer.py A0001.CSV B0001.CSV  # or pass the files straight in

Needs:  pip install pandas matplotlib   (tkinter comes with the normal Python installer)
Pick which variables to plot with the tick boxes, change units with the drop-downs.
Load one file per ESP32 to compare boards - they are lined up on the sync pulse when every file has one.
"""
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg, NavigationToolbar2Tk
from matplotlib.figure import Figure

import telemetryData as td

BOARD_COLORS = ["#1f77b4", "#d95f02", "#1b9e77", "#7570b3", "#e7298a", "#66a61e"]


class ViewerApp:
    def __init__(self, root, config=None):
        self.root = root
        self.config = config or td.loadConfig()
        self.logs = []
        self.specs = []
        self.timeAxes = []
        self.rows = {}              # variable name -> {"selected": BooleanVar, "unit": StringVar, "box": Combobox}

        root.title("EcoRacing telemetry viewer")
        root.geometry("1150x700")
        self.useSync = tk.BooleanVar(value=True)
        self.timeUnit = tk.StringVar(value="s")
        self.statusText = tk.StringVar(value="Add one CSV file per ESP32 to begin.")

        self.buildToolbar()
        body = ttk.Frame(root)
        body.pack(fill="both", expand=True)
        self.buildVariablePanel(body)
        self.buildPlotArea(body)
        ttk.Label(root, textvariable=self.statusText, anchor="w", relief="sunken").pack(fill="x", side="bottom")

    # ---------- layout ----------
    def buildToolbar(self):
        bar = ttk.Frame(self.root, padding=4)
        bar.pack(fill="x")
        ttk.Button(bar, text="Add CSV files...", command=self.askForFiles).pack(side="left")
        ttk.Button(bar, text="Clear", command=self.clearLogs).pack(side="left", padx=4)
        ttk.Checkbutton(bar, text="Align boards on sync pulse", variable=self.useSync,
                        command=self.redraw).pack(side="left", padx=12)
        ttk.Label(bar, text="Time unit:").pack(side="left")
        box = ttk.Combobox(bar, textvariable=self.timeUnit, values=list(td.UNIT_FAMILIES["time"]),
                           width=5, state="readonly")
        box.pack(side="left", padx=4)
        box.bind("<<ComboboxSelected>>", lambda event: self.redraw())

    def buildVariablePanel(self, parent):
        outer = ttk.LabelFrame(parent, text="Variables", padding=4)
        outer.pack(side="left", fill="y")
        canvas = tk.Canvas(outer, width=270, highlightthickness=0)
        scrollbar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        self.variableFrame = ttk.Frame(canvas)
        self.variableFrame.bind("<Configure>", lambda event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.create_window((0, 0), window=self.variableFrame, anchor="nw")
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="y")
        scrollbar.pack(side="right", fill="y")

    def buildPlotArea(self, parent):
        frame = ttk.Frame(parent)
        frame.pack(side="left", fill="both", expand=True)
        self.figure = Figure(figsize=(8, 6), dpi=100)
        self.canvas = FigureCanvasTkAgg(self.figure, master=frame)
        NavigationToolbar2Tk(self.canvas, frame).update()          # zoom / pan / save-as-PNG buttons
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

    # ---------- loading ----------
    def askForFiles(self):
        paths = filedialog.askopenfilenames(title="Choose telemetry CSV files",
                                            filetypes=[("Telemetry CSV", "*.csv *.CSV"), ("All files", "*.*")])
        if paths:
            self.addFiles(paths)

    def addFiles(self, paths):
        for path in paths:
            try:
                self.logs.append(td.loadLog(path))
            except Exception as error:             # a bad file shouldn't kill the whole viewer
                messagebox.showerror("Could not load file", "%s\n\n%s" % (path, error))
        self.rebuildVariableList()
        self.redraw()

    def clearLogs(self):
        self.logs = []
        self.rebuildVariableList()
        self.redraw()

    def rebuildVariableList(self):
        # remember what was ticked so adding a second file doesn't reset the choices
        previous = {name: (row["selected"].get(), row["unit"].get()) for name, row in self.rows.items()}
        for child in self.variableFrame.winfo_children():
            child.destroy()
        self.rows = {}
        self.specs = td.buildVariableSpecs(self.logs, self.config) if self.logs else []

        for index, spec in enumerate(self.specs):
            wasSelected, oldUnit = previous.get(spec.name, (index == 0, spec.unit))
            selected = tk.BooleanVar(value=wasSelected)
            unit = tk.StringVar(value=oldUnit or spec.unit)
            text = spec.label if not spec.unit or spec.family else "%s [%s]" % (spec.label, spec.unit)
            ttk.Checkbutton(self.variableFrame, text=text, variable=selected,
                            command=self.redraw).grid(row=index, column=0, sticky="w", padx=2, pady=1)
            box = None
            if spec.unitChoices():
                box = ttk.Combobox(self.variableFrame, textvariable=unit, values=spec.unitChoices(),
                                   width=7, state="readonly")
                box.grid(row=index, column=1, padx=4)
                box.bind("<<ComboboxSelected>>", lambda event: self.redraw())
            self.rows[spec.name] = {"selected": selected, "unit": unit, "box": box}

    # ---------- programmatic helpers (also used by the tests) ----------
    def setSelected(self, name, value):
        self.rows[name]["selected"].set(value)
        self.redraw()

    def setUnit(self, name, unit):
        self.rows[name]["unit"].set(unit)
        self.redraw()

    # ---------- plotting ----------
    def redraw(self):
        self.figure.clear()
        chosen = [spec for spec in self.specs if self.rows[spec.name]["selected"].get()]
        if not self.logs or not chosen:
            self.figure.text(0.5, 0.5, "Add a CSV file and tick a variable to plot it",
                             ha="center", va="center", color="gray")
            self.canvas.draw_idle()
            return

        self.timeAxes, usedSync = td.computeTimeAxes(self.logs, self.useSync.get())
        timeUnit = self.timeUnit.get()
        axes = self.figure.subplots(len(chosen), 1, sharex=True, squeeze=False)[:, 0]

        for ax, spec in zip(axes, chosen):
            self.plotVariable(ax, spec, timeUnit)
        axes[-1].set_xlabel("Time since %s [%s]" % ("sync pulse" if usedSync else "first row", timeUnit))
        self.figure.tight_layout()
        self.canvas.draw_idle()

        names = ", ".join(log.label for log in self.logs)
        allHaveSync = all(log.syncMs is not None for log in self.logs)
        if usedSync:
            note = "Aligned on the sync pulse."
        elif len(self.logs) > 1 and not allHaveSync:
            note = "NOT synchronised (a file has no sync pulse) - boards are only lined up by their first row."
        elif len(self.logs) > 1:
            note = "Sync alignment is switched off - boards are only lined up by their first row."
        else:
            note = ""
        self.statusText.set("Loaded: %s. %s" % (names, note))

    def plotVariable(self, ax, spec, timeUnit):
        unit = self.rows[spec.name]["unit"].get() or spec.unit
        levels = td.categoryLevels(self.logs, spec) if spec.kind != "number" else []

        for index, (log, seconds) in enumerate(zip(self.logs, self.timeAxes)):
            if spec.name not in log.df.columns:
                continue                                            # this board doesn't log that variable
            color = BOARD_COLORS[index % len(BOARD_COLORS)]
            x = td.convertUnits(seconds, "time", "s", timeUnit)
            if spec.kind == "number":
                ax.plot(x, td.numericValues(log, spec, unit), color=color, label=log.label, linewidth=1.2)
            else:
                # step plot of "which level is it at" so flags and error codes read as on/off blocks
                codes = log.df[spec.name].map(lambda value: levels.index(td.cleanCategory(value))
                                              if td.cleanCategory(value) in levels else float("nan"))
                ax.step(x, codes, where="post", color=color, label=log.label, linewidth=1.5)

        if spec.kind == "number":
            ax.set_ylabel("%s [%s]" % (spec.label, unit) if unit else spec.label)
        else:
            ax.set_yticks(range(len(levels)))
            ax.set_yticklabels([td.categoryLabel(spec, level) for level in levels])
            ax.set_ylim(-0.5, max(len(levels) - 0.5, 0.5))
            ax.set_ylabel(spec.label)
        ax.grid(True, alpha=0.3)
        if len(self.logs) > 1:
            ax.legend(loc="upper right", fontsize=8)


def main(argv):
    root = tk.Tk()
    app = ViewerApp(root)
    if len(argv) > 1:
        app.addFiles(argv[1:])
    root.mainloop()


if __name__ == "__main__":
    main(sys.argv)
