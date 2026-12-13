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

    public ProtocolException(int statusCode, String errorCode) {
        this(statusCode, errorCode, responseMessage(statusCode, errorCode));
    }

    public ProtocolException(int statusCode, String errorCode, String message) {
        super(message);
        this.statusCode = statusCode;
        this.errorCode = errorCode;
    }

    private static String responseMessage(int statusCode, String errorCode) {
        switch (errorCode) {
            case "PIN_MISMATCH_OR_REJECTED":
                return "Incorrect PIN. Check the PIN or share link on your computer.";
            case "TRUSTED_KEY_NOT_FOUND":
            case "TRUST_REQUIRED":
                return "The computer could not verify this device. Pair again and try again.";
            case "RECEIVER_BUSY_MAX_SESSIONS":
                return "The computer is busy. Try again shortly.";
            case "SESSION_NOT_FOUND":
                return "The share expired or its content is unavailable. Create a new share on your computer.";
            default:
                if (statusCode == 404 || statusCode == 410) {
                    return "The share expired or its content is unavailable. Create a new share on your computer.";
                }
                return "The computer returned an error (HTTP " + statusCode + ", " + errorCode + ").";
        }
    }
}
