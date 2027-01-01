# Visit Relay Android Local Edition source
Based on the verified local Visit Relay main commit. This is a real standalone Android Local Edition, separate from the hosted sales demo. It is an Android application using Chaquopy 17.2 with CPython 3.14, not a hosted-site wrapper. The original backend is copied as an allowlisted build input, and the bundled frontend assets are transformed to disable outbound sending. Android's app-private files contain SQLite records and copied static web assets. A per-process 256-bit HttpOnly cookie protects every loopback request from other apps on the device; the original Host/Origin and CSRF checks remain. Only the internal WebView can navigate to the exact active loopback origin, and external requests are rejected. There is no native JavaScript bridge to Android functionality. Outbound provider calls are disabled regardless of environment settings. Backup is disabled.

Local build requirements: SDK API 36, matching Android build tools, JDK 17+ compatible with Gradle, Gradle 8.14.3, Python 3.14.x, Pillow 13.0.0. From repo root:
    python -m pip install Pillow==13.0.0
    python android/prepare_android.py
    gradle -p android :app:assembleDebug :app:assembleDebugAndroidTest
Set ANDROID_HOME and, if necessary, VISITRELAY_BUILD_PYTHON to the interpreter path. For a disposable Android API 35+ x86_64 emulator:
    adb install android/app/build/outputs/apk/debug/app-debug.apk
    adb install android/app/build/outputs/apk/androidTest/debug/app-debug-androidTest.apk
    adb shell am instrument -w -e phase first com.visitrelay.local.test/com.visitrelay.local.PreviewInstrumentation
    adb shell am force-stop com.visitrelay.local
    adb shell am instrument -w -e phase restart com.visitrelay.local.test/com.visitrelay.local.PreviewInstrumentation
The tests assume a fresh app install; do not run them on a real user workspace.

The narrow Android preview workflow builds on a standard free public GitHub runner, tests the actual signed APK on an isolated Android emulator, and saves an artifact only if both phases pass. It never runs on main, never handles real records or provider credentials, and never publishes a release automatically. Artifact retention is one day. The debug certificate is a preview certificate, not the production Play Store signing identity. No signing keys or generated APK files are committed. Read README-Android.txt for user instructions.

