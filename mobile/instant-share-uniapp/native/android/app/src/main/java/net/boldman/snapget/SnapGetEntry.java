/*
 * Purpose: Stage cold and warm Android intents while DCloud retains control of its runtime activity.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.widget.Toast;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import net.boldman.snapget.platform.SessionController;

/** Forward entries only after staging their temporary URI grants off the main thread. */
public final class SnapGetEntry extends Activity {
    private static final ExecutorService ENTRIES = Executors.newSingleThreadExecutor();

    @Override
    public void onCreate(Bundle state) {
        super.onCreate(state);
        accept(getIntent());
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        accept(intent);
    }

    private void accept(Intent intent) {
        ENTRIES.execute(() -> {
            try {
                SessionController controller = SessionController.get(getApplicationContext());
                controller.accept(intent, result -> runOnUiThread(() -> {
                    Intent launch = new Intent(this, io.dcloud.PandoraEntry.class);
                    launch.addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                    startActivity(launch);
                    finish();
                }), this::fail);
            } catch (Exception exception) {
                fail(exception);
            }
        });
    }

    private void fail(Exception exception) {
        runOnUiThread(() -> {
            Toast.makeText(this, "Could not start SnapGet: " + exception.getMessage(), Toast.LENGTH_LONG).show();
            finish();
        });
    }
}
