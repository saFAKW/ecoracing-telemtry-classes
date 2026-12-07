# ecoracing-telemtry-class

C++ classes for the EcoRacing telemetry mock setup (ESP32 + mock sensors). They read raw sensor values, convert them, add status flags and error codes, and format each reading as a single line of text to send over Bluetooth.

The code has no Arduino dependencies, so it compiles on a laptop as well as on the ESP32.

## W11 additions

- `telemetry_sd_logger.ino` logs every reading to a CSV file on an SD card (`SensorReading::toCsv`).
- `viewer/` is a PC tool for looking at those CSV files afterwards (variable picker, unit conversion, two-board alignment).
- `docs/W11_GUIDE.md` has the wiring, the step-by-step, and the assessment of the missing clock.
- With a GPS module connected (see `docs/W11_GUIDE.md`, section 3b) each CSV row also gets `lat`, `lon` and `utc` columns.
- `gps_test/gps_test.ino` is a small sketch for checking the GPS wiring on its own.
