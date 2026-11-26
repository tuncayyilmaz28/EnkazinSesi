"""Calistirma: python -m unittest discover -s tests"""
import csv
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from sismoag_core import EventLog, Registry, lora_airtime_ms, parse_line


def packet(n=1, s="N", cols="NNNNNN", bid="B05", rssi=-80):
    return parse_line(f'RX|{rssi}|7.5|{{"id":"{bid}","n":{n},"t":"E","s":"{s}","a":1.5,"e":2.0,"c":"{cols}","up":10}}')


class ParseTests(unittest.TestCase):
    def test_gateway_format(self):
        pkt = packet(cols="NNSNYN", s="Y")
        self.assertEqual(pkt["id"], "B05")
        self.assertEqual(pkt["cols"], list("NNSNYN"))
        self.assertEqual(pkt["rssi"], -80)
        self.assertEqual(pkt["snr"], 7.5)

    def test_old_json_format(self):
        pkt = parse_line('{"id":"B05","s":"S","a":2.45,"cols":["N","N","S","N","Y","N"]}')
        self.assertEqual(pkt["s"], "S")
        self.assertEqual(len(pkt["cols"]), 6)

    def test_legacy_short_format(self):
        self.assertEqual(parse_line("B01:Y:2.5")["a"], 2.5)

    def test_boot_noise_rejected(self):
        for line in ("HATA: LoRa baslatilamadi!", "rst:0x1 (POWERON_RESET)", "ets Jul 29 2019 12:21:46",
                     "LoRa Dinleniyor (Listening)...", "", "{bozuk json", '{"id":"B05","s":"Q"}',
                     '[1,2]', "RX|x|y|{}", "GW|up=60|rx=2"):
            self.assertIsNone(parse_line(line), line)


class RegistryTests(unittest.TestCase):
    def test_unknown_building_is_not_dropped(self):
        reg = Registry()
        reg.ingest(packet(s="Y"), 0)
        self.assertEqual(reg.buildings["B05"].status, "Y")
        self.assertIsNone(reg.buildings["B05"].lat)

    def test_latch_survives_lighter_packet(self):
        reg = Registry()
        reg.ingest(packet(1, "Y", "YNNNNN"), 0)
        building, _ = reg.ingest(packet(2, "N", "NNNNNN"), 1)
        self.assertEqual(building.status, "Y")
        self.assertEqual(building.cols[0], "Y")

    def test_shaking_clears(self):
        reg = Registry()
        reg.ingest(packet(1, "S", "SNNNNN"), 0)
        building, _ = reg.ingest(packet(2, "N"), 1)
        self.assertEqual(building.status, "N")

    def test_loss_and_duplicate_counting(self):
        reg = Registry()
        reg.ingest(packet(1), 0)
        reg.ingest(packet(1), 1)
        building, _ = reg.ingest(packet(4), 2)
        self.assertEqual(building.received, 2)
        self.assertEqual(building.lost, 2)

    def test_reboot_resets_sequence(self):
        reg = Registry()
        reg.ingest(packet(50), 0)
        building, _ = reg.ingest(packet(1), 1)
        self.assertEqual(building.lost, 0)
        self.assertEqual(building.last_seq, 1)

    def test_silence_detection(self):
        reg = Registry()
        reg.ingest(packet(1), 0)
        self.assertEqual(reg.check_silence(100, timeout=500), [])
        self.assertEqual(len(reg.check_silence(600, timeout=500)), 1)
        self.assertEqual(reg.check_silence(700, timeout=500), [])
        building, changed = reg.ingest(packet(2), 800)
        self.assertFalse(building.silent)
        self.assertTrue(changed)

    def test_triage_order(self):
        reg = Registry()
        reg.ingest(packet(1, "N", bid="ok"), 0)
        reg.ingest(packet(1, "S", bid="sal"), 0)
        reg.ingest(packet(1, "H", bid="has"), 0)
        reg.ingest(packet(1, "Y", "YNNNNN", bid="y1"), 0)
        reg.ingest(packet(1, "Y", "YYYNNN", bid="y3"), 0)
        reg.ingest(packet(1, "S", bid="sus"), 0)
        reg.check_silence(100, timeout=500)
        reg.buildings["sus"].last_seen = -1000
        reg.check_silence(100, timeout=500)
        self.assertEqual([b.id for b in reg.triage()], ["y3", "y1", "sus", "has", "sal"])

    def test_save_load(self):
        reg = Registry()
        reg.add("B05", 41.0, 29.0)
        reg.ingest(packet(1, "Y", "YNNNNN"), 0)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "b.json")
            reg.save(path)
            other = Registry()
            other.load(path)
        self.assertEqual(other.buildings["B05"].status, "Y")
        self.assertEqual(other.buildings["B05"].lat, 41.0)


class MiscTests(unittest.TestCase):
    def test_airtime_known_values(self):
        # Semtech LoRa hesaplayicisi: 51 bayt, SF7, 125 kHz, CR4/5, CRC acik: yaklasik 102.7 ms
        self.assertAlmostEqual(lora_airtime_ms(51, 7), 102.7, delta=1)
        self.assertGreater(lora_airtime_ms(51, 12), lora_airtime_ms(51, 9))

    def test_event_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = EventLog(tmp)
            log.write(packet(3, "S", "SNNNNN"))
            log.close()
            with open(log.path, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["cols"], "SNNNNN")
        self.assertEqual(rows[0]["rssi"], "-80")

    def test_protocol_configs_match(self):
        with open(os.path.join(ROOT, "Sender_Node", "protocol_config.h"), encoding="utf-8") as a, \
             open(os.path.join(ROOT, "Receiver_Gateway", "protocol_config.h"), encoding="utf-8") as b:
            self.assertEqual(a.read(), b.read())


if __name__ == "__main__":
    unittest.main()
