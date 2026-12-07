// GPS wiring check. Upload this on its own (no SD card or SensorReading files needed), open the
// Serial Monitor at 115200 baud and carry the board next to a window or outside.
//
//   GPS TXD -> GPIO 16 (RX2)    GPS RXD -> GPIO 17 (TX2)    GPS VCC -> 5V or 3V3    GPS GND -> GND
//
// Needs the "TinyGPSPlus" library (Sketch > Include Library > Manage Libraries).
//
// How to read the output (one line per second):
//   chars counting up   -> wiring is right, the module is talking to the ESP32
//   chars stays 0       -> TX and RX swapped, or the module has no power
//   "no fix yet"        -> normal until the module sees satellites (a few minutes outdoors, rarely works indoors)
//   lat / lon / UTC     -> it works
#include <TinyGPSPlus.h>

TinyGPSPlus gps;
const int gpsRxPin = 16;   // ESP32 RX2, connects to the GPS module's TXD
const int gpsTxPin = 17;   // ESP32 TX2, connects to the GPS module's RXD
unsigned long lastPrintMs = 0;

void setup() {
    Serial.begin(115200);
    Serial2.begin(9600, SERIAL_8N1, gpsRxPin, gpsTxPin);   // these modules talk at 9600 baud
}

void loop() {
    while (Serial2.available()) gps.encode(Serial2.read());

    if (millis() - lastPrintMs < 1000) return;
    lastPrintMs = millis();

    Serial.printf("chars:%lu sats:%d ", (unsigned long)gps.charsProcessed(), (int)gps.satellites.value());
    if (gps.location.isValid()) {
        Serial.printf("lat:%.6f lon:%.6f ", gps.location.lat(), gps.location.lng());
    } else {
        Serial.print("no fix yet ");
    }
    if (gps.date.isValid() && gps.time.isValid()) {
        Serial.printf("UTC %04d-%02d-%02d %02d:%02d:%02d",
                      gps.date.year(), gps.date.month(), gps.date.day(),
                      gps.time.hour(), gps.time.minute(), gps.time.second());
    }
    Serial.println();
}
