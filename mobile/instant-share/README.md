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

Signing is configured in `App-Debug.xcconfig` and `App-Release.xcconfig`.
Both include `base.xcconfig` for team `ZU6V838VRQ` and manual signing, and
`TARGET_NAME` selects the app or Share Extension profile:

| Configuration | Identity | App profile | Extension profile |
| --- | --- | --- | --- |
| Debug | Apple Development | snap-get development | snap-get extension development |
| Release | Apple Distribution | snap-get production | snap-get extension production |

Certificate identities and profiles apply only to device SDKs. Install the
profiles and matching identities (including private keys) before building.
Development profiles must include the device used for debugging.

Archive for App Store distribution:

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  xcodebuild -project InstantShare.xcodeproj -scheme InstantShare \
  -configuration Release -destination 'generic/platform=iOS' \
  -archivePath build/InstantShare-Release.xcarchive archive
```

Build for development on a registered device:

```bash
DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer \
  xcodebuild -project InstantShare.xcodeproj -scheme InstantShare \
  -configuration Debug -destination 'generic/platform=iOS' \
  -derivedDataPath build/derived-data build
```

The local Development signing material created with `asc` is kept outside the
repository in `~/Library/Developer/SnapGet/Signing/development/`, with protected
private-key and password files. The identity is installed in
`~/Library/Keychains/snapget-development.keychain-db`, which is in the user
keychain search list. After it locks, unlock it before a device build:

```bash
asc signing keychain unlock \
  --keychain "$HOME/Library/Keychains/snapget-development.keychain-db" \
  --keychain-password-file "$HOME/Library/Developer/SnapGet/Signing/development/keychain-password" \
  --timeout 3600
```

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

TCA is resolved to 1.23.3, which fixes the `NavigationStack+Observation.swift`
actor isolation error under Xcode 27.2 while retaining support for iOS 15.
The shared `Common` package caps TCA at 1.23.3 for iOS 15 support. After a
dependency update, enable the updated macro plugin in Xcode, or pass
`-skipMacroValidation` when verifying the trusted packages from the command line.

On a device, share a video from Photos, select a PC, and verify that the card
shows its file name and size and that Downloads receives the original file.
Repeat after pairing, then check an image-only share and a mixed image/video
selection. This validates the Photos provider and real TLS transfer in addition
to the automated service and reducer tests.
