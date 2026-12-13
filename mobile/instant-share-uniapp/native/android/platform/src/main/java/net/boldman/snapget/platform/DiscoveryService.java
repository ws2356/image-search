/*
 * Purpose: Discover the existing PC advertisements and release multicast resources with the UI.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.platform;

import android.content.Context;
import android.net.nsd.NsdManager;
import android.net.nsd.NsdServiceInfo;
import android.net.wifi.WifiManager;
import com.google.gson.JsonArray;
import com.google.gson.JsonObject;
import java.nio.charset.StandardCharsets;
import java.util.ArrayDeque;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Consumer;

/** Serialize NSD resolves because Android 26 permits only one pending resolution per listener. */
@SuppressWarnings("deprecation")
public final class DiscoveryService implements AutoCloseable {
    private final NsdManager manager;
    private final WifiManager.MulticastLock multicast;
    private final Consumer<JsonObject> events;
    private final Map<String, JsonObject> devices = new LinkedHashMap<>();
    private final ArrayDeque<NsdServiceInfo> pending = new ArrayDeque<>();
    private final java.util.Set<String> found = new java.util.HashSet<>();
    private boolean closed;
    private boolean resolving;
    private final NsdManager.DiscoveryListener listener = new NsdManager.DiscoveryListener() {
        public void onDiscoveryStarted(String type) { publish(""); }
        public void onDiscoveryStopped(String type) {}
        public void onStartDiscoveryFailed(String type, int code) { publish("Could not search the local network (error " + code + ")."); }
        public void onStopDiscoveryFailed(String type, int code) {}
        public void onServiceFound(NsdServiceInfo service) {
            synchronized (DiscoveryService.this) {
                if (closed) return;
                if (!found.add(service.getServiceName())) return;
                pending.add(service);
                resolveNext();
            }
        }
        public void onServiceLost(NsdServiceInfo service) {
            synchronized (DiscoveryService.this) {
                devices.remove(service.getServiceName());
                found.remove(service.getServiceName());
                pending.removeIf(item -> item.getServiceName().equals(service.getServiceName()));
                publish("");
            }
        }
    };

    public DiscoveryService(Context context, Consumer<JsonObject> events) {
        this.events = events;
        manager = (NsdManager) context.getSystemService(Context.NSD_SERVICE);
        WifiManager wifi = (WifiManager) context.getApplicationContext().getSystemService(Context.WIFI_SERVICE);
        multicast = wifi.createMulticastLock("snapget.discovery");
        multicast.setReferenceCounted(false);
        multicast.acquire();
        try {
            manager.discoverServices("_instantshare._tcp.", NsdManager.PROTOCOL_DNS_SD, listener);
        } catch (RuntimeException exception) {
            multicast.release();
            throw exception;
        }
    }

    public synchronized JsonArray snapshot() {
        JsonArray result = new JsonArray();
        devices.values().forEach(device -> result.add(device.deepCopy()));
        return result;
    }

    private synchronized void resolveNext() {
        if (closed || resolving || pending.isEmpty()) return;
        resolving = true;
        NsdServiceInfo next = pending.removeFirst();
        manager.resolveService(next, new NsdManager.ResolveListener() {
            public void onResolveFailed(NsdServiceInfo service, int code) {
                synchronized (DiscoveryService.this) {
                    resolving = false;
                    found.remove(service.getServiceName());
                    resolveNext();
                }
            }
            public void onServiceResolved(NsdServiceInfo service) {
                synchronized (DiscoveryService.this) {
                    resolving = false;
                    if (closed) return;
                    if (!found.contains(service.getServiceName())) { resolveNext(); return; }
                    try {
                        JsonObject device = new JsonObject();
                        String serviceName = service.getServiceName();
                        device.addProperty("id", serviceName);
                        device.addProperty("deviceId", attribute(service, "device_id", ""));
                        device.addProperty("name", attribute(service, "device_name", serviceName));
                        device.addProperty("httpPort", port(attribute(service, "port", Integer.toString(service.getPort()))));
                        device.addProperty("tlsPort", port(attribute(service, "tls_port", "0")));
                        device.addProperty("version", attribute(service, "ver", ""));
                        java.util.LinkedHashSet<String> addresses = new java.util.LinkedHashSet<>();
                        for (String address : attribute(service, "ip", "").split(",")) {
                            if (!address.trim().isEmpty()) addresses.add(address.trim());
                        }
                        if (service.getHost() != null) addresses.add(service.getHost().getHostAddress());
                        if (addresses.isEmpty()) throw new IllegalArgumentException("Missing PC address");
                        JsonArray hosts = new JsonArray();
                        addresses.forEach(hosts::add);
                        device.add("hosts", hosts);
                        devices.put(serviceName, device);
                        publish("");
                    } catch (RuntimeException ignored) {}
                    resolveNext();
                }
            }
        });
    }

    private synchronized void publish(String error) {
        if (closed) return;
        JsonObject event = new JsonObject();
        event.addProperty("type", "devices");
        event.add("devices", snapshot());
        event.addProperty("error", error);
        events.accept(event);
    }

    @Override
    public synchronized void close() {
        if (closed) return;
        closed = true;
        pending.clear();
        try { manager.stopServiceDiscovery(listener); } catch (RuntimeException ignored) {}
        if (multicast.isHeld()) multicast.release();
    }

    private static String attribute(NsdServiceInfo service, String name, String fallback) {
        byte[] value = service.getAttributes().get(name);
        return value == null ? fallback : new String(value, StandardCharsets.UTF_8);
    }

    private static int port(String value) {
        int port = Integer.parseInt(value);
        if (port < 1 || port > 65535) throw new IllegalArgumentException("Invalid PC port");
        return port;
    }
}
