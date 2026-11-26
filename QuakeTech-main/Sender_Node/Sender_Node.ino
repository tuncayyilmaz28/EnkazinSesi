/*
 * Proje: SismoAg (QuakeTech) - Bina Verici (Sender Node)
 * Ozellikler: 100 Hz surekli olcum, yercekimi cikarimli sarsinti tespiti,
 * elektrik kesintisine dayanikli muhurleme (NVS), kalp atisi, onayli alarm.
 */

#include <Wire.h>
#include <SPI.h>
#include <LoRa.h>
#include <Preferences.h>
#include "protocol_config.h"
#include "damage_logic.h"

using namespace sismoag;

const char* DEVICE_ID = "B05";
#define SENSOR_COUNT 6
#define TCA_ADDR 0x70
#define MPU_ADDR 0x68
#define CAL_BUTTON_PIN 0        // Acilista basili tutulursa kalibrasyon ve muhurler silinir

// Zamanlama
#define SAMPLE_PERIOD_MS 10           // 100 Hz
#define HEARTBEAT_MS     300000UL     // Sessiz binayi ayirt etmek icin 5 dakikada bir
#define EVENT_PERIOD_MS  30000UL      // Olay surerken guncelleme
#define ACK_WINDOW_MS    1200
#define MAX_RETRIES      3

// Deney modlari: 0 = kapali
#define TEST_PERIOD_MS 0  // >0: menzil deneyi icin sabit aralikli paket
#define RAW_LOG 0         // 1: kolon 0 ham ivmesi seri porta (tools/record_serial.py ile kaydedilir)

const float ACCEL_LSB = 4096.0f;  // +-8g
const float GRAVITY = 9.80665f;

LogicConfig cfg;
ColumnTracker trackers[SENSOR_COUNT];
bool present[SENSOR_COUNT];
SemaphoreHandle_t stateLock;
Preferences prefs;
DutyBudget budget;

uint32_t seqNo = 0;
uint32_t lastTxAirtimeMs = 400;
uint32_t lastBudgetMs = 0;
uint32_t lastSendMs = 0;
uint32_t nextHeartbeatMs = 0;
uint8_t lastSentSeverity = 0;
char lastLatched[SENSOR_COUNT + 1] = "NNNNNN";

void tcaselect(uint8_t i) {
  if (i > 7) return;
  Wire.beginTransmission(TCA_ADDR);
  Wire.write(1 << i);
  Wire.endTransmission();
}

void writeReg(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(reg);
  Wire.write(val);
  Wire.endTransmission();
}

bool initMPU() {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x6B);
  Wire.write(0x00);
  if (Wire.endTransmission() != 0) return false;
  writeReg(0x19, 9);     // 1 kHz / (1+9) = 100 Hz
  writeReg(0x1A, 0x03);  // Dijital alcak geciren filtre: 44 Hz
  writeReg(0x1C, 0x10);  // +-8g: varsayilan +-2g guclu sarsintida doyar
  return true;
}

bool readMPU(float& accelX, float& accelY, float& accelZ) {
  Wire.beginTransmission(MPU_ADDR);
  Wire.write(0x3B);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((uint16_t)MPU_ADDR, (uint8_t)6, true) != 6) return false;

  int16_t ax = (Wire.read() << 8 | Wire.read());
  int16_t ay = (Wire.read() << 8 | Wire.read());
  int16_t az = (Wire.read() << 8 | Wire.read());

  accelX = (ax / ACCEL_LSB) * GRAVITY;
  accelY = (ay / ACCEL_LSB) * GRAVITY;
  accelZ = (az / ACCEL_LSB) * GRAVITY;
  return true;
}

bool calibrate(int i, float& bx, float& by, float& bz) {
  float sx = 0, sy = 0, sz = 0, ax, ay, az;
  int good = 0;
  for (int j = 0; j < 100; j++) {
    if (readMPU(ax, ay, az)) {
      sx += ax; sy += ay; sz += az;
      good++;
    }
    delay(SAMPLE_PERIOD_MS);
  }
  if (good < 50) return false;
  bx = sx / good; by = sy / good; bz = sz / good;
  return true;
}

// Kalibrasyon NVS'te saklanir. Deprem sonrasi yeniden baslayan cihaz egik
// durusu "sifir" kabul etmez, onceki yikilma muhru da silinmez.
void setupColumn(int i) {
  char key[8];
  float base[3] = {0, 0, GRAVITY};
  snprintf(key, sizeof(key), "cal%d", i);
  bool stored = prefs.getBytes(key, base, sizeof(base)) == sizeof(base);

  snprintf(key, sizeof(key), "st%d", i);
  ColumnState restored = (ColumnState)prefs.getChar(key, 'N');

  if (present[i] && !stored) {
    tcaselect(i);
    if (calibrate(i, base[0], base[1], base[2])) {
      snprintf(key, sizeof(key), "cal%d", i);
      prefs.putBytes(key, base, sizeof(base));
      Serial.printf("Kanal %d: Kalibre edildi.\n", i);
    } else {
      present[i] = false;
    }
  }
  trackers[i].begin(cfg, base[0], base[1], base[2], restored);
  if (!present[i]) trackers[i].markDisconnected();
  lastLatched[i] = (char)restored;
}

void samplerTask(void*) {
  TickType_t wake = xTaskGetTickCount();
  for (;;) {
    for (int i = 0; i < SENSOR_COUNT; i++) {
      if (!present[i]) continue;
      tcaselect(i);
      float ax = 0, ay = 0, az = 0;
      bool ok = readMPU(ax, ay, az);
#if RAW_LOG
      if (i == 0 && ok) Serial.printf("RAW,%lu,%.3f,%.3f,%.3f\n", millis(), ax, ay, az);
#endif
      xSemaphoreTake(stateLock, portMAX_DELAY);
      trackers[i].update(ok, ax, ay, az);
      xSemaphoreGive(stateLock);
    }
    vTaskDelayUntil(&wake, pdMS_TO_TICKS(SAMPLE_PERIOD_MS));
  }
}

struct Snapshot {
  char cols[SENSOR_COUNT + 1];
  char building;
  float peak;
  float maxTilt;
};

Snapshot takeSnapshot(bool clearPeak) {
  Snapshot s;
  s.building = 'N';
  s.peak = 0;
  s.maxTilt = 0;
  uint8_t worst = 0;
  xSemaphoreTake(stateLock, portMAX_DELAY);
  for (int i = 0; i < SENSOR_COUNT; i++) {
    ColumnState st = trackers[i].state();
    s.cols[i] = (char)st;
    if (severity(st) >= 2 && severity(st) > worst) {
      worst = severity(st);
      s.building = (char)st;
    }
    if (trackers[i].peak() > s.peak) s.peak = trackers[i].peak();
    if (trackers[i].tiltDeg() > s.maxTilt) s.maxTilt = trackers[i].tiltDeg();
    if (clearPeak) trackers[i].clearPeak();
  }
  xSemaphoreGive(stateLock);
  s.cols[SENSOR_COUNT] = '\0';
  return s;
}

void persistLatches() {
  for (int i = 0; i < SENSOR_COUNT; i++) {
    ColumnState l = trackers[i].latched();
    if ((char)l != lastLatched[i]) {
      char key[8];
      snprintf(key, sizeof(key), "st%d", i);
      prefs.putChar(key, (char)l);
      lastLatched[i] = (char)l;
    }
  }
}

bool transmit(const char* frame) {
  uint32_t now = millis();
  budget.refill(now - lastBudgetMs);
  lastBudgetMs = now;
  if (!budget.canSend(lastTxAirtimeMs)) return false;

  uint32_t t0 = millis();
  LoRa.beginPacket();
  LoRa.print(frame);
  LoRa.endPacket();
  lastTxAirtimeMs = millis() - t0;
  budget.spend(lastTxAirtimeMs);
  return true;
}

bool waitAck(uint32_t n) {
  char expected[48], rx[48];
  snprintf(expected, sizeof(expected), "{\"ack\":\"%s\",\"n\":%lu}", DEVICE_ID, n);
  uint32_t t0 = millis();
  while (millis() - t0 < ACK_WINDOW_MS) {
    int size = LoRa.parsePacket();
    if (size > 0) {
      int len = 0;
      while (LoRa.available() && len < (int)sizeof(rx) - 1) rx[len++] = (char)LoRa.read();
      rx[len] = '\0';
      if (strcmp(rx, expected) == 0) return true;
    }
    delay(5);
  }
  return false;
}

void sendReport(char type, const Snapshot& s) {
  char frame[128];
  uint32_t n = ++seqNo;
  snprintf(frame, sizeof(frame),
           "{\"id\":\"%s\",\"n\":%lu,\"t\":\"%c\",\"s\":\"%c\",\"a\":%.2f,\"e\":%.1f,\"c\":\"%s\",\"up\":%lu}",
           DEVICE_ID, n, type, s.building, s.peak, s.maxTilt, s.cols, millis() / 1000);

  int attempts = type == 'E' ? MAX_RETRIES + 1 : 1;
  for (int a = 0; a < attempts; a++) {
    bool sent = transmit(frame);
    Serial.printf("TX,%lu,%d,%s,%s\n", millis(), a, sent ? "ok" : "butce", frame);
    if (type != 'E') break;
    if (sent && waitAck(n)) {
      Serial.println("ACK alindi");
      break;
    }
    delay(random(2000, 6000));  // Cakisan dugumler ayni anda tekrar denemesin
  }
  lastSendMs = millis();
}

void setup() {
  Serial.begin(115200);
  delay(1000);
  Serial.println("\n--- SismoAg Verici Baslatiliyor ---");
  stateLock = xSemaphoreCreateMutex();
  pinMode(CAL_BUTTON_PIN, INPUT_PULLUP);

  Wire.begin(21, 22);
  Wire.setClock(400000);
  Wire.setTimeOut(100);

  SPI.begin(SCK_PIN, MISO_PIN, MOSI_PIN, SS_PIN);
  LoRa.setPins(SS_PIN, RST_PIN, DIO0_PIN);
  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("HATA: LoRa baslatilamadi! Yeniden baslatiliyor.");
    delay(5000);
    ESP.restart();
  }
  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.setSpreadingFactor(LORA_SF);
  LoRa.setSignalBandwidth(LORA_BW_HZ);
  LoRa.setCodingRate4(LORA_CR_DENOM);
  LoRa.setTxPower(LORA_TX_DBM);
  LoRa.enableCrc();

  prefs.begin("sismoag", false);
  if (digitalRead(CAL_BUTTON_PIN) == LOW) {
    Serial.println("Kalibrasyon ve muhurler siliniyor...");
    prefs.clear();
  }

  for (int i = 0; i < SENSOR_COUNT; i++) {
    tcaselect(i);
    delay(50);
    present[i] = initMPU();
    Serial.printf("Kanal %d: %s\n", i, present[i] ? "bagli" : "yok");
  }
  for (int i = 0; i < SENSOR_COUNT; i++) setupColumn(i);

  lastBudgetMs = millis();
  nextHeartbeatMs = millis() + random(1000, 30000);  // Ayni anda acilan dugumler dagilsin
  xTaskCreatePinnedToCore(samplerTask, "sampler", 4096, nullptr, 2, nullptr, 1);
  Serial.println("--- Kurulum Tamamlandi, Olcum Basliyor ---");
}

void loop() {
  Snapshot s = takeSnapshot(false);
  persistLatches();
  uint32_t now = millis();

#if TEST_PERIOD_MS > 0
  if (now - lastSendMs >= TEST_PERIOD_MS) sendReport('T', takeSnapshot(true));
#else
  uint8_t sev = 0;
  if (s.building == 'S') sev = 2;
  else if (s.building == 'H') sev = 3;
  else if (s.building == 'Y') sev = 4;

  bool active = sev > 0;
  bool changed = sev != lastSentSeverity;
  if (changed || (active && now - lastSendMs >= EVENT_PERIOD_MS)) {
    lastSentSeverity = sev;
    sendReport('E', takeSnapshot(true));
  } else if ((int32_t)(now - nextHeartbeatMs) >= 0) {
    lastSentSeverity = sev;
    sendReport('H', takeSnapshot(true));
    nextHeartbeatMs = millis() + HEARTBEAT_MS + random(0, 30000);
  }
#endif
  delay(200);
}
