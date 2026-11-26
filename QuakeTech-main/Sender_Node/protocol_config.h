/*
 * SismoAg - Telsiz ayarlari
 * Sender_Node ve Receiver_Gateway klasorlerindeki kopyalar AYNI olmalidir
 * (tests/test_core.py bunu kontrol eder).
 */
#pragma once

#define LORA_FREQ_HZ     868100000L  // SX1276 868 MHz modul
#define LORA_SF          9           // Menzil deneyinde SF7/SF9/SF12 karsilastirilir
#define LORA_BW_HZ       125000L
#define LORA_CR_DENOM    5
#define LORA_TX_DBM      14          // 868 MHz bandinda 25 mW siniri
#define LORA_SYNC_WORD   0xF3

#define SCK_PIN  18
#define MISO_PIN 19
#define MOSI_PIN 23
#define SS_PIN   5
#define RST_PIN  14
#define DIO0_PIN 26
