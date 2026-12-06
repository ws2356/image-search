/*
 * Purpose: Supply real cross-application URI grants and an emulator-local DNS-SD boundary for host tests.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.content.ClipboardManager;
import android.content.ContentValues;
import android.net.Uri;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Bundle;
import android.provider.MediaStore;
import androidx.core.content.FileProvider;
import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;

/** This component exists only in the separately installed platform test APK. */
public final class AppFixtureActivity extends Activity {
    private static NsdManager.RegistrationListener registration;
    private static final ArrayList<Uri> pickerFixtures = new ArrayList<>();

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            Intent input = getIntent();
            if (input.hasExtra("clipboard")) {
                ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(
                    ClipData.newPlainText("SnapGet input test", input.getStringExtra("clipboard")));
            }
            if (input.getBooleanExtra("seedPicker", false)) {
                seedPicker("snapget-picker-photo.png", "image/png",
                    android.util.Base64.decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=", android.util.Base64.DEFAULT),
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI);
                seedPicker("snapget-picker-file.txt", "text/plain", "SnapGet file picker 中文".getBytes(java.nio.charset.StandardCharsets.UTF_8),
                    MediaStore.Downloads.EXTERNAL_CONTENT_URI);
            }
            if (input.getBooleanExtra("cleanupPicker", false)) {
                for (Uri uri : pickerFixtures) getContentResolver().delete(uri, null, null);
                pickerFixtures.clear();
            }
            NsdManager manager = (NsdManager) getSystemService(NSD_SERVICE);
            if (input.getBooleanExtra("stop", false)) {
                if (registration != null) manager.unregisterService(registration);
                registration = null;
            } else if (input.hasExtra("httpPort")) {
                if (registration != null) manager.unregisterService(registration);
                NsdServiceInfo service = new NsdServiceInfo();
                String deviceName = input.hasExtra("deviceName") ? input.getStringExtra("deviceName") : "SnapGet host test";
                service.setServiceName(deviceName);
                service.setServiceType("_instantshare._tcp.");
                service.setPort(input.getIntExtra("httpPort", 0));
                service.setAttribute("port", Integer.toString(input.getIntExtra("httpPort", 0)));
                service.setAttribute("tls_port", Integer.toString(input.getIntExtra("tlsPort", 0)));
                service.setAttribute("ip", input.getStringExtra("host"));
                service.setAttribute("device_name", deviceName);
                service.setAttribute("ver", "1");
                registration = new NsdManager.RegistrationListener() {
                    public void onServiceRegistered(NsdServiceInfo registered) {}
                    public void onRegistrationFailed(NsdServiceInfo failed, int code) {
                        android.util.Log.e("SnapGetAppTest", "NSD registration failed: " + code);
                    }
                    public void onServiceUnregistered(NsdServiceInfo removed) {}
                    public void onUnregistrationFailed(NsdServiceInfo failed, int code) {}
                };
                manager.registerService(service, NsdManager.PROTOCOL_DNS_SD, registration);
            }
            int count = input.getIntExtra("images", 0);
            boolean mixed = input.getBooleanExtra("mixed", false);
            boolean document = input.getBooleanExtra("file", false) || mixed;
            if (count > 0 || document || input.getBooleanExtra("clipboardImage", false)) {
                File fixtures = new File(getCacheDir(), "fixtures");
                if (!fixtures.isDirectory() && !fixtures.mkdirs()) throw new IllegalStateException("Cannot create fixtures");
                File image = new File(fixtures, document ? "host-test.pdf" : "host-test.png");
                Files.write(image.toPath(), document ? "%PDF-1.4\nSnapGet ordinary file\n%%EOF".getBytes(java.nio.charset.StandardCharsets.UTF_8) : android.util.Base64.decode(
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                    android.util.Base64.DEFAULT));
                Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", image);
                if (input.getBooleanExtra("clipboardImage", false)) {
                    ((ClipboardManager) getSystemService(CLIPBOARD_SERVICE)).setPrimaryClip(
                        ClipData.newUri(getContentResolver(), "SnapGet clipboard image", uri));
                    return;
                }
                if (document) count = mixed ? 2 : 1;
                Intent share = new Intent(count == 1 ? Intent.ACTION_SEND : Intent.ACTION_SEND_MULTIPLE)
                    .setType(document ? "application/pdf" : "image/png")
                    .setClassName("net.boldman.snapget", "net.boldman.snapget.SnapGetEntry")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                share.setClipData(ClipData.newRawUri("test image", uri));
                if (count == 1) share.putExtra(Intent.EXTRA_STREAM, uri);
                else {
                    ArrayList<Uri> uris = new ArrayList<>();
                    for (int index = 0; index < count; index++) uris.add(uri);
                    if (mixed) {
                        File photo = new File(fixtures, "host-test.png");
                        Files.write(photo.toPath(), android.util.Base64.decode(
                            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                            android.util.Base64.DEFAULT));
                        Uri photoUri = FileProvider.getUriForFile(this, getPackageName() + ".files", photo);
                        uris.set(0, photoUri);
                        share.getClipData().addItem(new ClipData.Item(photoUri));
                        share.setType("*/*");
                    }
                    share.putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris);
                }
                startActivity(share);
            }
        } catch (Exception exception) {
            android.util.Log.e("SnapGetAppTest", "Fixture failed", exception);
        } finally {
            finish();
        }
    }

    private void seedPicker(String name, String mime, byte[] bytes, Uri collection) throws Exception {
        ContentValues values = new ContentValues();
        values.put(MediaStore.MediaColumns.DISPLAY_NAME, name);
        values.put(MediaStore.MediaColumns.MIME_TYPE, mime);
        values.put(MediaStore.MediaColumns.IS_PENDING, 1);
        Uri uri = getContentResolver().insert(collection, values);
        if (uri == null) throw new IllegalStateException("Unable to seed picker");
        pickerFixtures.add(uri);
        try (java.io.OutputStream output = getContentResolver().openOutputStream(uri)) { output.write(bytes); }
        values.clear();
        values.put(MediaStore.MediaColumns.IS_PENDING, 0);
        getContentResolver().update(uri, values, null, null);
    }
}
