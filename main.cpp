#include <Arduino.h>
#include <SensorReading.h>

const int TEMP_PIN = 35; 
const int POT_PIN = 34; 
const int BTN_PIN = 33; 
// ldr pin = 32

StatusMonitor statusMonitor;
unsigned long lastSend = 0;
const unsigned long PERIOD_MS = 200;  // 200 ms between readings = 5 per second (5 Hz)


void setup() {
  Serial.begin(115200); //baud rate
  pinMode(BTN_PIN, INPUT_PULLUP);  //button 
}

void loop() {

  if(millis() - lastSend < PERIOD_MS) return;
  lastSend = millis();

  int tempRaw = analogRead(TEMP_PIN);
  int potRaw = analogRead(POT_PIN);
  bool buttonPressed = (digitalRead(BTN_PIN) == LOW); 

  SensorReading reading(tempRaw, potRaw, buttonPressed, millis(), 4095);
  statusMonitor.apply(reading);

  char line[96];
  if (reading.toLine(line, sizeof(line))) {
    Serial.println(line);
  }
}