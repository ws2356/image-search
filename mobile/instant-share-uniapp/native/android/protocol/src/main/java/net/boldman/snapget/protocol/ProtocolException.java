/*
 * Purpose: Preserve desktop error codes so callers can distinguish rejected PINs from uncertain I/O.
 * Author: GPT-6 (Codex)
 * Created: 2026-12-05
 */
package net.boldman.snapget.protocol;

import java.io.IOException;

/** A completed HTTP response containing a PC protocol error. */
public final class ProtocolException extends IOException {
    public final int statusCode;
    public final String errorCode;

    public ProtocolException(int statusCode, String errorCode, String message) {
        super(message);
        this.statusCode = statusCode;
        this.errorCode = errorCode;
    }
}
