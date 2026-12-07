"""Run with:  python -m pytest testTelemetryData.py   (or just: python testTelemetryData.py)"""
import os
import tempfile

import telemetryData as td
import makeSampleData


def writeTemp(text):
    handle, path = tempfile.mkstemp(suffix=".CSV")
    with os.fdopen(handle, "w") as f:
        f.write(text)
    return path


def testUnitConversions():
    assert abs(td.convertUnits(25.0, "temperature", "C", "F") - 77.0) < 1e-9
    assert abs(td.convertUnits(25.0, "temperature", "C", "K") - 298.15) < 1e-9
    assert abs(td.convertUnits(77.0, "temperature", "F", "C") - 25.0) < 1e-9
    assert abs(td.convertUnits(36.0, "speed", "km/h", "m/s") - 10.0) < 1e-9
    assert abs(td.convertUnits(10.0, "speed", "m/s", "mph") - 22.369362920544) < 1e-6
    assert abs(td.convertUnits(50.0, "percent", "%", "fraction") - 0.5) < 1e-9
    assert abs(td.convertUnits(1.0, "energy", "kWh", "Wh") - 1000.0) < 1e-9
    # every unit of every family must round-trip through the base unit
    for family, units in td.UNIT_FAMILIES.items():
        for a in units:
            for b in units:
                there = td.convertUnits(12.5, family, a, b)
                back = td.convertUnits(there, family, b, a)
                assert abs(back - 12.5) < 1e-9, (family, a, b)


def testSyncAlignment():
    pathA = makeSampleData.writeLog("A", bootOffsetMs=15000, syncAtMs=8000, tempPhase=0)
    pathB = makeSampleData.writeLog("B", bootOffsetMs=42000, syncAtMs=3500, tempPhase=10, estopFromS=95)
    logs = [td.loadLog(pathA), td.loadLog(pathB)]
    assert [l.board for l in logs] == ["A", "B"]
    axes, aligned = td.computeTimeAxes(logs)
    assert aligned
    # the sync pulse can fall between two 200 ms sample rows, so the nearest row is within half a period of t = 0
    for log, axis in zip(logs, axes):
        assert abs(axis[(log.df["ms"] - log.syncMs).abs().idxmin()]) <= 0.1 + 1e-9
    # and the same physical moment must now have (nearly) the same t on both boards
    assert abs(logs[0].syncMs - 23000) < 1e-9 and abs(logs[1].syncMs - 45500) < 1e-9
    # without sync each log just starts at 0 from its own first row
    axes, aligned = td.computeTimeAxes(logs, useSync=False)
    assert not aligned and axes[0].iloc[0] == 0 and axes[1].iloc[0] == 0


def testVariableSpecsAndGuessing():
    path = writeTemp("board,session,ms,tempC,mystery,flag,note,syncMs\n"
                     "A,1,100,20.0,5.5,0,hello,\n"
                     "A,1,300,21.0,6.5,1,world,\n")
    log = td.loadLog(path)
    specs = {s.name: s for s in td.buildVariableSpecs([log], td.loadConfig())}
    assert "ms" not in specs and "board" not in specs and "syncMs" not in specs
    assert specs["tempC"].family == "temperature"              # known from variables.json
    assert specs["mystery"].kind == "number"                   # guessed
    assert specs["flag"].kind == "boolean"                     # only 0/1
    assert specs["note"].kind == "category"                    # text
    assert td.computeTimeAxes([log])[1] is False               # no sync pulse in this file
    os.remove(path)


def testGpsColumns():
    pathA = makeSampleData.writeLog("A", bootOffsetMs=15000, syncAtMs=8000, tempPhase=0)                 # has a GPS
    pathB = makeSampleData.writeLog("B", bootOffsetMs=42000, syncAtMs=3500, tempPhase=10, hasGps=False)  # no GPS
    logA, logB = td.loadLog(pathA), td.loadLog(pathB)
    for log in (logA, logB):
        assert list(log.df.columns[-3:]) == ["lat", "lon", "utc"]
    # before the fake fix the cells are empty, after it lat/lon are real numbers and utc is a timestamp
    assert logA.df["lat"].iloc[:50].isna().all() and logA.df["utc"].iloc[:50].isna().all()
    assert logA.df["lat"].iloc[-1] > 25.7 and logA.df["lon"].iloc[-1] < -80.1
    assert logA.df["utc"].iloc[-1].endswith("Z") and logA.df["utc"].iloc[-1].startswith("2026-12-07T")
    assert logB.df["lat"].isna().all() and logB.df["utc"].isna().all()
    specs = {s.name: s for s in td.buildVariableSpecs([logA, logB], td.loadConfig())}
    assert "utc" not in specs                                    # text timestamp, not something you plot
    assert specs["lat"].kind == "number" and specs["lat"].unit == "deg"
    assert specs["lon"].family == "angle"
    assert td.numericValues(logA, specs["lat"]).dropna().iloc[0] > 25.7
    assert abs(td.numericValues(logA, specs["lat"], "rad").dropna().iloc[0] * 180 / 3.141592653589793
               - td.numericValues(logA, specs["lat"]).dropna().iloc[0]) < 1e-9    # degrees <-> radians works
    # older 10-column logs (from before the GPS columns existed) still load
    path = writeTemp("board,session,ms,tempC,syncMs\nA,1,100,20.0,\nA,1,300,21.0,\n")
    assert len(td.loadLog(path).df) == 2
    for p in (pathA, pathB, path):
        os.remove(p)


def testTruncatedLastLineIsSurvived():
    # simulates the power being cut halfway through writing a row
    path = writeTemp("board,session,ms,tempC,syncMs\nA,1,100,20.0,\nA,1,300,21.0,\nA,1,5")
    log = td.loadLog(path)
    assert len(log.df) == 3 and log.df["ms"].iloc[-1] == 5   # kept; harmless unless you look at the last point
    os.remove(path)


def testCategoryLevelsOrderAndLabels():
    path = writeTemp("board,session,ms,err\nA,1,100,0\nA,1,300,3\nA,1,500,4\n")
    log = td.loadLog(path)
    spec = [s for s in td.buildVariableSpecs([log], td.loadConfig()) if s.name == "err"][0]
    levels = td.categoryLevels([log], spec)
    assert levels == ["0", "3", "4"]
    assert td.categoryLabel(spec, "3") == "OVERHEAT"
    os.remove(path)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test") and callable(fn):
            fn()
            print("ok", name)
