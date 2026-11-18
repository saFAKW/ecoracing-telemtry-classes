#include <Arduino.h>
#include "SensorReading.h"

const int TEMP_PIN = 35; 
const int POT_PIN = 34; 
const int BTN_PIN = 33; 
const int LDR_PIN = 32; //light

StatusMonitor statusMonitor;
unsigned long lastSend = 0;
const unsigned long PERIOD_MS = 200;  // 200 ms between readings = 5 per second (5 Hz)

unsigned long syncUnixTime = 0; //Unix time at moment of sync
unsigned long syncMillis = 0; //what millis() reads at that same moment
bool timeSynced = false;

//called once after the Python sync message arrives
void storeTime(unsigned long unixTimeFromPC){
  syncUnixTime = unixTimeFromPC;
  syncMillis = millis();
  timeSynced = true;
}

unsigned long getCurrentUnixTime() {
  if(!timeSynced) {
    return 0;
  }
  return syncUnixTime + (millis() - syncMillis) / 1000;
}

void checkForTimeSync() {
  if(Serial.available()) {
    String line = Serial.readStringUntil('\n');
    if(line.startsWith("SYNC:")){
      String timeString = line.substring(5);
      long timeValue = timeString.toInt();
      storeTime(timeValue);
    }
  }
}

void setup() {
  Serial.begin(115200); //baud rate
  pinMode(BTN_PIN, INPUT_PULLUP);  //button 
}

void loop() {

  checkForTimeSync();

  if(millis() - lastSend < PERIOD_MS) return;
  lastSend = millis();

  int tempRaw = analogRead(TEMP_PIN);
  int potRaw = analogRead(POT_PIN);
  bool buttonPressed = (digitalRead(BTN_PIN) == LOW); 
  int ldrRaw = analogRead(LDR_PIN);

  //CHANGE SENSOR READING TO REFLECT LDR
  SensorReading reading(tempRaw, potRaw, buttonPressed, millis(), 4095);
  statusMonitor.apply(reading);

  char line[96];
  if (reading.toLine(line, sizeof(line))) {
    Serial.println(line);
  }
}