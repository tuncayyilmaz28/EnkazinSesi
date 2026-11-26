package org.sismoag.sos;

import android.Manifest;
import android.annotation.SuppressLint;
import android.app.Activity;
import android.bluetooth.*;
import android.bluetooth.le.*;
import android.content.pm.PackageManager;
import android.location.Location;
import android.location.LocationManager;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelUuid;
import android.util.Base64;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Collections;
import java.util.Locale;
import java.util.UUID;

@SuppressLint("MissingPermission")
public final class SosActivity extends Activity {
    private static final UUID SERVICE = UUID.fromString("6a510001-7e5d-4e9d-a86b-3e9d49250001");
    private static final UUID REQUEST = UUID.fromString("6a510001-7e5d-4e9d-a86b-3e9d49250002");
    private static final UUID STATUS = UUID.fromString("6a510001-7e5d-4e9d-a86b-3e9d49250003");
    private final Handler handler = new Handler(Looper.getMainLooper());
    private Button send;
    private TextView status;
    private BluetoothLeScanner scanner;
    private BluetoothGatt connection;
    private BluetoothGattCharacteristic receipt;
    private CancellationSignal gpsRequest;
    private byte[] packet;
    private String messageId;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        int inset = Math.round(28 * getResources().getDisplayMetrics().density);
        layout.setPadding(inset, inset * 2, inset, inset);
        TextView title = new TextView(this);
        title.setText("SismoAğ SOS");
        title.setTextSize(30);
        layout.addView(title);
        status = new TextView(this);
        status.setText("Altınordu prototipi · Yakındaki SismoAğ düğümüne Bluetooth ile bağlanır.");
        status.setTextSize(18);
        layout.addView(status);
        send = new Button(this);
        send.setText("SOS gönder");
        send.setOnClickListener(view -> requestSend());
        layout.addView(send);
        setContentView(layout);
    }

    private boolean allowed(String permission) {
        return checkSelfPermission(permission) == PackageManager.PERMISSION_GRANTED;
    }

    private void requestSend() {
        if (!allowed(Manifest.permission.BLUETOOTH_SCAN) || !allowed(Manifest.permission.BLUETOOTH_CONNECT)) {
            requestPermissions(new String[]{Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT}, 1);
            return;
        }
        if (packet == null && !allowed(Manifest.permission.ACCESS_FINE_LOCATION)) {
            requestPermissions(new String[]{Manifest.permission.ACCESS_FINE_LOCATION, Manifest.permission.ACCESS_COARSE_LOCATION}, 2);
            return;
        }
        prepare();
    }

    @Override public void onRequestPermissionsResult(int code, String[] permissions, int[] grants) {
        super.onRequestPermissionsResult(code, permissions, grants);
        if (code == 1 && allowed(Manifest.permission.BLUETOOTH_SCAN) && allowed(Manifest.permission.BLUETOOTH_CONNECT)) {
            requestSend();
        } else if (code == 2) {
            prepare();
        } else {
            status.setText("Yakındaki cihazlar izni gerekli.");
        }
    }

    private void prepare() {
        send.setEnabled(false);
        if (packet == null) {
            String saved = getPreferences(MODE_PRIVATE).getString("pending", null);
            if (saved != null) packet = Base64.decode(saved, Base64.NO_WRAP);
        }
        if (packet != null || !allowed(Manifest.permission.ACCESS_FINE_LOCATION)) {
            startScan(null);
            return;
        }
        LocationManager manager = getSystemService(LocationManager.class);
        Location last = manager.getLastKnownLocation(LocationManager.GPS_PROVIDER);
        if (!manager.isProviderEnabled(LocationManager.GPS_PROVIDER)) {
            startScan(last);
            return;
        }
        status.setText("GPS konumu bekleniyor…");
        gpsRequest = new CancellationSignal();
        Runnable fallback = () -> {
            if (gpsRequest == null) return;
            gpsRequest.cancel();
            gpsRequest = null;
            startScan(last);
        };
        handler.postDelayed(fallback, 5000);
        manager.getCurrentLocation(LocationManager.GPS_PROVIDER, gpsRequest, getMainExecutor(), fix -> {
            if (gpsRequest == null) return;
            gpsRequest = null;
            handler.removeCallbacks(fallback);
            startScan(fix == null ? last : fix);
        });
    }

    private void startScan(Location fix) {
        BluetoothManager manager = getSystemService(BluetoothManager.class);
        BluetoothAdapter adapter = manager.getAdapter();
        if (adapter == null || !adapter.isEnabled()) {
            finishAttempt("Bluetooth’u açıp tekrar deneyin.", false);
            return;
        }
        if (packet == null) {
            byte[] randomId = new byte[8];
            new SecureRandom().nextBytes(randomId);
            ByteBuffer data = ByteBuffer.allocate(20).order(ByteOrder.LITTLE_ENDIAN);
            data.put(randomId);
            data.putInt(fix == null ? 0 : (int) Math.round(fix.getLatitude() * 1e7));
            data.putInt(fix == null ? 0 : (int) Math.round(fix.getLongitude() * 1e7));
            data.putInt(fix == null ? 0 : (int) (fix.getTime() / 1000));
            packet = data.array();
            if (!getPreferences(MODE_PRIVATE).edit().putString("pending",
                    Base64.encodeToString(packet, Base64.NO_WRAP)).commit()) {
                packet = null;
                finishAttempt("SOS telefonda kaydedilemedi.", false);
                return;
            }
        }
        StringBuilder id = new StringBuilder();
        for (int i = 0; i < 8; i++) id.append(String.format(Locale.ROOT, "%02x", packet[i] & 255));
        messageId = id.toString();

        scanner = adapter.getBluetoothLeScanner();
        if (scanner == null) {
            finishAttempt("Bluetooth taraması başlatılamadı.", false);
            return;
        }
        ScanFilter filter = new ScanFilter.Builder().setServiceUuid(new ParcelUuid(SERVICE)).build();
        ScanSettings settings = new ScanSettings.Builder().setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY).build();
        status.setText("Yakındaki SismoAğ düğümü aranıyor…");
        scanner.startScan(Collections.singletonList(filter), settings, scan);
        handler.postDelayed(scanTimeout, 12000);
    }

    private final Runnable scanTimeout = () -> finishAttempt("Yakında SismoAğ düğümü bulunamadı.", false);
    private final Runnable deliveryTimeout = () -> finishAttempt("Teslim onayı gelmedi. Aynı SOS yeniden denenebilir.", false);
    private final Runnable poll = () -> {
        if (connection != null && !connection.readCharacteristic(receipt)) {
            finishAttempt("Onay okunamadı. Aynı SOS yeniden denenebilir.", false);
        }
    };

    private void stopScan() {
        if (scanner != null) scanner.stopScan(scan);
        scanner = null;
        handler.removeCallbacks(scanTimeout);
    }

    private final ScanCallback scan = new ScanCallback() {
        @Override public void onScanResult(int type, ScanResult result) {
            handler.post(() -> {
                if (scanner == null) return;
                stopScan();
                status.setText("SismoAğ düğümüne bağlanılıyor…");
                connection = result.getDevice().connectGatt(SosActivity.this, false, gatt, BluetoothDevice.TRANSPORT_LE);
                handler.postDelayed(deliveryTimeout, 240000);
            });
        }
        @Override public void onScanFailed(int error) {
            handler.post(() -> {
                if (scanner != null) finishAttempt("Bluetooth taraması başarısız.", false);
            });
        }
    };

    private final BluetoothGattCallback gatt = new BluetoothGattCallback() {
        @Override public void onConnectionStateChange(BluetoothGatt link, int code, int state) {
            handler.post(() -> {
                if (link != connection) return;
                if (code == BluetoothGatt.GATT_SUCCESS && state == BluetoothProfile.STATE_CONNECTED &&
                        link.discoverServices()) return;
                finishAttempt("Bluetooth bağlantısı kesildi. Aynı SOS yeniden denenebilir.", false);
            });
        }
        @Override public void onServicesDiscovered(BluetoothGatt link, int code) {
            handler.post(() -> {
                if (link != connection) return;
                BluetoothGattService service = link.getService(SERVICE);
                if (code != BluetoothGatt.GATT_SUCCESS || service == null) {
                    finishAttempt("SOS hizmeti bulunamadı.", false);
                    return;
                }
                BluetoothGattCharacteristic request = service.getCharacteristic(REQUEST);
                receipt = service.getCharacteristic(STATUS);
                if (request == null || receipt == null) {
                    finishAttempt("SOS hizmeti eksik.", false);
                    return;
                }
                request.setWriteType(BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT);
                request.setValue(packet);
                if (!link.writeCharacteristic(request)) finishAttempt("SOS düğüme yazılamadı.", false);
            });
        }
        @Override public void onCharacteristicWrite(BluetoothGatt link, BluetoothGattCharacteristic characteristic, int code) {
            handler.post(() -> {
                if (link != connection) return;
                if (code != BluetoothGatt.GATT_SUCCESS) {
                    finishAttempt("SOS düğüme yazılamadı.", false);
                    return;
                }
                status.setText("Bluetooth yazımı tamamlandı. Panel onayı bekleniyor…");
                handler.postDelayed(poll, 1000);
            });
        }
        @Override public void onCharacteristicRead(BluetoothGatt link, BluetoothGattCharacteristic characteristic, int code) {
            if (Build.VERSION.SDK_INT < 33) readReceipt(link, characteristic.getValue(), code);
        }
        @Override public void onCharacteristicRead(BluetoothGatt link, BluetoothGattCharacteristic characteristic,
                                                   byte[] value, int code) {
            readReceipt(link, value, code);
        }
        private void readReceipt(BluetoothGatt link, byte[] value, int code) {
            String reply = value == null ? "" : new String(value, StandardCharsets.US_ASCII);
            handler.post(() -> {
                if (link != connection) return;
                if (code == BluetoothGatt.GATT_SUCCESS && reply.equals("D" + messageId)) {
                    finishAttempt("SOS koordinasyon paneline ulaştı.", true);
                } else if (reply.equals("B" + messageId) || reply.equals("F" + messageId)) {
                    finishAttempt("Teslim onayı alınamadı. Aynı SOS yeniden denenebilir.", false);
                } else {
                    handler.postDelayed(poll, 1500);
                }
            });
        }
    };

    private void finishAttempt(String message, boolean delivered) {
        stopScan();
        handler.removeCallbacks(poll);
        handler.removeCallbacks(deliveryTimeout);
        BluetoothGatt old = connection;
        connection = null;
        if (old != null) old.close();
        if (delivered) {
            packet = null;
            getPreferences(MODE_PRIVATE).edit().remove("pending").commit();
        }
        status.setText(message);
        send.setText(packet == null ? "SOS gönder" : "Aynı SOS’u yeniden dene");
        send.setEnabled(true);
    }

    @Override protected void onDestroy() {
        if (gpsRequest != null) gpsRequest.cancel();
        gpsRequest = null;
        handler.removeCallbacksAndMessages(null);
        stopScan();
        if (connection != null) connection.close();
        connection = null;
        super.onDestroy();
    }
}
