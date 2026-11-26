/*
 * Project: SismoAg (QuakeTech) - Receiver Gateway
 * Platform: ESP32
 * Hardware:
 *  - ESP32 Dev Module
 *  - LoRa Module (SX1276 868MHz)
 *
 * Description: Receives LoRa packets from Sender Nodes, acknowledges event
 * packets and forwards them to the Serial port for the Python Dashboard as:
 *   RX|<rssi>|<snr>|<raw json>
 */

#include <SPI.h>
#include <LoRa.h>
#include <ArduinoJson.h>
#include "protocol_config.h"

#define LED_PIN 2
#define GW_STATUS_MS 60000UL

// Saatlik %1 gorev dongusu icin onay paketi butcesi
float ackBudgetMs = 8000.0f;
uint32_t lastBudgetMs = 0;
uint32_t lastStatusMs = 0;
uint32_t rxCount = 0;

void sendRadioAck(const char* ack) {
  uint32_t now = millis();
  ackBudgetMs += (now - lastBudgetMs) * 0.01f;
  if (ackBudgetMs > 8000.0f) ackBudgetMs = 8000.0f;
  lastBudgetMs = now;
  if (ackBudgetMs < 300.0f) {
    Serial.println("GW|ack-butce-yok");
    return;
  }

  delay(50);  // Verici alma moduna gecsin
  uint32_t t0 = millis();
  LoRa.beginPacket();
  LoRa.print(ack);
  LoRa.endPacket();
  ackBudgetMs -= (float)(millis() - t0);
}

void sendAck(const char* id, uint32_t n) {
  char ack[48];
  snprintf(ack, sizeof(ack), "{\"ack\":\"%s\",\"n\":%lu}", id, n);
  sendRadioAck(ack);
}

void readPanelReceipt() {
  static char line[24];
  static size_t used = 0;
  static bool overflow = false;
  for (int count = 0; count < 64 && Serial.available(); count++) {
    const char byte = char(Serial.read());
    if (byte != '\n') {
      if (used < sizeof(line) - 1) line[used++] = byte;
      else overflow = true;
      continue;
    }
    line[used] = 0;
    bool valid = !overflow && used == 22 && !strncmp(line, "SACK1|", 6);
    for (size_t index = 6; valid && index < used; index++) {
      char ch = line[index];
      valid = (ch >= '0' && ch <= '9') || (ch >= 'a' && ch <= 'f');
    }
    if (valid) sendRadioAck(line);
    used = 0;
    overflow = false;
  }
}

void setup() {
  Serial.begin(115200);

  // LED ile Hayat Belirtisi (Visual Heartbeat)
  pinMode(LED_PIN, OUTPUT);
  for (int i = 0; i < 5; i++) {
    digitalWrite(LED_PIN, HIGH); delay(100);
    digitalWrite(LED_PIN, LOW);  delay(100);
  }

  Serial.println("\n--- SismoAg Alici (Receiver) Baslatiliyor ---");

  SPI.begin(SCK_PIN, MISO_PIN, MOSI_PIN, SS_PIN);
  LoRa.setPins(SS_PIN, RST_PIN, DIO0_PIN);

  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("HATA: LoRa baslatilamadi! SPI baglantilarini kontrol et.");
    delay(5000);
    ESP.restart();
  }

  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.setSpreadingFactor(LORA_SF);
  LoRa.setSignalBandwidth(LORA_BW_HZ);
  LoRa.setCodingRate4(LORA_CR_DENOM);
  LoRa.setTxPower(LORA_TX_DBM);
  LoRa.enableCrc();

  lastBudgetMs = millis();
  Serial.println("LoRa Dinleniyor (Listening)...");
}

void loop() {
  readPanelReceipt();
  int packetSize = LoRa.parsePacket();
  if (packetSize) {
    String incoming = "";
    while (LoRa.available()) {
      incoming += (char)LoRa.read();
    }
    int rssi = LoRa.packetRssi();
    float snr = LoRa.packetSnr();
    rxCount++;

    if (incoming.startsWith("SOS1|")) {
      Serial.println(incoming);
      return;
    }
    Serial.printf("RX|%d|%.1f|%s\n", rssi, snr, incoming.c_str());

    StaticJsonDocument<256> doc;
    if (!deserializeJson(doc, incoming) && doc["t"] == "E") {
      sendAck(doc["id"] | "", doc["n"] | 0UL);
    }

    digitalWrite(LED_PIN, HIGH);
    delay(20);
    digitalWrite(LED_PIN, LOW);
  }

  // Panel, alici karti canli mi anlayabilsin
  if (millis() - lastStatusMs >= GW_STATUS_MS) {
    lastStatusMs = millis();
    Serial.printf("GW|up=%lu|rx=%lu\n", millis() / 1000, rxCount);
  }
}
