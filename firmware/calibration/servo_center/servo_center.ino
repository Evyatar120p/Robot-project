/*
 * Servo Calibration & Bench Test Utility (PCA9685 + 6x MG996R)
 * Compatible with both LOLIN NodeMCU (ESP8266) and Arduino Nano.
 *
 * Wiring:
 *   NodeMCU: SDA -> D2 (GPIO4), SCL -> D1 (GPIO5), VCC -> 3V3, GND -> GND
 *   Nano:    SDA -> A4,         SCL -> A5,         VCC -> 5V,  GND -> GND
 *   PCA9685 V+/GND -> External 5V/10A PSU (with 1000uF/16V capacitor!)
 *
 * Serial Monitor (115200 baud) commands:
 *   c             -> Center all 6 servos to 90 deg (do this BEFORE mounting horns!)
 *   s <ch> <deg>  -> Move channel <0..5> to <0..180> deg (e.g. "s 0 120")
 *   scan          -> Run I2C bus scan (PCA9685 should appear at 0x40)
 *   off           -> Release PWM on all channels
 */

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_PWMServoDriver.h>

static const uint8_t NUM_SERVOS = 6;
static const uint16_t SERVO_FREQ_HZ = 50;
static const uint16_t SERVO_MIN_US = 500;
static const uint16_t SERVO_MAX_US = 2500;

Adafruit_PWMServoDriver pwm = Adafruit_PWMServoDriver(0x40);

uint16_t angleToPulseUs(float angle) {
  angle = constrain(angle, 0.0f, 180.0f);
  return (uint16_t)(SERVO_MIN_US + (angle / 180.0f) * (SERVO_MAX_US - SERVO_MIN_US));
}

void setServoAngle(uint8_t ch, float angle) {
  if (ch >= NUM_SERVOS) return;
  uint16_t us = angleToPulseUs(angle);
  pwm.writeMicroseconds(ch, us);
  Serial.print(F("Channel "));
  Serial.print(ch);
  Serial.print(F(" -> "));
  Serial.print(angle, 1);
  Serial.print(F(" deg ("));
  Serial.print(us);
  Serial.println(F(" us)"));
}

void centerAll() {
  Serial.println(F("Centering all 6 servos to 90 deg..."));
  for (uint8_t ch = 0; ch < NUM_SERVOS; ch++) {
    setServoAngle(ch, 90.0f);
    delay(250); // Staggered startup to prevent current spike
  }
  Serial.println(F("Done. Safe to mount servo horns at neutral position."));
}

void releaseAll() {
  for (uint8_t ch = 0; ch < NUM_SERVOS; ch++) {
    pwm.setPWM(ch, 0, 0);
  }
  Serial.println(F("All servo PWM outputs released."));
}

void scanI2C() {
  Serial.println(F("Scanning I2C bus..."));
  uint8_t count = 0;
  for (uint8_t addr = 1; addr < 127; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() == 0) {
      Serial.print(F("  Found device at 0x"));
      if (addr < 16) Serial.print('0');
      Serial.println(addr, HEX);
      count++;
    }
  }
  if (count == 0) {
    Serial.println(F("  No I2C devices found! Check SDA/SCL/VCC/GND wiring."));
  }
}

void setup() {
  Serial.begin(115200);
  delay(500);
  Serial.println(F("\n=== Robotic Arm Servo Calibration Utility ==="));

#if defined(ESP8266)
  Wire.begin(D2, D1); // SDA=D2 (GPIO4), SCL=D1 (GPIO5)
#else
  Wire.begin();
#endif

  scanI2C();

  pwm.begin();
  pwm.setOscillatorFrequency(27000000);
  pwm.setPWMFreq(SERVO_FREQ_HZ);
  delay(20);

  centerAll();
  Serial.println(F("Commands: 'c' (center all), 's <ch> <deg>', 'scan', 'off'"));
}

void loop() {
  if (!Serial.available()) return;

  String line = Serial.readStringUntil('\n');
  line.trim();
  if (line.length() == 0) return;

  if (line == "c") {
    centerAll();
  } else if (line == "off") {
    releaseAll();
  } else if (line == "scan") {
    scanI2C();
  } else if (line.startsWith("s ")) {
    int firstSpace = line.indexOf(' ');
    int secondSpace = line.indexOf(' ', firstSpace + 1);
    if (secondSpace > firstSpace) {
      int ch = line.substring(firstSpace + 1, secondSpace).toInt();
      float deg = line.substring(secondSpace + 1).toFloat();
      setServoAngle((uint8_t)ch, deg);
    } else {
      Serial.println(F("Usage: s <ch 0..5> <deg 0..180>"));
    }
  } else {
    Serial.println(F("Unknown command. Use: c | s <ch> <deg> | scan | off"));
  }
}
