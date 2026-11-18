#!/usr/bin/env python3
"""Read telemetry lines from the ESP32 (over serial/Bluetooth) and log them to a CSV file.

Expected line format (see SensorReading::toLine in SensorReading.cpp):
    TEMP:24.5,POT:512,BTN:0,STATUS:OK,ERR:0,TS:184320,CHK:7A

CHK is optional - lines without it are still accepted, just not checksum-verified.

Usage:
    python3 telemetry_logger.py --port /dev/ttyUSB0 --duration 300 --output sample.csv
    python3 telemetry_logger.py --simulate --duration 300 --output sample.csv   # no hardware needed

How this file works:

1. Parsing - each incoming line looks like:
       TEMP:24.5,POT:512,BTN:0,STATUS:OK,ERR:0,TS:184320,CHK:7A
   LINE_RE (a regex) pulls out temp, pot, button, status, error code,
   timestamp, and the optional checksum.

2. Checksum verification - xor_checksum() recomputes the same XOR-of-bytes
   checksum as telemetryChecksum() in SensorReading.cpp. If it doesn't match
   what the device sent, the line is treated as corrupted and dropped
   (logged to stderr instead of written to the CSV).

3. Derived field - throttle_pct is computed from pot_raw the same way
   Throttle::percent() does on the C++ side (0-100%, clamped).

4. Input source - either:
     - read_serial_lines(): opens a real serial port with pyserial and reads
       lines as the ESP32 sends them, or
     - simulate_lines(): generates fake but correctly-formatted lines locally
       (same 200ms cadence, occasional overheat/e-stop events), so this can
       be tested without a board attached.

5. Main loop - pulls lines from whichever source for --duration seconds,
   writes valid rows to the CSV (one row per reading), and prints a summary
   of good vs. rejected lines at the end.

How to test this yourself in VS Code:

No hardware needed for this part - use --simulate.

1. Open this repo folder in VS Code.
2. Open a terminal (Ctrl+`) in the repo root.
3. Run a short test first (10 seconds, not the full 5 minutes):
       python3 telemetry_logger.py --simulate --duration 10 --output test.csv
4. Open test.csv in VS Code - you should see rows with temp_c, pot_raw,
   throttle_pct, status, etc., roughly 5 rows/sec (50 rows total for 10s).
5. Run the full 5-minute sample when ready:
       python3 telemetry_logger.py --simulate --duration 300 --output sample_telemetry.csv
6. To test against the real ESP32 once wired up: plug it in, check its port
   name (`ls /dev/tty.*` on Mac, Device Manager on Windows for COMx), install
   pyserial if needed (pip3 install pyserial), then:
       python3 telemetry_logger.py --port /dev/tty.usbserial-XXXX --duration 300 --output sample_telemetry.csv

Quick sanity check: run with --duration 5 and eyeball that checksum_ok is
True for every row, and that error_code/status make sense together
(e.g. ERR:3 only appears alongside STATUS:OVERHEAT).
"""
import argparse
import csv
import random
import re
import sys
import time

LINE_RE = re.compile(
    r"TEMP:(?P<temp>-?\d+(?:\.\d+)?),"
    r"POT:(?P<pot>\d+),"
    r"BTN:(?P<btn>[01]),"
    r"STATUS:(?P<status>[A-Z0-9+]+),"
    r"ERR:(?P<err>\d+),"
    r"TS:(?P<ts>\d+)"
    r"(?:,CHK:(?P<chk>[0-9A-Fa-f]{2}))?$"
)

CSV_FIELDS = [
    "recv_time",      # host wall-clock time (UTC, seconds since epoch) when the line arrived
    "device_ts_ms",   # ESP32's millis() value at the moment of the reading
    "temp_c",
    "pot_raw",
    "throttle_pct",
    "button",
    "status",
    "error_code",
    "checksum_ok",    # True / False / "" (no checksum present)
    "raw_line",
]

ADC_MAX = 4095


def xor_checksum(s: str) -> int:
    """Matches telemetryChecksum() in SensorReading.cpp: XOR of every byte."""
    c = 0
    for ch in s.encode("ascii", errors="replace"):
        c ^= ch
    return c


def parse_line(line: str):
    """Parse one telemetry line into a dict of CSV fields, or None if it doesn't match."""
    line = line.strip()
    m = LINE_RE.match(line)
    if not m:
        return None

    pot_raw = int(m.group("pot"))
    throttle_pct = max(0.0, min(100.0, 100.0 * pot_raw / ADC_MAX))

    checksum_ok = ""
    chk = m.group("chk")
    if chk is not None:
        body_end = m.start("chk") - len(",CHK:")
        body = line[:body_end]
        checksum_ok = xor_checksum(body) == int(chk, 16)

    return {
        "recv_time": time.time(),
        "device_ts_ms": int(m.group("ts")),
        "temp_c": float(m.group("temp")),
        "pot_raw": pot_raw,
        "throttle_pct": round(throttle_pct, 1),
        "button": int(m.group("btn")),
        "status": m.group("status"),
        "error_code": int(m.group("err")),
        "checksum_ok": checksum_ok,
        "raw_line": line,
    }


def read_serial_lines(port: str, baud: int):
    """Yields decoded lines from a serial port. Imports pyserial lazily so --simulate
    doesn't require it to be installed."""
    import serial  # pyserial

    with serial.Serial(port, baud, timeout=1) as ser:
        # Send a one-time clock sync so device_ts_ms (the ESP32's millis(), i.e. time
        # since boot) can later be lined up with real wall-clock time. This only
        # happens once at connection, not on every reading.
        # NOTE: the exact wire format (SYNC:<unix_time> vs. bare number, terminator,
        # etc.) still needs to be agreed with the firmware side, and the ESP32 sketch
        # doesn't read incoming serial data yet - so this is sent but currently ignored
        # until that firmware support exists.
        sync_message = f"SYNC:{int(time.time())}\n"
        ser.write(sync_message.encode("ascii"))

        while True:
            raw = ser.readline()
            if not raw:
                continue  # read timeout, no data yet - keep waiting
            yield raw.decode("ascii", errors="replace")


def simulate_lines():
    """Generates fake telemetry lines locally, for testing without an ESP32 attached."""
    ts = 0
    overheating = False
    estop = False
    while True:
        ts += 200  # matches the 200ms / 5Hz period in telemetry_example.ino
        temp = random.uniform(20.0, 35.0)
        if random.random() < 0.01:
            overheating = not overheating
        if overheating:
            temp = random.uniform(60.0, 65.0)
        if random.random() < 0.002:
            estop = True

        pot = random.randint(0, ADC_MAX)
        btn = 1 if estop and random.random() < 0.3 else 0

        flags = []
        err = 0
        if overheating:
            flags.append("OVERHEAT")
            err = 3
        if estop:
            flags.append("ESTOP")
            err = 4
        status = "+".join(flags) if flags else "OK"

        body = f"TEMP:{temp:.1f},POT:{pot},BTN:{btn},STATUS:{status},ERR:{err},TS:{ts}"
        chk = xor_checksum(body)
        yield f"{body},CHK:{chk:02X}"
        time.sleep(0.2)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", help="Serial port, e.g. /dev/tty.usbserial-XXXX or COM3")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--duration", type=float, default=300, help="Seconds to record (default 300 = 5 min)")
    ap.add_argument("--output", default="telemetry_log.csv")
    ap.add_argument("--simulate", action="store_true", help="Generate fake data instead of reading hardware")
    args = ap.parse_args()

    if not args.simulate and not args.port:
        ap.error("--port is required unless --simulate is set")

    source = simulate_lines() if args.simulate else read_serial_lines(args.port, args.baud)

    start = time.time()
    good, bad = 0, 0

    with open(args.output, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()

        print(f"Recording to {args.output} for {args.duration:.0f}s "
              f"({'simulated' if args.simulate else args.port}) ...")

        try:
            for line in source:
                if time.time() - start >= args.duration:
                    break

                row = parse_line(line)
                if row is None:
                    bad += 1
                    print(f"  [skip] malformed line: {line!r}", file=sys.stderr)
                    continue

                if row["checksum_ok"] is False:
                    bad += 1
                    print(f"  [skip] checksum mismatch: {line!r}", file=sys.stderr)
                    continue

                writer.writerow(row)
                good += 1
        except KeyboardInterrupt:
            print("\nStopped early by user.")

    elapsed = time.time() - start
    print(f"Done. {good} rows written, {bad} lines rejected, {elapsed:.0f}s elapsed -> {args.output}")


if __name__ == "__main__":
    main()
