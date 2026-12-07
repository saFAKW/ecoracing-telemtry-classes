// Sketch: log every reading to a CSV file on the SD card (no Bluetooth/PC needed while running)
// Put SensorReading.h and SensorReading.cpp in the same folder as this file.
//
// SD card module wiring (ESP32 default SPI pins):
//   MISO -> GPIO 19    MOSI -> GPIO 23    SCK -> GPIO 18    CS -> GPIO 5
//   VCC  -> 3V3        GND  -> GND
// The card must be formatted FAT32.
//
// Optional GPS module (GT-U7 / NEO-6M style) adds lat, lon and utc (real time of day) columns:
//   GPS TXD -> GPIO 16 (RX2)    GPS RXD -> GPIO 17 (TX2)    GPS VCC -> 5V or 3V3    GPS GND -> GND
// Needs the "TinyGPSPlus" library (Arduino IDE: Sketch > Include Library > Manage Libraries).
// With no GPS connected, or no satellites yet, those three columns are simply left empty.
#include <SPI.h>
#include <SD.h>
#include <TinyGPSPlus.h>
#include "SensorReading.h"

// ---- change these per board ----
const char* BOARD_ID = "A";   // use "B" on the second ESP32 so the files and rows can be told apart

const int TEMP_PIN = 34;   // TCRT5000 analog out (change to whatever you actually wired it to!)
const int POT_PIN  = 35;   // potentiometer
const int BTN_PIN  = 32;   // emergency stop button (other leg goes to GND)
const int SD_CS    = 5;    // SD card chip select
// Sync wire: connect this pin on BOTH ESP32s to the same push button (other side of the button to GND).
// Pressing it once while both are logging gives both files a shared "time zero" (see docs/W11_GUIDE.md)
const int SYNC_PIN = 33;

// ---- GPS ----
const int gpsRxPin = 16;                 // ESP32 RX2: connects to the GPS module's TXD
const int gpsTxPin = 17;                 // ESP32 TX2: connects to the GPS module's RXD
const unsigned long gpsBaud = 9600;      // factory speed of these modules
const unsigned long maxFixAgeMs = 3000;  // a fix older than this counts as lost (module sends one every second)
TinyGPSPlus gps;

StatusMonitor monitor;
unsigned long lastSend = 0;
const unsigned long PERIOD_MS = 200;   // 5 readings per second

File logFile;
uint16_t session = 0;
bool sdOk = false;

// volatile because it is changed inside an interrupt. 0 means "no sync pulse yet"
volatile uint32_t syncAtMs = 0;
void IRAM_ATTR onSync() {
    if (syncAtMs == 0) syncAtMs = millis();   // only keep the first press
}

// copies the newest GPS data into a GpsFix. Anything that is missing or stale stays "not valid",
// which makes toCsv() leave that cell empty rather than log an old position as if it were current.
GpsFix currentGpsFix() {
    GpsFix fix;
    if (gps.location.isValid() && gps.location.age() < maxFixAgeMs) {
        fix.locationValid = true;
        fix.latitude = gps.location.lat();
        fix.longitude = gps.location.lng();
    }
    // Before the first fix some modules report a made-up date (1980, 2000...), so a year before
    // 2024 is treated as "no time yet".
    if (gps.date.isValid() && gps.time.isValid() && gps.time.age() < maxFixAgeMs && gps.date.year() >= 2024) {
        fix.timeValid = true;
        fix.year = gps.date.year();
        fix.month = gps.date.month();
        fix.day = gps.date.day();
        fix.hour = gps.time.hour();
        fix.minute = gps.time.minute();
        fix.second = gps.time.second();
    }
    return fix;
}

// finds the first file name that doesn't exist yet: /A0001.CSV, /A0002.CSV ...
// Every boot gets a new number, so a reset in the middle of a run never overwrites old data.
// (8.3 file names - 8 letters + .CSV - because the SD library handles these short names most reliably)
bool openNewLogFile() {
    char path[24];
    for (uint16_t i = 1; i < 10000; ++i) {
        snprintf(path, sizeof(path), "/%s%04u.CSV", BOARD_ID, (unsigned)i);
        if (!SD.exists(path)) {
            session = i;
            logFile = SD.open(path, FILE_WRITE);
            if (!logFile) return false;
            logFile.println(SensorReading::csvHeader());
            logFile.flush();
            Serial.print("Logging to ");
            Serial.println(path);
            return true;
        }
    }
    return false;   // 9999 files already, card is full of logs
}

void setup() {
    Serial.begin(115200);
    Serial2.setRxBufferSize(1024);   // bigger than the default so GPS text isn't lost while the SD card is busy (must come before begin)
    Serial2.begin(gpsBaud, SERIAL_8N1, gpsRxPin, gpsTxPin);
    pinMode(BTN_PIN, INPUT_PULLUP);
    pinMode(SYNC_PIN, INPUT_PULLUP);
    attachInterrupt(digitalPinToInterrupt(SYNC_PIN), onSync, FALLING);   // runs onSync when the button is pressed

    if (!SD.begin(SD_CS)) {
        Serial.println("SD card not found - check wiring/format. Still printing to Serial only.");
        return;   // sdOk stays false and loop() carries on without logging
    }
    sdOk = openNewLogFile();
    if (!sdOk) Serial.println("Could not create log file.");
}

void loop() {
    // feed the GPS parser on every pass, before the 200 ms gate below, so no characters pile up
    while (Serial2.available()) gps.encode(Serial2.read());

    if (millis() - lastSend < PERIOD_MS) return;
    lastSend = millis();

    SensorReading r(analogRead(TEMP_PIN), analogRead(POT_PIN),
                    digitalRead(BTN_PIN) == LOW, millis(), 4095);
    monitor.apply(r);

    char line[96];
    if (r.toLine(line, sizeof(line))) Serial.println(line);   // same text as before, handy for debugging

    if (sdOk) {
        char row[192];
        GpsFix fix = currentGpsFix();
        if (r.toCsv(row, sizeof(row), BOARD_ID, session, syncAtMs, &fix)) {
            logFile.println(row);
            logFile.flush();   // flush every row so pulling the power doesn't lose the last few seconds
        }
    }
}
