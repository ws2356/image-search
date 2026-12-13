// Purpose: Prefer a widely supported container for videos selected from the iOS photo library.
// Author: GPT-6 (Codex)
// Created: 2026-12-13

import AVFoundation

enum AlbumVideoExport {
    /// Exports QuickTime video as MP4 beside the original when the media can be converted.
    static func preferredMP4(for source: URL, contentType: String?) async -> URL? {
        let sourceExtension = source.pathExtension.lowercased()
        guard sourceExtension != "mp4",
              contentType == "video/quicktime" || ["mov", "qt"].contains(sourceExtension) else { return nil }

        let destination = source.deletingPathExtension().appendingPathExtension("mp4")
        guard !FileManager.default.fileExists(atPath: destination.path) else { return nil }
        let asset = AVURLAsset(url: source)
        for preset in [AVAssetExportPresetPassthrough, AVAssetExportPresetHighestQuality] {
            guard !Task.isCancelled else { return nil }
            guard let session = AVAssetExportSession(asset: asset, presetName: preset),
                  session.supportedFileTypes.contains(.mp4) else { continue }
            if await export(session, to: destination), !Task.isCancelled {
                return destination
            }
            try? FileManager.default.removeItem(at: destination)
        }
        return nil
    }

    private static func export(_ session: AVAssetExportSession, to destination: URL) async -> Bool {
        if #available(iOS 18.0, macOS 15.0, *) {
            do {
                try await session.export(to: destination, as: .mp4)
                return true
            } catch {
                return false
            }
        }
        session.outputURL = destination
        session.outputFileType = .mp4
        await session.export()
        return session.status == .completed
    }
}
