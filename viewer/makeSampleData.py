"""Writes two fake SD card logs (board A and board B) so the viewer can be tried without any hardware.

    python makeSampleData.py            # writes sampleData/A0001.CSV and sampleData/B0001.CSV

The two boards "power on" at different moments (their ms counters start at different offsets) and the
sync button is pressed 8 s after A booted and 3.5 s after B booted - exactly the situation on the real
cars, so you can check that the viewer lines them up.
"""
import math
import os
import sys
from datetime import datetime, timedelta, timezone

HEADER = "board,session,ms,tempC,potRaw,throttlePct,btn,status,err,syncMs,lat,lon,utc"
PERIOD_MS = 200
GPS_FIX_AFTER_S = 20          # the fake GPS finds satellites this long after boot (cells are empty before that)
START_LAT, START_LON = 25.761680, -80.191790          # a made-up starting point; the car then drives a small loop
UTC_AT_BOOT = datetime(2026, 12, 7, 18, 40, 0, tzinfo=timezone.utc)
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sampleData")


def statusFor(tempC, estop):
    names = []
    if tempC >= 60:
        names.append("OVERHEAT")
    if estop:
        names.append("ESTOP")
    return "+".join(names) if names else "OK", (4 if estop else 3 if tempC >= 60 else 0)


def gpsCells(runSeconds, hasGps):
    """lat, lon and utc cells like the ESP32 writes them: empty until the GPS has a fix, whole seconds for utc."""
    if not hasGps or runSeconds < GPS_FIX_AFTER_S:
        return ",,"
    angle = runSeconds / 30.0
    lat = START_LAT + 0.0008 * math.sin(angle)
    lon = START_LON + 0.0008 * (1 - math.cos(angle))
    utc = (UTC_AT_BOOT + timedelta(seconds=int(runSeconds))).strftime("%Y-%m-%dT%H:%M:%SZ")
    return "%.6f,%.6f,%s" % (lat, lon, utc)


def writeLog(board, bootOffsetMs, syncAtMs, tempPhase, estopFromS=None, hasGps=True):
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, "%s0001.CSV" % board)
    with open(path, "w", encoding="utf-8") as f:
        f.write(HEADER + "\n")
        for i in range(600):                      # 120 s of data at 5 Hz
            ms = bootOffsetMs + i * PERIOD_MS
            runSeconds = (ms - bootOffsetMs) / 1000.0
            tempC = 35 + 30 * math.sin((runSeconds + tempPhase) / 20.0) ** 2 + 0.3 * math.sin(runSeconds * 7)
            potRaw = int(2048 + 1800 * math.sin(runSeconds / 6.0))
            estop = estopFromS is not None and runSeconds >= estopFromS
            throttlePct = 0.0 if estop else 100.0 * potRaw / 4095
            status, err = statusFor(tempC, estop)
            btn = 1 if estop and runSeconds < estopFromS + 0.4 else 0
            sync = str(bootOffsetMs + syncAtMs) if ms >= bootOffsetMs + syncAtMs else ""
            f.write("%s,1,%d,%.1f,%d,%.1f,%d,%s,%d,%s,%s\n" % (board, ms, tempC, potRaw, throttlePct, btn, status, err,
                                                              sync, gpsCells(runSeconds, hasGps)))
    return path


if __name__ == "__main__":
    print(writeLog("A", bootOffsetMs=15000, syncAtMs=8000, tempPhase=0))
    print(writeLog("B", bootOffsetMs=42000, syncAtMs=3500, tempPhase=10, estopFromS=95, hasGps=False))   # B has no GPS: empty cells
    sys.exit(0)
