Visit Relay v0.1.0-local Android Local Edition
- Android 7.0+ (API 24), 64-bit ARM phones or x86_64 emulators; APK is universal for those two ABIs.
- This is an actual standalone local business app, not the hosted synthetic demo. It embeds CPython and the actual Visit Relay Python backend; the WebView is local, not a link to Vercel, your PC, or a cloud demo. It does not synchronize with Windows.
- Install only a verified copy from the official release. Android may ask to permit installation from the source you use. Do not ignore unexpected security warnings. This local edition is preview-signed (Android Debug certificate), not a Play Store production release; future preview signing changes may require uninstall/reinstall, which deletes its app-private records.
- Launch Visit Relay, create a business workspace, and sign in. The database starts empty, stays in the app's private storage, and persists through normal closes/restarts. Uninstalling the app clears the private workspace. Use fictional test records until independent device/security verification is complete; this is not the commercial cloud service.
- Business dashboards, customers, attendance, appointments, loyalty, rule-based FAQ chatbot, and queued reminder previews run locally. Actual WhatsApp/manual sending is disabled. No persistent Android background service; automatic processing depends on the app process running. No external database or login service required.
- INTERNET permission is needed for a protected 127.0.0.1 socket inside Android. The embedded WebView blocks external navigation and uses a per-process private credential on every local service request. App backup is disabled.
- No biometric templates or health records are collected. The commercial hosted product is separate from this APK.

