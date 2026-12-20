/*
 * HelioFarm firmware — autonomous solar-tracking + smart irrigation node
 * Author: Puneet Singh (Shiv Nadar University, ECE)
 * License: MIT
 *
 * Hardware:
 *   LDR east  -> A0    LDR west -> A1    Soil moisture -> A2
 *   Battery voltage divider -> A3
 *   Servo (panel tilt) -> D9
 *   Relay (pump)       -> D7
 *   Status LED         -> D13
 *
 * Behaviour:
 *   - Single-axis solar tracking: compares east/west LDRs, moves the
 *     servo only when the difference exceeds a deadband (anti-jitter,
 *     saves servo wear and energy). Parks flat at night.
 *   - Irrigation with hysteresis: pump ON below DRY_THRESHOLD %,
 *     OFF above WET_THRESHOLD %, hard safety cutoff after
 *     MAX_PUMP_MS, and a low-battery guard.
 *   - Telemetry over Serial at 9600 baud, one CSV line per second:
 *       t_ms,ldr_e,ldr_w,servo_deg,soil_pct,battery_v,pump_on
 *     The Python digital twin (../simulator) mirrors these constants.
 */

#include <Servo.h>

const int PIN_LDR_EAST = A0;
const int PIN_LDR_WEST = A1;
const int PIN_SOIL     = A2;
const int PIN_BATT     = A3;
const int PIN_SERVO    = 9;
const int PIN_RELAY    = 7;
const int PIN_LED      = 13;

// --- tuning constants (keep in sync with simulator/heliofarm_sim.py) ---
const int   LDR_DEADBAND        = 40;     // ADC counts, anti-jitter
const int   SERVO_MIN_DEG       = 30;     // east limit  (-60 deg tilt)
const int   SERVO_MAX_DEG       = 150;    // west limit  (+60 deg tilt)
const int   SERVO_PARK_DEG      = 90;     // flat at night
const int   NIGHT_LDR_THRESHOLD = 60;     // below this on both LDRs = night
const float DRY_THRESHOLD_PCT   = 30.0;
const float WET_THRESHOLD_PCT   = 55.0;
const unsigned long MAX_PUMP_MS = 20UL * 60UL * 1000UL;  // 20 min cutoff
const float MIN_BATTERY_V       = 11.4;   // ~20% SoC guard for 12 V pack
// Soil sensor calibration (measure yours: dry air / glass of water)
const int SOIL_ADC_DRY = 820;
const int SOIL_ADC_WET = 380;
// Battery divider: 100k / 27k -> Vbatt = Vadc * (127/27)
const float BATT_DIVIDER_RATIO = 127.0 / 27.0;

Servo panelServo;
int servoDeg = SERVO_PARK_DEG;
bool pumpOn = false;
unsigned long pumpStartedMs = 0;
unsigned long lastTelemetryMs = 0;

float readSoilPct() {
  long sum = 0;
  for (int i = 0; i < 8; i++) { sum += analogRead(PIN_SOIL); delay(2); }
  float adc = sum / 8.0;
  float pct = 100.0 * (SOIL_ADC_DRY - adc) / (SOIL_ADC_DRY - SOIL_ADC_WET);
  return constrain(pct, 0.0, 100.0);
}

float readBatteryV() {
  float adc = analogRead(PIN_BATT);
  return (adc / 1023.0) * 5.0 * BATT_DIVIDER_RATIO;
}

void setPump(bool on) {
  pumpOn = on;
  digitalWrite(PIN_RELAY, on ? HIGH : LOW);
  digitalWrite(PIN_LED, on ? HIGH : LOW);
  if (on) pumpStartedMs = millis();
}

void setup() {
  Serial.begin(9600);
  pinMode(PIN_RELAY, OUTPUT);
  pinMode(PIN_LED, OUTPUT);
  setPump(false);
  panelServo.attach(PIN_SERVO);
  panelServo.write(servoDeg);
  Serial.println("# HelioFarm boot: t_ms,ldr_e,ldr_w,servo_deg,soil_pct,battery_v,pump_on");
}

void loop() {
  int ldrEast = analogRead(PIN_LDR_EAST);
  int ldrWest = analogRead(PIN_LDR_WEST);
  float soilPct = readSoilPct();
  float battV = readBatteryV();
  unsigned long now = millis();

  // --- solar tracking ---
  bool isNight = (ldrEast < NIGHT_LDR_THRESHOLD && ldrWest < NIGHT_LDR_THRESHOLD);
  if (isNight) {
    if (servoDeg != SERVO_PARK_DEG) { servoDeg = SERVO_PARK_DEG; panelServo.write(servoDeg); }
  } else {
    int diff = ldrWest - ldrEast;  // positive -> sun is west -> tilt west
    if (abs(diff) > LDR_DEADBAND) {
      servoDeg += (diff > 0) ? 1 : -1;
      servoDeg = constrain(servoDeg, SERVO_MIN_DEG, SERVO_MAX_DEG);
      panelServo.write(servoDeg);
    }
  }

  // --- irrigation (hysteresis + safety) ---
  if (!pumpOn) {
    if (soilPct < DRY_THRESHOLD_PCT && battV > MIN_BATTERY_V) setPump(true);
  } else {
    bool done = soilPct >= WET_THRESHOLD_PCT;
    bool timeout = (now - pumpStartedMs) >= MAX_PUMP_MS;
    bool lowBatt = battV <= MIN_BATTERY_V;
    if (done || timeout || lowBatt) setPump(false);
  }

  // --- telemetry, 1 Hz CSV ---
  if (now - lastTelemetryMs >= 1000) {
    lastTelemetryMs = now;
    Serial.print(now);            Serial.print(',');
    Serial.print(ldrEast);        Serial.print(',');
    Serial.print(ldrWest);        Serial.print(',');
    Serial.print(servoDeg);       Serial.print(',');
    Serial.print(soilPct, 1);     Serial.print(',');
    Serial.print(battV, 2);       Serial.print(',');
    Serial.println(pumpOn ? 1 : 0);
  }

  delay(100);
}
