# W11 guide: two ESP32 boards, SD card logging, retrospective viewer

Order to do things in. Steps marked **(hardware)** need you at the bench; everything else is already in the repo.

## 0. One-time setup on your PC

1. Install the [Arduino IDE](https://www.arduino.cc/en/software), then add ESP32 support: *File > Preferences > Additional boards manager URLs*, add Espressif's package URL (`https://espressif.github.io/arduino-esp32/package_esp32_index.json`), then *Tools > Board > Boards Manager*, search "esp32", install.
2. Install Python 3, then `pip install pandas matplotlib`.
3. `SD` and `SPI` libraries come with the ESP32 package, nothing else to install.

## 1. Second sensor board with the second ESP32 (hardware)

The classes in this repo are the code from Safa/Trisha. The second board runs the exact same code.

1. Wire the second breadboard like the first one (TCRT5000 analog out to GPIO 34, potentiometer to GPIO 35, e-stop button between GPIO 32 and GND). If you wire different pins, change the three constants at the top of the sketch.
2. In the Arduino IDE make a folder with `telemetry_example.ino` (renamed to match the folder), `SensorReading.h` and `SensorReading.cpp` in it.
3. *Tools > Board > ESP32 Dev Module*, pick the COM port, Upload.
4. *Tools > Serial Monitor* at **115200** baud. You should see lines like `TEMP:24.4,POT:2048,BTN:0,STATUS:OK,ERR:0,TS:184320,CHK:7A` five times a second. Turn the potentiometer and watch `POT` change.

Done when both boards print sensible lines independently.

## 2. SD card logging to CSV (hardware)

Wiring from the slide (ESP32 default SPI pins), per board:

| SD module | ESP32 |
|-----------|-------|
| MISO | GPIO 19 |
| MOSI | GPIO 23 |
| SCK | GPIO 18 |
| CS | GPIO 5 |
| VCC | 3V3 |
| GND | GND |

Match wires by the **labels printed on the module**, not by position in the photo. Power the ESP32 off while wiring.

1. Format the micro SD card as **FAT32** on your PC (the 32 GB card from the photo is fine).
2. Use `telemetry_sd_logger.ino` instead of `telemetry_example.ino`. Set `BOARD_ID` to `"A"` on the first ESP32 and `"B"` on the second.
3. Upload, open the Serial Monitor. Expected first line: `Logging to /A0001.CSV`. If you get `SD card not found`, it is almost always wiring (or the card isn't FAT32).
4. Let it run for 30 seconds, power off, put the card in your PC. You should have `A0001.CSV` with a header row and about 150 data rows.

Not tested on real hardware (I had no board here), so expect to fix a pin or two. The CSV text format is tested.

## 3. File names and timestamps without a clock

**Verdict on "the ESP32 has no clock": not a problem for one board, a real problem for two boards, and a cheap one to solve.**

What the ESP32 does have is `millis()`, a counter of milliseconds since it powered on. What it lacks is the date and time of day. Consequences:

| Situation | Problem? |
|---|---|
| Plot one board's run against time | No. Relative time is all you need. |
| Compare board A with board B | **Yes.** Each counts from its own power-on, so `ms = 15000` on A and `ms = 15000` on B are different moments. |
| Match the log to a video, a GPS track, lap times, "what happened at 14:32" | Yes, unless you record the real start time yourself. |
| Reset or brownout mid-run | The counter restarts at 0. Handled: each boot opens a new file, so old data is never overwritten. |
| Drift between boards over a long run | Minor. ESP32 crystals are typically good to tens of ppm, so two boards might disagree by roughly 0.3 s over an hour at worst (estimate from typical crystal specs, not measured on your boards). |

What the repo does about it:

- **File names**: `A0001.CSV`, `A0002.CSV`... Letter = which ESP32, number = which power-on, picked by looking for the first unused name on the card. No clock needed, and a reset can't overwrite anything.
- **Columns**: every row carries `board`, `session` and `ms` (milliseconds since that boot).
- **Sync wire**: connect GPIO 33 on *both* ESP32s to the same push button (other side to GND). Press it once after both are logging. Each board records its own `millis()` at that instant in the `syncMs` column. The viewer then sets t = 0 to that moment on both boards, which removes the offset between them. Press it again after any reset, because a reset starts a new file with a new counter.
- **Real time of day** (only if you need it): write down the wall-clock time when you press sync. If that turns out to be a pain, a DS3231 RTC module (a few dollars, I2C on GPIO 21/22) gives absolute timestamps; it would add a `unix` column. I did not add it because nothing in the tasks needs it yet. Decide with the team.

## 4. Other ways to visualize CSV files on a PC

**Verdict: pandas + matplotlib.** Free, the checksum checker is already Python, runs the same on Windows/Mac/Linux, and is scriptable for repeatable reports.

| Option | Good | Bad |
|---|---|---|
| **pandas + matplotlib** (chosen) | Free, scriptable, handles any column, interactive zoom/pan window | You write code for anything fancy |
| MATLAB (`readtable` + `plot`) | One-line import, great for signal analysis | Needs a license on every PC; GUIs (App Designer) are more work |
| Excel / Google Sheets | Instant for a quick look | Painful with 18,000 rows per board per hour, no sync alignment, manual unit conversion |
| Plotly/Dash or Streamlit | Nicer interactive web UI | Extra dependencies for little gain on offline files |
| Grafana | Excellent for live dashboards | Overkill for non-live data |

## 5. The viewer (`viewer/`)

```
cd viewer
python makeSampleData.py            # fake logs for boards A and B (no hardware needed)
python telemetryViewer.py sampleData/A0001.CSV sampleData/B0001.CSV
```

Or run `python telemetryViewer.py` and use **Add CSV files...** (select both boards' files together).

- Tick variables on the left to plot them, one chart each. Each loaded file is a colored line.
- Drop-down next to a variable changes its unit (°C/°F/K, %, km/h, mph, m/s, V, A, W, kWh, psi, rpm, g...). The full list is `UNIT_FAMILIES` in `telemetryData.py`.
- Flags and error codes (`btn`, `status`, `err`) are drawn as step charts with readable labels.
- The toolbar under the chart zooms, pans and saves a PNG.
- Press *Align boards on sync pulse* to toggle the alignment. The status bar says whether the boards are actually synchronized.

### Making it work for every variable in the telemetry variables document

I couldn't see that document, so the viewer is driven by `viewer/variables.json`. For each telemetry variable add one entry (the CSV column name, a label, a kind, and for physical quantities a unit family and the unit the ESP32 logs in):

```json
"speedKmh": {"label": "Speed", "kind": "number", "family": "speed", "unit": "km/h"}
```

Columns that are *not* in the file still show up: numbers are plotted as numbers, 0/1 columns as flags, text as categories. They just won't have unit conversion or nice labels until they are listed. If a quantity needs a unit that isn't in `UNIT_FAMILIES`, add one line there.

Tests: `python testTelemetryData.py` (viewer data layer) and `g++ -std=c++11 -Wall -Wextra test_main.cpp SensorReading.cpp -o test && ./test` (C++ side).
