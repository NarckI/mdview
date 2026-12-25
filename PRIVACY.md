# mdview for Android privacy policy

Effective December 25, 2026

mdview has no accounts, advertising, analytics or developer-operated document storage. The developer does not receive your documents or track what you read.

## Files and local storage

mdview reads files and folders you select or send to it. It saves edits where you choose. Android may remember access so you can reopen selected items. The app stores settings, recent names and file references, reading positions, session details and recovery drafts on your device. Drafts can include the full text of unsaved edits. Copies prepared for sharing may remain in the app cache.

Comments you write on a passage are stored on your device in plain text, with the passage and a few lines around it, also for files opened from GitHub. They stay until you delete them (**☰ → Comments**) and leave the app only when you copy or share them. To mark what changed since you last read a file, mdview keeps a short fingerprint of each line, not the text. Turn off **Mark what changed** in the menu to delete the fingerprints.

These records can remain until replaced or cleared. To erase local app data, clear mdview's storage in Android settings or uninstall it. Save your drafts first. Remove saved documents and exported copies separately using your file manager or provider. Android backup or device transfer may include app data depending on device settings. Manage backups separately.

## Connections and sharing

- **Open from GitHub** is optional in both Android editions. Only when you open a repository (including from Recent) and browse its contents does mdview request its tree, Markdown and relative images. Repository requests are limited to HTTPS on `api.github.com` and `raw.githubusercontent.com`. This version uses the API for raw content too. GitHub receives the repository name, branch or ref, requested paths, IP address and usual connection details. mdview does not upload your local documents or edits.
- If you supply a GitHub personal access token, mdview saves it on your device in WebView localStorage in plain text and sends it only to `api.github.com` for repository access. The developer never receives it. Choose **Open from GitHub → Forget token** to delete it. Repository and file references can remain in Recent and reading history. Response contents are cached in memory for the session.
- A local document can load online images automatically. The host receives the requested URL, including any identifiers in it, your IP address and normal browser request information. A unique image address can reveal that you opened a document.
- Opening a link hands the address to another app. Sharing or printing sends the selected content to the app or service you choose. A cloud file provider may synchronize your files. These providers control their own processing and retention.
- The Google Play edition does not check GitHub for updates. The GitHub APK checks GitHub's latest release service over HTTPS by default. GitHub receives normal connection information including your IP address, without document text or file names. Turn off automatic checks in the menu. Manual checks also contact GitHub. When you choose **Update**, that edition downloads the new version from GitHub and hands it to Android's installer. See [GitHub's privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).

## Contact

For privacy questions contact mdview support at <CONTACT_EMAIL>. If you email support, the recipient receives your address and message. Avoid including private documents.
