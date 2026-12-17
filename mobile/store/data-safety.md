# Data safety worksheet for the Play AAB

Use the [Play definitions](https://support.google.com/googleplay/android-developer/answer/10787469) across every version distributed on Play. Recheck the signed artifact and dependencies before submission.

- Accounts and account creation — none. No sign-in or account deletion URL.
- Collection by the developer — none identified. No advertising, analytics, crash reporting SDK, location inference or device ID tracking.
- Files, documents, photos, messages and app activity — no routine upload to the developer. Android grants access to selected items. Drafts, recents, settings, reading positions and share cache are local. Android backup is enabled. See PRIVACY.md for deletion.
- Sharing — no sale or developer-directed sharing. Saving to a chosen provider, sharing, printing and opening external links are user actions. Confirm the user-initiated transfer exception for each destination.
- **Resolve before selecting No for collection/sharing.** In src/app.js the preview retains absolute image URLs. www/index.html permits remote images. A document can automatically send a URL, IP and WebView headers to an arbitrary host. The host could identify a reader or infer location. This is not an explicit share action. Confirm with Play whether document-controlled resources qualify for an exemption. Do not assume open-web browsing. If exempt and no other transfers qualify, answer No for collection and sharing. Otherwise review applicable data types, collection and sharing for app functionality, retention and optionality with Play, or restrict remote content and retest before filing. Do not assert ephemeral processing or universal transport encryption for unknown hosts.
- GitHub APK only — automatic checks by default (six-hour interval) and manual checks fetch release metadata from api.github.com over HTTPS. No document payload. The Play build omits both paths. External links such as Privacy policy can still open GitHub in the browser.

Verify with a clean install and network logging during startup, resume, local editing and preview of a controlled HTTPS image. Check storage clearing and user-initiated exports. Use the public policy URL from release-checklist.md.
