"""Live building twin and session replay for the SismoAğ desktop panel."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import cos, radians, sin

import customtkinter as ctk

from sismoag_core import STATUS_LABELS

BACKGROUND = "#0B1420"
SURFACE = "#142233"
TEXT = "#E1ECFA"
MUTED = "#A5B6CB"
STATUS_COLORS = {"N": "#70DDB0", "S": "#FFCB63", "H": "#FF9D68", "Y": "#FF8E93", "K": "#A5B6CB"}


@dataclass(frozen=True)
class TwinFrame:
    timestamp: float
    status: str
    columns: tuple
    silent: bool
    accel: float
    tilt: float
    priority: int
    last_seen: float | None
    rssi: int | None
    snr: float | None
    received: int
    lost: int

    @classmethod
    def capture(cls, building, timestamp):
        return cls(timestamp, building.status, tuple(building.cols), building.silent,
                   building.accel, building.tilt, building.priority, building.last_seen,
                   building.rssi, building.snr, building.received, building.lost)


class ColumnModel(ctk.CTkCanvas):
    """Rotatable architectural cutaway with six monitored columns."""

    def __init__(self, parent):
        super().__init__(parent, bg=BACKGROUND, highlightthickness=0, height=250, cursor="fleur")
        self.columns = ("K",) * 6
        self.drag_origin = None
        self.yaw = 0.0
        self.pitch = 0.0
        self.bind("<Configure>", lambda _: self.draw())
        self.bind("<ButtonPress-1>", self.start_drag)
        self.bind("<B1-Motion>", self.rotate)
        self.bind("<ButtonRelease-1>", self.end_drag)
        self.reset_view()

    def reset_view(self):
        self.yaw = radians(-29)
        self.pitch = radians(25)
        self.draw()

    def start_drag(self, event):
        self.drag_origin = (event.x, event.y)

    def end_drag(self, _):
        self.drag_origin = None

    def rotate(self, event):
        if self.drag_origin is None:
            return
        x, y = self.drag_origin
        self.yaw += (event.x - x) * 0.012
        self.pitch = min(radians(75), max(radians(14), self.pitch + (event.y - y) * 0.008))
        self.drag_origin = (event.x, event.y)
        self.draw()

    def show_columns(self, columns):
        self.columns = tuple(columns)
        self.draw()

    def draw(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        if width < 20 or height < 20:
            return
        scale = min(width / 10.5, height / 7.3)
        cy, sy = cos(self.yaw), sin(self.yaw)
        cp, sp = cos(self.pitch), sin(self.pitch)
        faces = []

        def project(x, y, z):
            side, forward = x * cy - y * sy, x * sy + y * cy
            return (width / 2 + scale * side,
                    height * 0.60 + scale * (forward * sp - (z - 0.8) * cp),
                    forward * cp + z * sp)

        def face(vertices, color, outline=""):
            points = [project(*vertex) for vertex in vertices]
            depth = sum(point[2] for point in points) / len(points)
            faces.append((depth, points, color, outline))

        def box(x0, x1, y0, y1, z0, z1, material):
            top, side_x, side_y = material
            x = x1 if sy >= 0 else x0
            y = y1 if cy >= 0 else y0
            face(((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)), top)
            face(((x, y0, z0), (x, y1, z0), (x, y1, z1), (x, y0, z1)), side_x)
            face(((x0, y, z0), (x1, y, z0), (x1, y, z1), (x0, y, z1)), side_y)

        foundation = ("#667279", "#36454E", "#475861")
        concrete = ("#DED9CF", "#898A85", "#B6B2A7")
        beam = ("#CEC8BD", "#747872", "#A7A59B")
        trim = ("#8397A2", "#465865", "#607783")
        glass = ("#6B9BAD", "#33586A", "#426F82")

        # Draw the ground first so the cutaway stays anchored through rotation.
        ground = [project(x, y, -0.39) for x, y in ((-4.5, -2.8), (4.5, -2.8), (4.5, 2.8), (-4.5, 2.8))]
        self.create_polygon(*[axis for point in ground for axis in point[:2]], fill="#172637", outline="#263A4D")
        for x in (-4, -3, -2, -1, 0, 1, 2, 3, 4):
            self.create_line(*project(x, -2.8, -0.38)[:2], *project(x, 2.8, -0.38)[:2], fill="#23374A")

        # Segment large slabs so nearby surfaces occlude the right part of the floor.
        for x in range(-4, 4):
            for y in range(-2, 2):
                box(x, x + 1, y, y + 1, -0.36, -0.12, foundation)
                floor = "#A6A49A" if (x + y) % 2 else "#AEABA1"
                box(x, x + 1, y, y + 1, -0.12, 0, (floor, "#646964", "#80857D"))

        # The façade furthest from the camera remains in place while the near side is cut away.
        back = -1 if cy >= 0 else 1
        wall_y = back * 1.88
        y0, y1 = sorted((wall_y, wall_y + back * 0.08))
        for bay in range(6):
            x0 = -3.8 + bay * 1.27
            box(x0, x0 + 1.20, y0, y1, 0, 0.52, concrete)
            box(x0, x0 + 1.20, y0, y1, 0.55, 2.16, glass)
            box(x0 + 0.55, x0 + 0.63, y0 - 0.03, y1 + 0.03, 0.52, 2.20, trim)
            box(x0, x0 + 1.20, y0 - 0.03, y1 + 0.03, 1.54, 1.59, trim)
            box(x0, x0 + 1.20, y0, y1, 2.19, 2.48, concrete)

        for y in (-1.42, 1.42):
            for x0, x1 in ((-3.8, -2.65), (-2.65, 0), (0, 2.65), (2.65, 3.8)):
                box(x0, x1, y - 0.14, y + 0.14, 2.44, 2.75, beam)
        for x in (-2.65, 0, 2.65):
            box(x - 0.14, x + 0.14, -1.55, 1.55, 2.46, 2.74, beam)
        for x in range(-4, 4):
            roof_y0, roof_y1 = sorted((back * 1.25, back * 2.04))
            box(x, x + 1, roof_y0, roof_y1, 2.74, 2.91, beam)

        tags = []
        for index, (x, y) in enumerate((x, y) for y in (-1.42, 1.42) for x in (-2.65, 0, 2.65)):
            code = self.columns[index] if index < len(self.columns) else "K"
            color = STATUS_COLORS.get(code, MUTED)
            box(x - 0.25, x + 0.25, y - 0.24, y + 0.24, 0, 0.15, beam)
            box(x - 0.17, x + 0.17, y - 0.16, y + 0.16, 0.15, 2.48, concrete)
            box(x - 0.19, x + 0.19, y - 0.18, y + 0.18, 1.33, 1.51, (color, color, color))
            tag_x, tag_y, _ = project(x, y, 1.65)
            tags.append((tag_x, tag_y, index, color))

        for _, points, color, outline in sorted(faces, key=lambda item: item[0]):
            self.create_polygon(*[axis for point in points for axis in point[:2]], fill=color, outline=outline)
        for x, y, index, color in tags:
            self.create_rectangle(x - 11, y - 9, x + 11, y + 7, fill=BACKGROUND, outline=color)
            self.create_text(x, y - 1, text=f"K{index + 1}", fill=color, font=("Arial", 9, "bold"))


class BuildingTwin(ctk.CTkToplevel):
    def __init__(self, parent, building, history, neighborhood=None):
        super().__init__(parent)
        self.title(f"SismoAğ · Dijital ikiz · {building.id}")
        self.geometry("780x865")
        self.minsize(620, 720)
        self.configure(fg_color=BACKGROUND)
        self.building = building
        self.history = history
        self.frames = []
        self.replay_frame = None

        heading = ctk.CTkFrame(self, fg_color="transparent")
        heading.pack(fill="x", padx=20, pady=(16, 8))
        ctk.CTkLabel(heading, text=f"{building.id}  /  Dijital ikiz",
                     font=ctk.CTkFont(size=25, weight="bold")).pack(anchor="w")
        source = f"Altınordu tatbikatı · {neighborhood}" if neighborhood else "LoRa telemetrisi"
        ctk.CTkLabel(heading, text=source, text_color=MUTED).pack(anchor="w")
        self.summary = ctk.CTkLabel(heading, text="", font=ctk.CTkFont(size=15, weight="bold"))
        self.summary.pack(anchor="w", pady=(4, 0))
        self.telemetry = ctk.CTkLabel(heading, text="", text_color=MUTED, anchor="w")
        self.telemetry.pack(fill="x")
        self.link = ctk.CTkLabel(heading, text="", text_color=MUTED, anchor="w")
        self.link.pack(fill="x")

        plan = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=10)
        plan.pack(fill="x", padx=20, pady=6)
        ctk.CTkLabel(plan, text="3B betonarme kesit · Sürükleyerek döndür", text_color=MUTED).grid(
            row=0, column=0, columnspan=2, sticky="w", padx=12, pady=6)
        self.model = ColumnModel(plan)
        self.model.grid(row=1, column=0, columnspan=3, sticky="ew", padx=6, pady=(0, 3))
        ctk.CTkButton(plan, text="Açıyı sıfırla", width=92, height=24, fg_color="#28425E",
                      command=self.model.reset_view).grid(row=0, column=2, sticky="e", padx=8)
        self.columns = []
        for index in range(6):
            col = index % 3
            plan.grid_columnconfigure(col, weight=1, uniform="column")
            tile = ctk.CTkLabel(plan, text="", height=34, corner_radius=6, fg_color="#20344A")
            tile.grid(row=2 + index // 3, column=col, sticky="ew", padx=6, pady=4)
            self.columns.append(tile)

        self.chart = ctk.CTkCanvas(self, bg=SURFACE, highlightthickness=0, height=190)
        self.chart.pack(fill="both", expand=True, padx=20, pady=6)
        self.chart.bind("<Configure>", lambda _: self.draw_chart())

        controls = ctk.CTkFrame(self, fg_color="transparent")
        controls.pack(fill="x", padx=20, pady=(0, 4))
        self.slider = ctk.CTkSlider(controls, from_=0, to=1, command=self.seek)
        self.slider.pack(side="left", fill="x", expand=True, padx=(0, 12))
        self.live = ctk.CTkButton(controls, text="Canlıya dön", width=105, command=self.follow_live)
        self.live.pack(side="right")
        self.time_label = ctk.CTkLabel(self, text="", text_color=MUTED, anchor="w")
        self.time_label.pack(fill="x", padx=20, pady=(0, 8))

        self.update_view()

    def seek(self, position):
        if len(self.frames) > 1:
            self.replay_frame = self.frames[round(position)]
            self.update_view()

    def follow_live(self):
        self.replay_frame = None
        self.update_view()

    def update_view(self):
        self.frames = list(self.history)
        if self.replay_frame is not None and self.replay_frame not in self.frames:
            self.replay_frame = self.frames[0] if self.frames else None
        frame = self.replay_frame or (self.frames[-1] if self.frames else TwinFrame.capture(self.building, 0))
        status = STATUS_LABELS.get(frame.status, "Veri Yok")
        signal = " · Sinyal yok" if frame.silent else ""
        if not self.frames:
            signal = " · Bu oturumda paket yok"
        self.summary.configure(text=f"{status}{signal}   /   Öncelik {frame.priority}",
                               text_color=STATUS_COLORS.get(frame.status, MUTED))
        metrics = f"Tepe ivme {frame.accel:.2f} m/s²   ·   En büyük eğim {frame.tilt:.1f}°" if frame.last_seen is not None else "Ölçüm bekleniyor"
        self.telemetry.configure(text=metrics)
        link = f"Paketler: {frame.received} alındı · {frame.lost} kayıp" if frame.received else ""
        if frame.rssi is not None and frame.snr is not None:
            link += f"   /   RSSI {frame.rssi} dBm · SNR {frame.snr:.1f} dB"
        self.link.configure(text=link)
        self.model.show_columns(frame.columns)
        for index, tile in enumerate(self.columns):
            code = frame.columns[index] if index < len(frame.columns) else "K"
            tile.configure(text=f"K{index + 1}  ·  {STATUS_LABELS.get(code, 'Veri Yok')}",
                           text_color=STATUS_COLORS.get(code, MUTED))

        last = max(0, len(self.frames) - 1)
        self.slider.configure(to=max(1, last), number_of_steps=max(1, last),
                              state="normal" if last else "disabled")
        self.slider.set(self.frames.index(self.replay_frame) if self.replay_frame else last)
        self.live.configure(state="normal" if self.replay_frame else "disabled")
        mode = "Oturum kaydı" if self.replay_frame else "Canlı görünüm"
        timestamp = datetime.fromtimestamp(frame.timestamp).strftime("%H:%M:%S") if self.frames else "—"
        last_packet = datetime.fromtimestamp(frame.last_seen).strftime("%H:%M:%S") if frame.last_seen is not None else "—"
        self.time_label.configure(text=f"{mode}   ·   Görünüm {timestamp}   ·   Son paket {last_packet}")
        self.draw_chart()

    def draw_chart(self):
        canvas = self.chart
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width < 100 or height < 60:
            return
        left, right = 49, width - 18
        top, bottom = 42, height - 24
        for label, field, color, row in (("İvme · m/s²", "accel", "#65D6EC", 0),
                                         ("Eğim · °", "tilt", "#FFC66B", 1)):
            y0 = top + row * (bottom - top) / 2
            y1 = top + (row + 1) * (bottom - top) / 2 - 8
            canvas.create_text(left, y0 - 8, text=label, fill=color, anchor="sw", font=("Arial", 11))
            canvas.create_line(left, y1, right, y1, fill="#36516D")
            values = [getattr(frame, field) for frame in self.frames]
            if not values:
                continue
            floor = min(0.0, min(values))
            limit = max(1.0, max(values))
            canvas.create_text(left - 6, y0, text=f"{limit:g}", fill=MUTED, anchor="e", font=("Arial", 9))
            step = (right - left) / max(1, len(values) - 1)
            points = [(left + i * step, y1 - (y1 - y0) * (v - floor) / (limit - floor)) for i, v in enumerate(values)]
            if len(points) > 1:
                canvas.create_line(*[axis for point in points for axis in point], fill=color, width=2)
            cursor = self.frames.index(self.replay_frame) if self.replay_frame else len(points) - 1
            x, y = points[cursor]
            canvas.create_oval(x - 3, y - 3, x + 3, y + 3, fill=color, outline="")
        footer = "Oturum örnekleri · eskiden yeniye" if self.frames else "İlk telemetri paketi bekleniyor"
        canvas.create_text(left, height - 8, text=footer, fill=MUTED, anchor="sw", font=("Arial", 10))
