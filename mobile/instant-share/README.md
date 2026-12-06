<!--
Purpose: Document the native SnapGet iOS app and its share-extension contract.
Author: GPT-5 (Codex)
Created: 2026-12-07
-->
# SnapGet iOS

Open `InstantShare.xcodeproj` and select the `InstantShare` scheme to build the
app and its Share Extension. Dependencies are local Swift packages under
`../ios-packages` and the remote packages pinned in the Xcode workspace.
Distribution instructions live in `fastlane/README.md`.

The Share Extension hosts `ISFromMobile.FlowFeature` from
`../ios-packages/InstantShareKit`. That package owns attachment extraction,
discovery, pairing, upload, and the TCA state shared between these steps.
Changes to the extension's behavior usually belong in that package rather than
`ShareExtension/ShareViewController.swift`.

## Sharing attachments

Video representations take precedence over preview images, links, and text
offered by the same `NSItemProvider`. Files are copied into extension-owned
temporary storage while the provider callback is active, retaining their
filename and using a MIME content type. Temporary file copies are removed when
the user finishes, cancels, or retries a share.

Video and ordinary file envelopes become a file batch; a mixed image/video
selection also uses a file batch. Pure image selections retain the image
protocol. Auxiliary text does not replace selected attachments. The discovery
card displays the file name and size; unreadable attachments show an error
instead of leaving the initial empty text state.

Both a newly paired PC and a trusted PC receive binary files through the signed
TLS endpoint `/api/instant-share/v1/transfer/file`, with `payload_class=file`,
`target_intent=clipboard_or_file`, and `X-File-Count` (1-10). Uploads stream from
disk using `URLSession.upload(fromFile:)`; Unicode filenames use the encoded
filename header supported by the desktop receiver. File transfers require a
desktop build containing that endpoint.

## Verification

`InstantShareVideoSharingTests` covers video extraction, captions and mixed
attachments, payload mapping, extraction errors, first-share and trusted upload
effects, failed uploads, and the signed file request contract.

Run it on an installed iOS Simulator runtime:

```bash
xcodebuild -project InstantShare.xcodeproj -scheme InstantShare \
  -destination 'platform=iOS Simulator,name=<installed iPhone simulator>' \
  -only-testing:InstantShareTests/InstantShareVideoSharingTests test
```

With Xcode 27.2, the currently resolved TCA 1.23.2 dependency can fail in
`NavigationStack+Observation.swift` under Swift 6 actor isolation checking.
For local verification, add `SWIFT_VERSION=5 SWIFT_STRICT_CONCURRENCY=minimal`
to the build command.

On a device, share a video from Photos, select a PC, and verify that the card
shows its file name and size and that Downloads receives the original file.
Repeat after pairing, then check an image-only share and a mixed image/video
selection. This validates the Photos provider and real TLS transfer in addition
to the automated service and reducer tests.
