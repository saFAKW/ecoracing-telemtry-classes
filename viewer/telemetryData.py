"""Loading + unit conversion for the EcoRacing SD card CSV logs (no GUI code in here, so it is easy to test).

Typical use:
    config = loadConfig()
    logs = [loadLog(p) for p in paths]
    timeAxes, usedSync = computeTimeAxes(logs)
    specs = buildVariableSpecs(logs, config)
"""
import json
import os
from dataclasses import dataclass, field

import pandas as pd

DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "variables.json")

# ---- units ----
# Each family has a base unit. For every unit: value in base = value * scale + offset.
# Adding a unit = adding one line here. (Family names are what you put in variables.json)
UNIT_FAMILIES = {
    "temperature":  {"C": (1.0, 0.0), "F": (5.0 / 9.0, -32.0 * 5.0 / 9.0), "K": (1.0, -273.15)},
    "speed":        {"m/s": (1.0, 0.0), "km/h": (1 / 3.6, 0.0), "mph": (0.44704, 0.0)},
    "distance":     {"m": (1.0, 0.0), "km": (1000.0, 0.0), "mi": (1609.344, 0.0), "ft": (0.3048, 0.0)},
    "voltage":      {"V": (1.0, 0.0), "mV": (0.001, 0.0)},
    "current":      {"A": (1.0, 0.0), "mA": (0.001, 0.0)},
    "power":        {"W": (1.0, 0.0), "kW": (1000.0, 0.0)},
    "energy":       {"J": (1.0, 0.0), "Wh": (3600.0, 0.0), "kWh": (3.6e6, 0.0)},
    "pressure":     {"Pa": (1.0, 0.0), "kPa": (1000.0, 0.0), "bar": (1e5, 0.0), "psi": (6894.757, 0.0)},
    "angle":        {"deg": (1.0, 0.0), "rad": (180.0 / 3.141592653589793, 0.0)},
    "rotation":     {"rpm": (1.0, 0.0), "rad/s": (60.0 / (2 * 3.141592653589793), 0.0)},
    "percent":      {"%": (1.0, 0.0), "fraction": (100.0, 0.0)},
    "time":         {"s": (1.0, 0.0), "ms": (0.001, 0.0), "min": (60.0, 0.0)},
    "acceleration": {"m/s2": (1.0, 0.0), "g": (9.80665, 0.0)},
}


def convertUnits(values, family, fromUnit, toUnit):
    """Converts a number or pandas Series between two units of the same family."""
    if fromUnit == toUnit:
        return values
    units = UNIT_FAMILIES[family]
    fromScale, fromOffset = units[fromUnit]
    toScale, toOffset = units[toUnit]
    baseValues = values * fromScale + fromOffset
    return (baseValues - toOffset) / toScale


# ---- config ----
def loadConfig(path=DEFAULT_CONFIG_PATH):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


@dataclass
class VariableSpec:
    name: str                       # CSV column name
    label: str                      # nicer name for the UI
    kind: str                       # "number", "boolean" or "category"
    family: str = ""                # unit family ("" = no conversion possible)
    unit: str = ""                  # unit the data is logged in
    categories: dict = field(default_factory=dict)   # raw value (as text) -> label

    def unitChoices(self):
        return list(UNIT_FAMILIES[self.family].keys()) if self.family in UNIT_FAMILIES else []


# ---- loading ----
@dataclass
class Log:
    path: str
    board: str
    session: str
    df: pd.DataFrame
    syncMs: float = None            # millis() of the shared sync pulse, None if this log never saw one

    @property
    def label(self):
        return "%s (%s)" % (self.board, os.path.basename(self.path))


def loadLog(path):
    # on_bad_lines="skip" + numeric coercion: if the power was cut mid-write the last line can be cut short,
    # and we'd rather lose that one row than the whole file
    df = pd.read_csv(path, comment="#", skipinitialspace=True, on_bad_lines="skip")
    df.columns = [c.strip() for c in df.columns]
    if "ms" not in df.columns:
        raise ValueError("%s has no 'ms' column - is it a telemetry CSV?" % os.path.basename(path))
    df["ms"] = pd.to_numeric(df["ms"], errors="coerce")
    df = df.dropna(subset=["ms"]).reset_index(drop=True)
    if df.empty:
        raise ValueError("%s has a header but no data rows" % os.path.basename(path))

    board = str(df["board"].iloc[0]) if "board" in df.columns else os.path.splitext(os.path.basename(path))[0]
    session = str(df["session"].iloc[0]) if "session" in df.columns else "?"

    syncMs = None
    if "syncMs" in df.columns:
        syncValues = pd.to_numeric(df["syncMs"], errors="coerce").dropna()
        if not syncValues.empty:
            syncMs = float(syncValues.iloc[0])
    return Log(path=path, board=board, session=session, df=df, syncMs=syncMs)


def computeTimeAxes(logs, useSync=True):
    """Returns (list of time-in-seconds Series, whether the logs were aligned on the sync pulse).

    Each ESP32 counts millis() from its own power-on, so two boards can't be compared directly.
    If every log saw the sync pulse, t = 0 is that pulse. Otherwise t = 0 is each log's first row
    (only roughly aligned - you'd be assuming both boards were switched on at the same moment)."""
    aligned = useSync and len(logs) > 0 and all(log.syncMs is not None for log in logs)
    axes = []
    for log in logs:
        zeroMs = log.syncMs if aligned else log.df["ms"].iloc[0]
        axes.append((log.df["ms"] - zeroMs) / 1000.0)
    return axes, aligned


# ---- variables ----
def buildVariableSpecs(logs, config):
    """One VariableSpec per CSV column found in any log (minus the ignored bookkeeping columns).
    Columns that are in variables.json use that info; unknown ones are guessed from their contents."""
    known = config.get("variables", {})
    ignored = set(config.get("ignore", []))
    names = []
    for log in logs:
        for col in log.df.columns:
            if col not in ignored and col not in names:
                names.append(col)

    specs = []
    for name in names:
        info = known.get(name)
        if info is not None:
            specs.append(VariableSpec(
                name=name,
                label=info.get("label", name),
                kind=info.get("kind", "number"),
                family=info.get("family", ""),
                unit=info.get("unit", ""),
                categories=dict(info.get("categories", {})),
            ))
        else:
            specs.append(VariableSpec(name=name, label=name, kind=guessKind(logs, name)))
    return specs


def guessKind(logs, name):
    values = pd.concat([log.df[name] for log in logs if name in log.df.columns], ignore_index=True).dropna()
    numeric = pd.to_numeric(values, errors="coerce")
    if numeric.isna().any():
        return "category"
    if set(numeric.unique()) <= {0, 1}:
        return "boolean"
    return "number"


def numericValues(log, spec, targetUnit=None):
    """The column as floats, converted to targetUnit if the variable has a unit family."""
    values = pd.to_numeric(log.df[spec.name], errors="coerce")
    if targetUnit and spec.family in UNIT_FAMILIES and targetUnit != spec.unit:
        values = convertUnits(values, spec.family, spec.unit, targetUnit)
    return values


def categoryLevels(logs, spec):
    """Ordered list of the distinct values (as text) of a category/boolean variable across all logs.
    Values listed in variables.json come first, in the order given, so the y axis reads sensibly."""
    present = []
    for log in logs:
        if spec.name in log.df.columns:
            for value in log.df[spec.name].dropna().unique():
                text = cleanCategory(value)
                if text not in present:
                    present.append(text)
    ordered = [c for c in spec.categories if c in present]
    ordered += sorted((c for c in present if c not in ordered), key=lambda c: (len(c), c))
    return ordered


def cleanCategory(value):
    """1.0 -> "1" so numeric codes line up with the keys in variables.json."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def categoryLabel(spec, level):
    return spec.categories.get(level, level)
