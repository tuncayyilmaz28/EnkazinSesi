// Dedicated BLE-to-LoRa prototype. Set NODE_ID to a registered building ID.
#include <SPI.h>
#include <LoRa.h>
#include <BLEDevice.h>
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#include "../Receiver_Gateway/protocol_config.h"

constexpr char NODE_ID[] = "B05";
constexpr char SERVICE[] = "6a510001-7e5d-4e9d-a86b-3e9d49250001";
constexpr char REQUEST[] = "6a510001-7e5d-4e9d-a86b-3e9d49250002";
constexpr char STATUS[] = "6a510001-7e5d-4e9d-a86b-3e9d49250003";
constexpr uint32_t TX_INTERVAL_MS = 75000;
constexpr uint32_t ACK_WAIT_MS = 4500;
constexpr uint8_t MAX_ATTEMPTS = 3;

struct Request {
  uint8_t id[8];
  int32_t lat;
  int32_t lon;
  uint32_t fix;
};
QueueHandle_t requests;
BLECharacteristic* status;
Request active{};
bool pending = false;
bool awaiting = false;
uint8_t attempts = 0;
uint32_t lastTx = 0;
bool transmitted = false;
char activeId[17] = {};
char deliveredId[17] = {};

uint32_t read32(const uint8_t* bytes) {
  return uint32_t(bytes[0]) | (uint32_t(bytes[1]) << 8) |
         (uint32_t(bytes[2]) << 16) | (uint32_t(bytes[3]) << 24);
}

class RequestCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic* characteristic) override {
    const auto value = characteristic->getValue();
    if (value.length() != 20) return;
    const uint8_t* data = reinterpret_cast<const uint8_t*>(value.c_str());
    Request request{};
    memcpy(request.id, data, sizeof(request.id));
    request.lat = int32_t(read32(data + 8));
    request.lon = int32_t(read32(data + 12));
    request.fix = read32(data + 16);
    if (request.lat < -900000000 || request.lat > 900000000 ||
        request.lon < -1800000000 || request.lon > 1800000000 ||
        (!request.fix && (request.lat || request.lon))) return;
    xQueueSend(requests, &request, 0);
  }
};

class ServerCallbacks : public BLEServerCallbacks {
  void onDisconnect(BLEServer*) override { BLEDevice::startAdvertising(); }
};

void publish(char state, const char* id) {
  char response[18];
  snprintf(response, sizeof(response), "%c%s", state, id);
  status->setValue(reinterpret_cast<uint8_t*>(response), strlen(response));
}

void setup() {
  Serial.begin(115200);
  SPI.begin(SCK_PIN, MISO_PIN, MOSI_PIN, SS_PIN);
  LoRa.setPins(SS_PIN, RST_PIN, DIO0_PIN);
  if (!LoRa.begin(LORA_FREQ_HZ)) {
    Serial.println("LoRa baslatilamadi");
    return;
  }
  LoRa.setSyncWord(LORA_SYNC_WORD);
  LoRa.setSpreadingFactor(LORA_SF);
  LoRa.setSignalBandwidth(LORA_BW_HZ);
  LoRa.setCodingRate4(LORA_CR_DENOM);
  LoRa.setTxPower(LORA_TX_DBM);
  LoRa.enableCrc();
  requests = xQueueCreate(4, sizeof(Request));
  if (!requests) return;
  BLEDevice::init("SismoAg SOS");
  BLEServer* server = BLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks());
  BLEService* service = server->createService(SERVICE);
  auto* input = service->createCharacteristic(REQUEST, BLECharacteristic::PROPERTY_WRITE);
  input->setCallbacks(new RequestCallbacks());
  status = service->createCharacteristic(STATUS, BLECharacteristic::PROPERTY_READ);
  status->setValue("I");
  service->start();
  BLEDevice::getAdvertising()->addServiceUUID(SERVICE);
  BLEDevice::getAdvertising()->setScanResponse(true);
  BLEDevice::startAdvertising();
}

void loop() {
  if (!requests) { delay(100); return; }
  Request incoming;
  if (xQueueReceive(requests, &incoming, 0) == pdTRUE) {
    char id[17];
    for (size_t i = 0; i < sizeof(incoming.id); i++) snprintf(id + 2 * i, 3, "%02x", incoming.id[i]);
    if (!strcmp(id, deliveredId)) {
      publish('D', id);
    } else if (!pending) {
      active = incoming;
      strcpy(activeId, id);
      pending = true;
      awaiting = false;
      attempts = 0;
      publish('P', activeId);
    } else {
      publish(!strcmp(id, activeId) ? 'P' : 'B', id);
    }
  }

  const int packetSize = LoRa.parsePacket();
  if (packetSize) {
    char reply[32] = {};
    size_t length = 0;
    while (LoRa.available()) {
      const char byte = char(LoRa.read());
      if (length < sizeof(reply) - 1) reply[length++] = byte;
    }
    if (pending && packetSize == 22 && length == 22 && !strncmp(reply, "SACK1|", 6) && !strcmp(reply + 6, activeId)) {
      strcpy(deliveredId, activeId);
      pending = false;
      awaiting = false;
      publish('D', activeId);
    }
  }

  uint32_t now = millis();
  if (pending && awaiting && now - lastTx >= ACK_WAIT_MS) {
    awaiting = false;
    if (attempts >= MAX_ATTEMPTS) {
      pending = false;
      publish('F', activeId);
    }
  }
  if (pending && !awaiting && (!transmitted || now - lastTx >= TX_INTERVAL_MS)) {
    char packet[96];
    snprintf(packet, sizeof(packet), "SOS1|%s|%s|%ld|%ld|%lu", activeId, NODE_ID,
             long(active.lat), long(active.lon), static_cast<unsigned long>(active.fix));
    LoRa.beginPacket();
    LoRa.print(packet);
    LoRa.endPacket();
    lastTx = millis();
    transmitted = true;
    awaiting = true;
    attempts++;
  }
  delay(10);
}
