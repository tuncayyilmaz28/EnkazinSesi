import tkintermapview
import customtkinter

root = customtkinter.CTk()
map_widget = tkintermapview.TkinterMapView(root)
marker = map_widget.set_marker(41.0, 29.0, text="Test")

print("Marker DIR:", dir(marker))
print("Marker Position:", getattr(marker, "position", "Not Found"))
print("Marker Delete:", getattr(marker, "delete", "Not Found"))

root.destroy()
