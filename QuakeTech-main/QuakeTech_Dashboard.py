import customtkinter as ctk
import tkintermapview
import serial
import sqlite3
import serial.tools.list_ports
import threading
import queue
import os
import time
from collections import defaultdict, deque
from datetime import datetime

from sismoag_core import EventLog, Registry, STATUS_LABELS, parse_line, valid_building_id
from sismoag_sos import SosInbox, parse_sos
from sismoag_twin import BuildingTwin, TwinFrame

# --- Configuration ---
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("blue")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATE_FILE = os.path.join(BASE_DIR, "binalar.json")
DATA_DIR = os.path.join(BASE_DIR, "veri")
OFFLINE_DB = os.path.join(BASE_DIR, "harita", "offline_tiles.db")
OSM_TILES = "https://a.tile.openstreetmap.org/{z}/{x}/{y}.png"

MARKER_COLORS = {"N": "green", "S": "orange", "H": "darkorange3", "Y": "red", "K": "grey"}
COLUMN_COLORS = {"N": "#4CAF50", "S": "#FFC107", "H": "#FF7043", "Y": "#F44336", "K": "gray"}


BG = "#0B1420"
PANEL = "#142233"
MUTED = "#A5B6CB"
ACCENT = "#146451"
DEMO_COLOR = "#725016"
MAP_REGION = "Ordu · Altınordu"
MAP_CENTER = (40.9820, 37.8910)
MAP_ZOOM = 14
# Tatbikat işaretleri yaklaşık mahalle merkezlerini gösterir.
DEMO_LOCATIONS = {
    "SIM-01": ("Şarkiye", 40.9835, 37.8815),
    "SIM-02": ("Düz", 40.9870, 37.8765),
    "SIM-03": ("Bahçelievler", 40.9823, 37.8932),
    "SIM-04": ("Akyazı", 40.9800, 37.9104),
    "SIM-05": ("Subaşı", 40.9756, 37.8870),
}
DEMO_STEPS = (
    ("Başlangıç ölçümü", {"SIM-01": "NNNNNN", "SIM-02": "NNNNNN", "SIM-03": "NNNNNN",
                           "SIM-04": "NNNNNN", "SIM-05": "NNNNNN"}),
    ("Sarsıntı", {"SIM-01": "SSNNNN", "SIM-02": "SNNSNN", "SIM-03": "NSSNNN"}),
    ("Hasar ve cihaz kaybı", {"SIM-01": "YYYHNN", "SIM-02": "HHNNNN"}),
    ("Sarsıntı sonrası", {"SIM-01": "NNNNNN", "SIM-02": "NNNNNN", "SIM-04": "NNNNNN"}),
)


class QuakeTechDashboard(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("SismoAğ - Afet İletişim ve Koordinasyon Paneli")
        self.geometry("1280x810")
        self.minsize(900, 680)
        self.configure(fg_color=BG)
        self.simulation_running = False
        self.demo_registry = Registry()
        self.demo_job = None
        self.live_history = defaultdict(lambda: deque(maxlen=120))
        self.demo_history = defaultdict(lambda: deque(maxlen=120))
        self.twin_windows = {}
        self.serial_generation = 0
        self.gateway_seen = None
        self.sos_inbox = SosInbox(os.path.join(DATA_DIR, "sos.sqlite3"))
        self.sos_markers = []
        self.demo_sos = []
        self.sos_window = None
        self.sos_show_live = False
        self.sos_received_in_demo = False

        # Data Stores
        self.serial_port = None
        self.is_running = False
        self.registry = Registry()
        self.registry.load(STATE_FILE)
        self.markers = {}
        self.event_log = None
        # Seri ve simulasyon is parcaciklari arayuze dokunmaz, her sey bu kuyruktan gecer
        self.rx_queue = queue.Queue()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color=PANEL, corner_radius=12)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=12, pady=(12, 8))
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(header, text="SismoAğ", font=ctk.CTkFont(size=27, weight="bold")).grid(
            row=0, column=0, sticky="w", padx=18, pady=(10, 0))
        ctk.CTkLabel(header, text=f"Afet koordinasyon paneli · {MAP_REGION}", text_color=MUTED).grid(
            row=1, column=0, sticky="w", padx=18, pady=(0, 10))
        self.mode_label = ctk.CTkLabel(header, corner_radius=8, width=178)
        self.mode_label.grid(row=0, column=1, rowspan=2, sticky="e", padx=12)
        self.sim_btn = ctk.CTkButton(header, text="Tatbikatı başlat", fg_color=DEMO_COLOR,
                                     command=self.toggle_simulation, width=142, height=36)
        self.sim_btn.grid(row=0, column=2, rowspan=2, padx=(0, 8))
        self.sos_button = ctk.CTkButton(header, text="SOS", width=90, height=36,
                                        fg_color="#8C3344", command=self.open_sos_inbox)
        self.sos_button.grid(row=0, column=3, rowspan=2, padx=(0, 16))

        self.left_panel = ctk.CTkFrame(self, width=340, fg_color=PANEL, corner_radius=12)
        self.left_panel.grid(row=1, column=0, sticky="nsew", padx=(12, 8), pady=(0, 12))
        self.left_panel.grid_columnconfigure(0, weight=1)
        self.left_panel.grid_rowconfigure(4, weight=1)

        self.alert_label = ctk.CTkLabel(self.left_panel, text="", text_color=MUTED,
                                         wraplength=295, justify="left", anchor="w")
        self.alert_label.grid(row=0, column=0, sticky="ew", padx=14, pady=(8, 0))

        self.conn_frame = ctk.CTkFrame(self.left_panel)
        self.conn_frame.grid(row=1, column=0, padx=10, pady=8, sticky="ew")

        self.port_label = ctk.CTkLabel(self.conn_frame, text="LoRa alıcısı")
        self.port_label.grid(row=0, column=0, padx=5, pady=5)

        self.port_combo = ctk.CTkComboBox(self.conn_frame, values=self.get_com_ports())
        self.port_combo.grid(row=0, column=1, padx=5, pady=5)

        self.refresh_ports_btn = ctk.CTkButton(self.conn_frame, text="⟳", width=30, command=self.refresh_ports)
        self.refresh_ports_btn.grid(row=0, column=2, padx=2)

        self.connect_btn = ctk.CTkButton(self.conn_frame, text="Bağlan", command=self.toggle_connection, fg_color=ACCENT)
        self.connect_btn.grid(row=1, column=0, columnspan=3, padx=5, pady=5, sticky="ew")

        # 2. Add Building Panel
        self.add_frame = ctk.CTkFrame(self.left_panel)
        self.add_frame.grid(row=2, column=0, padx=10, pady=4, sticky="ew")

        ctk.CTkLabel(self.add_frame, text="Bina Konumu Ekle", font=ctk.CTkFont(weight="bold")).pack(pady=3)

        self.entry_id = ctk.CTkEntry(self.add_frame, placeholder_text="Bina ID (Örn: B05)")
        self.entry_id.pack(pady=2, padx=5, fill="x")

        self.entry_lat = ctk.CTkEntry(self.add_frame, placeholder_text="Enlem (Lat)")
        self.entry_lat.pack(pady=2, padx=5, fill="x")

        self.entry_lon = ctk.CTkEntry(self.add_frame, placeholder_text="Boylam (Lon)")
        self.entry_lon.pack(pady=2, padx=5, fill="x")

        self.add_btn = ctk.CTkButton(self.add_frame, text="Binayı Haritaya Ekle", command=self.add_building_manual)
        self.add_btn.pack(pady=6, padx=5, fill="x")

        # 3. Triage List
        filters = ctk.CTkFrame(self.left_panel, fg_color="transparent")
        filters.grid(row=3, column=0, padx=10, pady=(6, 2), sticky="ew")
        filters.grid_columnconfigure(0, weight=1)
        self.search = ctk.StringVar()
        self.search.trace_add("write", lambda *_: self.refresh_alerts())
        ctk.CTkEntry(filters, placeholder_text="Bina ID ara", textvariable=self.search).grid(
            row=0, column=0, sticky="ew", padx=(0, 6))
        self.status_filter = ctk.CTkOptionMenu(
            filters, values=["Tüm binalar", "Öncelikli", "Kritik", "Sinyal yok", "Konumsuz"],
            width=112, command=lambda _: self.refresh_alerts())
        self.status_filter.grid(row=0, column=1)
        self.triage_frame = ctk.CTkScrollableFrame(self.left_panel, height=75)
        self.triage_frame.grid(row=4, column=0, padx=10, pady=4, sticky="nsew")

        ctk.CTkLabel(self.left_panel, text="Olay günlüğü", text_color=MUTED).grid(
            row=5, column=0, padx=12, sticky="w")
        self.log_box = ctk.CTkTextbox(self.left_panel, font=("Courier", 12), height=88, state="disabled")
        self.log_box.grid(row=6, column=0, padx=10, pady=(0, 10), sticky="ew")

        overview = ctk.CTkFrame(self, fg_color=BG)
        overview.grid(row=1, column=1, sticky="nsew", padx=(0, 12), pady=(0, 12))
        overview.grid_columnconfigure(0, weight=1)
        overview.grid_rowconfigure(1, weight=1)

        cards = ctk.CTkFrame(overview, fg_color="transparent")
        cards.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.metrics = {}
        for index, (title, color) in enumerate((
            ("İzlenen bina", "#DCE9FA"), ("Kritik", "#FF938A"),
            ("Sinyal yok", "#FFC66B"), ("Konumsuz", "#8CCFF2")
        )):
            cards.grid_columnconfigure(index, weight=1, uniform="metric")
            card = ctk.CTkFrame(cards, fg_color=PANEL, corner_radius=10)
            card.grid(row=0, column=index, sticky="ew", padx=(0, 5) if index < 3 else 0)
            ctk.CTkLabel(card, text=title, text_color=MUTED).pack(anchor="w", padx=12, pady=(4, 0))
            metric = ctk.CTkLabel(card, text="0", text_color=color,
                                  font=ctk.CTkFont(size=26, weight="bold"))
            metric.pack(anchor="w", padx=12, pady=(0, 5))
            self.metrics[title] = metric

        db_path = OFFLINE_DB if os.path.exists(OFFLINE_DB) else None
        self.map_widget = tkintermapview.TkinterMapView(overview, corner_radius=10, database_path=db_path)
        self.map_widget.grid(row=1, column=0, sticky="nsew")
        self.map_widget.set_tile_server(OSM_TILES)
        self.map_widget.set_position(*MAP_CENTER)
        self.map_widget.set_zoom(MAP_ZOOM)
        ctk.CTkLabel(overview, text="© OpenStreetMap katkıcıları", text_color=MUTED,
                     font=ctk.CTkFont(size=11)).grid(row=2, column=0, sticky="e")

        if db_path:
            self.log("Çevrimdışı harita yüklendi.")
        else:
            self.log("Harita: çevrimiçi. Çevrimdışı harita dosyası bulunamadı.")

        for building in self.registry.buildings.values():
            self.refresh_marker(building)
        self.refresh_alerts()

        self.refresh_sos()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(100, self.process_queue)
        self.after(5000, self.check_silence)

    def get_com_ports(self):
        ports = [port.device for port in serial.tools.list_ports.comports()]
        return ports if ports else ["Yok"]

    def refresh_ports(self):
        ports = self.get_com_ports()
        self.port_combo.configure(values=ports)
        self.port_combo.set(ports[0])

    def log(self, message):
        timestamp = datetime.now().strftime("%H:%M:%S")
        self.log_box.configure(state="normal")
        self.log_box.insert("end", f"[{timestamp}] {message}\n")
        if int(self.log_box.index("end-1c").split(".")[0]) > 300:
            self.log_box.delete("1.0", "2.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def toggle_connection(self):
        if self.is_running:
            self.disconnect()
            return
        port = self.port_combo.get()
        if port == "Yok":
            self.log("LoRa alıcısının seri portunu seçin.")
            return

        connection = None
        try:
            connection = serial.Serial(port, 115200, timeout=1, write_timeout=0.3)
            event_log = EventLog(DATA_DIR)
        except (OSError, serial.SerialException) as error:
            if connection is not None:
                connection.close()
            self.log(f"Bağlantı hatası: {error}")
            return

        self.serial_port = connection
        self.event_log = event_log
        self.serial_generation += 1
        self.gateway_seen = None
        self.is_running = True
        self.connect_btn.configure(text="Bağlantıyı kes", fg_color="#913D43")
        self.log(f"Alıcı bağlandı: {port}")
        self.refresh_alerts()
        threading.Thread(target=self.read_serial, args=(connection, self.serial_generation), daemon=True).start()

    def disconnect(self):
        self.is_running = False
        self.serial_generation += 1
        self.gateway_seen = None
        try:
            self.serial_port.close()
        except (OSError, serial.SerialException) as error:
            self.log(f"Port kapatma hatası: {error}")
        self.serial_port = None
        if self.event_log:
            self.event_log.close()
            self.event_log = None
        self.connect_btn.configure(text="Bağlan", fg_color=ACCENT)
        self.log("Alıcı bağlantısı kesildi.")
        self.refresh_alerts()

    def on_close(self):
        if self.demo_job is not None:
            self.after_cancel(self.demo_job)
        if self.is_running:
            self.disconnect()
        self.destroy()

    def save_state(self):
        try:
            self.registry.save(STATE_FILE)
        except OSError as e:
            self.log(f"Kayıt Hatası: {e}")

    def add_building_manual(self):
        bid = self.entry_id.get().strip()
        lat = self.entry_lat.get()
        lon = self.entry_lon.get()

        if not valid_building_id(bid) or not lat or not lon:
            self.log("Bina ID: 1–8 Latin harfi, rakam, tire veya alt çizgi. Enlem ve boylam zorunlu.")
            return

        try:
            lat = float(lat.replace(",", "."))
            lon = float(lon.replace(",", "."))
        except ValueError:
            self.log("Hata: Geçersiz koordinat.")
            return

        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            self.log("Hata: Koordinat aralık dışında.")
            return

        building = self.registry.add(bid, lat, lon)
        self.refresh_marker(building)
        self.refresh_alerts()
        self.save_state()
        self.refresh_sos()
        self.log(f"Bina Eklendi: {bid}")
        self.map_widget.set_position(lat, lon)

    @property
    def displayed_registry(self):
        return self.demo_registry if self.simulation_running else self.registry

    def refresh_marker(self, building):
        if self.displayed_registry.buildings.get(building.id) is not building:
            return
        old = self.markers.pop(building.id, None)
        if old:
            old.delete()
        if building.lat is None:
            return

        bid = building.id
        text = f"{bid} (sessiz)" if building.silent else bid
        self.markers[bid] = self.map_widget.set_marker(
            building.lat, building.lon, text=text,
            marker_color_circle=MARKER_COLORS.get(building.status, "grey"),
            marker_color_outside="black" if building.silent else "white",
            command=lambda m: self.show_building_details(bid))

    @property
    def displayed_history(self):
        return self.demo_history if self.simulation_running else self.live_history

    def show_building_details(self, bid):
        building = self.displayed_registry.buildings.get(bid)
        if building is None:
            return
        if building.lat is not None:
            self.map_widget.set_position(building.lat, building.lon)
        existing = self.twin_windows.get(bid)
        if existing is not None:
            existing.lift()
            existing.focus_set()
            return
        neighborhood = DEMO_LOCATIONS[bid][0] if self.simulation_running else None
        twin = BuildingTwin(self, building, self.displayed_history[bid], neighborhood)
        self.twin_windows[bid] = twin
        twin.protocol("WM_DELETE_WINDOW", lambda: self.twin_windows.pop(bid).destroy())

    def record_twin_frame(self, building, timestamp, *, simulated=False):
        history = self.demo_history if simulated else self.live_history
        history[building.id].append(TwinFrame.capture(building, timestamp))
        if self.simulation_running == simulated:
            twin = self.twin_windows.get(building.id)
            if twin is not None:
                twin.update_view()

    def refresh_alerts(self):
        buildings = self.displayed_registry.buildings.values()
        critical = sum(b.status in ("H", "Y") for b in buildings)
        offline = sum(b.silent for b in buildings)
        unmapped = sum(b.lat is None for b in buildings)
        for label, value in zip(self.metrics.values(), (len(buildings), critical, offline, unmapped)):
            label.configure(text=str(value))

        if self.simulation_running:
            self.mode_label.configure(text="TATBİKAT", fg_color=DEMO_COLOR)
            live_critical = sum(b.status in ("H", "Y") for b in self.registry.buildings.values())
            live_notice = f"\nGerçek kayıtlarda kritik: {live_critical}" if live_critical else ""
            self.alert_label.configure(text=self.demo_phase + live_notice)
        else:
            if not self.is_running:
                mode, color = "ALICI BAĞLI DEĞİL", "#33465B"
            elif self.gateway_seen is None:
                mode, color = "ALICI VERİSİ BEKLENİYOR", DEMO_COLOR
            elif time.monotonic() - self.gateway_seen > 130:
                mode, color = "ALICI SESSİZ", "#913D43"
            else:
                mode, color = "ALICI ETKİN", ACCENT
            self.mode_label.configure(text=mode, fg_color=color)
            self.alert_label.configure(text="Bina listesi · müdahale önceliğine göre",
                                       text_color=MUTED)

        query = self.search.get().strip().casefold()
        selected = self.status_filter.get()
        rows = []
        for building in sorted(buildings, key=lambda b: (-b.priority, b.id)):
            neighborhood = DEMO_LOCATIONS[building.id][0] if self.simulation_running else ""
            if query not in f"{building.id} {neighborhood}".casefold():
                continue
            if selected == "Öncelikli" and not building.priority:
                continue
            if selected == "Kritik" and building.status not in ("H", "Y"):
                continue
            if selected == "Sinyal yok" and not building.silent:
                continue
            if selected == "Konumsuz" and building.lat is not None:
                continue
            status = STATUS_LABELS[building.status]
            suffix = " · Sinyal yok" if building.silent else ""
            if building.lat is None:
                suffix += " · Konumsuz"
            name = neighborhood or building.id
            rows.append((building.id, f"{name}  ·  {status}{suffix}",
                         COLUMN_COLORS[building.status]))

        if rows == getattr(self, "displayed_rows", None):
            return
        self.displayed_rows = rows
        for child in self.triage_frame.winfo_children():
            child.destroy()
        if not rows:
            message = "Henüz bina kaydı yok." if not buildings else "Eşleşen bina bulunamadı."
            ctk.CTkLabel(self.triage_frame, text=message, text_color=MUTED).pack(pady=8)
        for bid, label, color in rows:
            ctk.CTkButton(self.triage_frame, text=label, anchor="w", height=30,
                          fg_color="#1B2C40", hover_color="#2A415A", text_color=color,
                          command=lambda b=bid: self.show_building_details(b)).pack(fill="x", pady=2)

    def handle_packet(self, pkt):
        is_new = pkt["id"] not in self.registry.buildings
        now = time.time()
        previous = self.registry.buildings.get(pkt["id"])
        received = previous.received if previous is not None else 0
        building, changed = self.registry.ingest(pkt, now)
        if changed or building.received != received:
            self.record_twin_frame(building, now)
        if changed or is_new:
            self.refresh_marker(building)
            self.refresh_alerts()
            self.save_state()
        if is_new and building.lat is None:
            self.log(f"Yeni bina: {building.id} · konum bekleniyor")
        if self.event_log:
            try:
                self.event_log.write(pkt)
            except OSError as error:
                self.log(f"Telemetri kaydedilemedi: {error}")

    def process_queue(self):
        for _ in range(100):
            try:
                generation, kind, payload = self.rx_queue.get_nowait()
            except queue.Empty:
                break
            if generation != self.serial_generation:
                continue
            if kind == "error":
                self.log(f"Seri port hatası: {payload}")
                self.disconnect()
                continue
            if payload.startswith("SOS1|"):
                self.receive_sos(payload)
                continue
            pkt = parse_line(payload)
            if pkt:
                self.gateway_seen = time.monotonic()
                self.log(f"RX · {pkt['id']} · {STATUS_LABELS[pkt['s']]}")
                self.handle_packet(pkt)
            elif payload.startswith("GW|up="):
                self.gateway_seen = time.monotonic()
                self.refresh_alerts()
                self.log(payload)
            elif payload.startswith("HATA"):
                self.log(payload)
        self.after(100, self.process_queue)

    def receive_sos(self, line):
        report = parse_sos(line, int(time.time()))
        if report is None:
            return
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            _, is_new = self.sos_inbox.receive(report)
        except (OSError, sqlite3.Error, ValueError) as error:
            self.log(f"SOS kaydedilemedi: {error}")
            return

        self.gateway_seen = time.monotonic()
        if is_new:
            self.log(f"SOS alındı · {report.node} · {report.source}")
            if self.simulation_running:
                self.sos_received_in_demo = True
        try:
            self.serial_port.write(f"SACK1|{report.message_id}\n".encode("ascii"))
        except (OSError, serial.SerialException) as error:
            self.log(f"SOS onayı seri porta yazılamadı: {error}")
        self.refresh_sos()

    def open_sos_inbox(self):
        if self.sos_received_in_demo:
            self.sos_show_live = True
            self.sos_received_in_demo = False
        if self.sos_window is None or not self.sos_window.winfo_exists():
            self.sos_window = ctk.CTkToplevel(self)
            self.sos_window.geometry("580x430")
            self.sos_view_button = ctk.CTkButton(self.sos_window, text="", command=self.toggle_sos_view)
            self.sos_view_button.pack(pady=(10, 0))
            self.sos_list = ctk.CTkScrollableFrame(self.sos_window, fg_color=PANEL)
            self.sos_list.pack(fill="both", expand=True, padx=12, pady=12)
        self.refresh_sos()
        self.sos_window.lift()

    def toggle_sos_view(self):
        self.sos_show_live = not self.sos_show_live
        self.refresh_sos()

    def refresh_sos(self):
        if self.simulation_running:
            reports = self.demo_sos
        else:
            try:
                reports = self.sos_inbox.recent() if os.path.exists(self.sos_inbox.path) else []
            except sqlite3.Error as error:
                self.log(f"SOS kayıtları okunamadı: {error}")
                return
        for marker in self.sos_markers:
            marker.delete()
        self.sos_markers.clear()
        badge = "Canlı SOS" if self.sos_received_in_demo else f"SOS · {len(reports)}"
        self.sos_button.configure(text=badge)
        for report in reports:
            location = report.location(self.displayed_registry)
            if location is not None:
                marker = self.map_widget.set_marker(*location, text=f"SOS · {report.node}",
                    marker_color_circle="#F85B85", marker_color_outside="#852842",
                    command=lambda _: self.open_sos_inbox())
                self.sos_markers.append(marker)

        if self.sos_window is None or not self.sos_window.winfo_exists():
            return
        showing_demo = self.simulation_running and not self.sos_show_live
        registry = self.demo_registry if showing_demo else self.registry
        if self.simulation_running:
            self.sos_view_button.configure(text="Canlı kayıtları aç" if showing_demo else "Tatbikat kayıtlarını aç")
            if not self.sos_view_button.winfo_manager():
                self.sos_view_button.pack(before=self.sos_list, pady=(10, 0))
        else:
            self.sos_view_button.pack_forget()
        if self.simulation_running and self.sos_show_live:
            try:
                reports = self.sos_inbox.recent() if os.path.exists(self.sos_inbox.path) else []
            except sqlite3.Error as error:
                self.log(f"SOS kayıtları okunamadı: {error}")
                return
        self.sos_window.title("SOS · Altınordu tatbikatı" if showing_demo else "SOS · Koordinasyon kayıtları")
        for child in self.sos_list.winfo_children():
            child.destroy()
        if not reports:
            ctk.CTkLabel(self.sos_list, text="Henüz SOS kaydı yok.").pack(pady=12)
        for report in reports:
            received = datetime.fromtimestamp(report.received).strftime("%d.%m %H:%M:%S")
            fix = datetime.fromtimestamp(report.fix_time).strftime("%d.%m %H:%M:%S") if report.fix_time else ""
            location = report.location(registry)
            details = f"Alındı {received} · {report.source}"
            if fix:
                details += f" · Ölçüm {fix}"
            if location is not None:
                details += f"\n{location[0]:.6f}, {location[1]:.6f}"
            else:
                details += " · Düğüm koordinatı kayıtlı değil"
            card = ctk.CTkFrame(self.sos_list)
            card.pack(fill="x", pady=4)
            ctk.CTkLabel(card, text=f"{report.node} · {report.message_id[-8:]}",
                         font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10)
            ctk.CTkLabel(card, text=details, justify="left", wraplength=460).pack(anchor="w", padx=10)
            if location is not None:
                ctk.CTkButton(card, text="Haritada göster", width=100,
                    command=lambda point=location: self.map_widget.set_position(*point)).pack(anchor="w", padx=10, pady=6)

    def check_silence(self):
        now = time.time()
        newly = self.registry.check_silence(now)
        for building in newly:
            self.log(f"Sinyal alınamıyor: {building.id}")
            self.record_twin_frame(building, now)
            self.refresh_marker(building)
        self.refresh_alerts()
        self.after(5000, self.check_silence)

    def toggle_simulation(self):
        for twin in self.twin_windows.values():
            twin.destroy()
        self.twin_windows.clear()
        self.search.set("")
        self.status_filter.set("Tüm binalar")
        self.simulation_running = not self.simulation_running
        self.demo_sos.clear()
        self.sos_show_live = False
        self.sos_received_in_demo = False
        self.refresh_sos()
        for field in (self.entry_id, self.entry_lat, self.entry_lon, self.add_btn):
            field.configure(state="disabled" if self.simulation_running else "normal")
        for marker in self.markers.values():
            marker.delete()
        self.markers.clear()
        if self.simulation_running:
            self.demo_registry = Registry()
            self.demo_history.clear()
            for bid, (_, lat, lon) in DEMO_LOCATIONS.items():
                self.demo_registry.add(bid, lat, lon)
            self.map_widget.set_position(*MAP_CENTER)
            self.map_widget.set_zoom(MAP_ZOOM)
            self.sim_btn.configure(text="Tatbikatı bitir")
            self.run_demo_step(0)
        else:
            if self.demo_job is not None:
                self.after_cancel(self.demo_job)
                self.demo_job = None
            self.sim_btn.configure(text="Tatbikatı başlat")
            for building in self.registry.buildings.values():
                self.refresh_marker(building)
            self.log("Tatbikat bitti.")
            self.refresh_alerts()

    def run_demo_step(self, step):
        self.demo_job = None
        name, readings = DEMO_STEPS[step]
        self.demo_phase = f"Tatbikat {step + 1}/{len(DEMO_STEPS)} · {name}"
        now = time.time()
        if step == 2:
            self.demo_sos = [
                parse_sos("SOS1|0000000000000001|SIM-01|0|0|0", int(now)),
                parse_sos(f"SOS1|0000000000000002|SIM-03|409829000|378941000|{int(now) - 480}", int(now)),
            ]
            self.refresh_sos()
            silent_building = self.demo_registry.buildings["SIM-03"]
            silent_building.silent = True
            self.record_twin_frame(silent_building, now, simulated=True)
        for bid, columns in readings.items():
            status = max(columns, key="NSHY".index)
            accel = {"N": 0.2, "S": 2.4, "H": 4.6, "Y": 7.1}[status]
            tilt = {"N": 0.4, "S": 3.2, "H": 21.0, "Y": 52.0}[status]
            pkt = parse_line(f'{{"id":"{bid}","s":"{status}","a":{accel},"e":{tilt},"c":"{columns}"}}')
            building, _ = self.demo_registry.ingest(pkt, now)
            self.record_twin_frame(building, now, simulated=True)
        for building in self.demo_registry.buildings.values():
            self.refresh_marker(building)
        self.log(self.demo_phase)
        self.refresh_alerts()
        if step + 1 < len(DEMO_STEPS):
            self.demo_job = self.after(3500, self.run_demo_step, step + 1)

    def read_serial(self, connection, generation):
        try:
            while connection.is_open:
                line = connection.readline().decode("utf-8", errors="replace").strip()
                if line:
                    self.rx_queue.put((generation, "line", line))
        except (OSError, serial.SerialException) as error:
            self.rx_queue.put((generation, "error", str(error)))


if __name__ == "__main__":
    app = QuakeTechDashboard()
    app.mainloop()
