# Visit Relay 0.1.1 Windows Local Edition (Windows x64)
FROM SOURCE: public Visit Relay main commit ed61163b8ab97bf0c2a418176ba411a057f6b2f9 (logo-only correction).
1. Download Visit-Relay-v0.1.1-local-Windows-x64.exe and optionally verify its SHA-256 checksum.
2. Launch the executable. It creates a private local SQLite workspace at %LOCALAPPDATA%\VisitRelay\visitrelay.sqlite3, opens your browser to 127.0.0.1 and uses any free local port.
3. Create a business workspace and sign in. No demo or real user records are bundled. This database is separate from other LocalEngage installations; backups require closing the app before copying its workspace directory.
4. Keep the console window open while using Visit Relay. Press Ctrl+C or close the window to stop it. Restart the same executable later to access the saved account/data.
5. Outbound WhatsApp/manual sending is intentionally disabled in this Windows Local Edition. Attendance, appointment, loyalty, local chatbot and reminder queue workflows work locally. No external database, cloud service, sign-in provider or Python installation is required.
6. Windows may show an unknown-publisher warning (the executable is not digitally signed); verify that the file came from the official release and matches SHA-256 before opening. Do not ignore unexpected antivirus warnings.
7. This working Windows Local Edition stores your own local business records and is distinct from the hosted synthetic demo. Public internet hosting and outbound WhatsApp are not enabled. Do not enter health records or biometric data. Do not expose its loopback server to the public internet.
REQUIREMENTS: Windows 10/11 x64, default modern browser. Installer not required. The exe contains bundled Python and app assets; no system Python required.
