// Sketch: log every reading to a CSV file on the SD card (no Bluetooth/PC needed while running)
// Put SensorReading.h and SensorReading.cpp in the same folder as this file.
//
// SD card module wiring (ESP32 default SPI pins):
//   MISO -> GPIO 19    MOSI -> GPIO 23    SCK -> GPIO 18    CS -> GPIO 5
//   VCC  -> 3V3        GND  -> GND
// The card must be formatted FAT32.
#include <SPI.h>
#include <SD.h>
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
    if (millis() - lastSend < PERIOD_MS) return;
    lastSend = millis();

    SensorReading r(analogRead(TEMP_PIN), analogRead(POT_PIN),
                    digitalRead(BTN_PIN) == LOW, millis(), 4095);
    monitor.apply(r);

    char line[96];
    if (r.toLine(line, sizeof(line))) Serial.println(line);   // same text as before, handy for debugging

    if (sdOk) {
        char row[128];
        if (r.toCsv(row, sizeof(row), BOARD_ID, session, syncAtMs)) {
            logFile.println(row);
            logFile.flush();   // flush every row so pulling the power doesn't lose the last few seconds
        }
    }
}
