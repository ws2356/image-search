/*
 * Purpose: Supply real cross-application URI grants and an emulator-local DNS-SD boundary for host tests.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.app.Activity;
import android.content.ClipData;
import android.content.Intent;
import android.net.Uri;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.os.Bundle;
import androidx.core.content.FileProvider;
import java.io.File;
import java.nio.file.Files;
import java.util.ArrayList;

/** This component exists only in the separately installed platform test APK. */
public final class AppFixtureActivity extends Activity {
    private static NsdManager.RegistrationListener registration;

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        try {
            Intent input = getIntent();
            NsdManager manager = (NsdManager) getSystemService(NSD_SERVICE);
            if (input.getBooleanExtra("stop", false)) {
                if (registration != null) manager.unregisterService(registration);
                registration = null;
            } else if (input.hasExtra("httpPort")) {
                if (registration != null) manager.unregisterService(registration);
                NsdServiceInfo service = new NsdServiceInfo();
                service.setServiceName("SnapGet host test");
                service.setServiceType("_instantshare._tcp.");
                service.setPort(input.getIntExtra("httpPort", 0));
                service.setAttribute("port", Integer.toString(input.getIntExtra("httpPort", 0)));
                service.setAttribute("tls_port", Integer.toString(input.getIntExtra("tlsPort", 0)));
                service.setAttribute("ip", input.getStringExtra("host"));
                service.setAttribute("device_name", "SnapGet host test");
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
            if (count > 0) {
                File fixtures = new File(getCacheDir(), "fixtures");
                if (!fixtures.isDirectory() && !fixtures.mkdirs()) throw new IllegalStateException("Cannot create fixtures");
                File image = new File(fixtures, "host-test.png");
                Files.write(image.toPath(), android.util.Base64.decode(
                    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=",
                    android.util.Base64.DEFAULT));
                Uri uri = FileProvider.getUriForFile(this, getPackageName() + ".files", image);
                Intent share = new Intent(count == 1 ? Intent.ACTION_SEND : Intent.ACTION_SEND_MULTIPLE)
                    .setType("image/png")
                    .setClassName("net.boldman.snapget", "net.boldman.snapget.SnapGetEntry")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                share.setClipData(ClipData.newRawUri("test image", uri));
                if (count == 1) share.putExtra(Intent.EXTRA_STREAM, uri);
                else {
                    ArrayList<Uri> uris = new ArrayList<>();
                    for (int index = 0; index < count; index++) uris.add(uri);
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
}
