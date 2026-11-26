import serial
import serial.tools.list_ports
import threading
import time

def monitor_port(port_name):
    print(f"[{port_name}] Bağlanılıyor...", flush=True)
    try:
        ser = serial.Serial(port_name, 115200, timeout=1)
        print(f"[{port_name}] BAĞLANDI (115200 baud)", flush=True)
        while True:
            try:
                if ser.in_waiting:
                    line = ser.readline().decode('utf-8', errors='ignore').strip()
                    if line:
                        print(f"[{port_name}] {line}", flush=True)
                time.sleep(0.01)
            except Exception as e:
                print(f"[{port_name}] Okuma Hatası: {e}", flush=True)
                break
    except Exception as e:
        print(f"[{port_name}] Bağlantı Hatası: {e}", flush=True)

if __name__ == "__main__":
    print("--- Seri Port Monitörü Başlatılıyor ---", flush=True)
    print("Mevcut portlar taranıyor...", flush=True)
    
    ports = serial.tools.list_ports.comports()
    
    if not ports:
        print("HİÇBİR CİHAZ BULUNAMADI! Lütfen USB bağlantısını kontrol edin.", flush=True)
    else:
        for p in ports:
            print(f"Bulunan Port: {p.device} ({p.description})", flush=True)
            # Her port için bir thread başlat
            t = threading.Thread(target=monitor_port, args=(p.device,), daemon=True)
            t.start()
            
    # Ana döngüyü canlı tut
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nMonitör kapatılıyor...")
