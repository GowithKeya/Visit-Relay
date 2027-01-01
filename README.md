# Visit Relay
A working local, multi-business customer engagement MVP for local businesses (gym, café, salon/barbershop, yoga/dance studio, coaching centre, spa, pet grooming, restaurant, and small clinic administration). No mock data or fake send statuses are inserted into the live database.

## Official builds, source, and live presentation

Visit Relay is a **working local customer-engagement application**, with real business signup, persistent records, CRUD, attendance, appointments, loyalty, local FAQ chatbot and reminder queues. The local working editions are separate from the public synthetic demo. The hosted production service and real WhatsApp integration are not yet launched.

| Edition | Verified availability |
| --- | --- |
| Windows Local Edition v0.1.1 | [Download portable Windows x64 EXE](https://github.com/GowithKeya/Visit-Relay/releases/download/v0.1.1-local/Visit-Relay-v0.1.1-local-Windows-x64.exe) · [Release notes, README, SHA-256 and notices](https://github.com/GowithKeya/Visit-Relay/releases/tag/v0.1.1-local). Working signup and local SQLite data; improved logo placement and icon; tested first launch, persistence, authorization and outbound restrictions. Unsigned prerelease; real messaging is disabled. |
| Windows v0.1.0 | [Previous preserved release](https://github.com/GowithKeya/Visit-Relay/releases/tag/v0.1.0-local) |
| Local Python source | This main branch is the functional SQLite application; follow Run below. Windows bundling source: [release/windows-local-preview](https://github.com/GowithKeya/Visit-Relay/tree/release/windows-local-preview). |
| Android Local Edition | [Android source branch](https://github.com/GowithKeya/Visit-Relay/tree/release/android-local-preview). Signed APK build produced locally; physical-device/emulator runtime verification is still pending. No public Android APK release is claimed yet. |
| Hosted presentation demo | [Open Visit Relay online](https://visit-relay-preview-20270101.onrender.com/) · [Render demo source and setup](https://github.com/GowithKeya/Visit-Relay/tree/render-demo). All nine fictional demo accounts and PostgreSQL connectivity verified; read-only, signup and outbound messages disabled. Free Render web service may sleep; free database expires after 30 days. Not production or guaranteed always-on hosting. |
| Production hosting readiness | [Hosted-readiness branch](https://github.com/GowithKeya/Visit-Relay/tree/hosted-readiness). Tested PostgreSQL-backed architecture; actual commercial hosting, managed production database, secure operations, onboarding/recovery, consent, backups, compliance and WhatsApp delivery prerequisites still must be configured and reviewed before production launch. |

**Live presentation:** https://visit-relay-preview-20270101.onrender.com/

**Shared test-only password for every fictional demo account:** `VisitRelay-Demo-2027!`

| Demo business type | Email |
| --- | --- |
| Gym / fitness studio | `demo@visitrelay.invalid` |
| Café / coffee shop | `cafe@visitrelay.invalid` |
| Salon / barbershop | `salon@visitrelay.invalid` |
| Spa / wellness | `spa@visitrelay.invalid` |
| Pet grooming | `pet@visitrelay.invalid` |
| Yoga / dance studio | `yoga@visitrelay.invalid` |
| Coaching centre | `coaching@visitrelay.invalid` |
| Restaurant | `restaurant@visitrelay.invalid` |
| Clinic (administration only) | `clinic@visitrelay.invalid` |

The public demo contains 340 fictional customers (100 gym, 30 for each remaining industry), with synthetic attendance, bookings or loyalty history; there are no actual customer records or live message credentials. These intentionally public demo credentials must never be reused for a real account. The hosted demo is read-only; to create and manage your own local business workspace, use a local edition instead. The local Windows app has its own private SQLite database, initially empty.

## Run
Requires Python 3.10+ (tested with Python 3.14); no external packages needed.
From this folder, in PowerShell:
    python server.py
Open http://127.0.0.1:8075 in your browser. If the port is occupied:
    python server.py --port 8076
Sign up for a business workspace, then add real customers only with their permission. Sign out and create another business to switch between separate gym and café workspaces. Your database is %LOCALAPPDATA%/LocalEngage/engage.sqlite3 (outside the OneDrive Desktop project); LOCALENGAGE_DB may override this location. The earlier blank development database in data/ is not used. When the server is stopped, no background reminders will run; restart for new checks. Close terminal using Ctrl+C when done. The app binds to localhost only (no public hosting).

## How it works
- Owner sign-up / login: unique email, salted PBKDF2 passwords, 12-hour HTTP-only SameSite sessions, per-session persistent CSRF tokens stored in SQLite (surviving server restarts), thread-safe bounded login/signup rate limiting, localhost-only Host/Origin checks; every request scoped to the owner workspace.
- Customer profiles: international phone, birthday, anniversary, joining date, membership expiry, workout schedule, notes and explicit messaging permission. A `consent_events` audit table records initial consent and subsequent changes; deleting a customer also deletes their audit history for privacy. Changing a phone number requires saving consent off and obtaining fresh consent before opting in. Edit, search and delete customers.
- Gym: record present, absent or planned off dates. Missed workout checks run after the chosen local IST cutoff for today and the previous day, only for scheduled days after joining and consent and before membership expires. Attendance/off cancels applicable pending notices. Renewal: one notice within seven days and one on expiry date. No future absent/present record allowed.
- Café: record visits and loyalty points or redeem points, cancel pending return reminders after a visit. Send a return offer after 30 days with no visit. First visit assumed to be join date if no visits recorded.
- Business logo / profile photo: optional raster PNG, JPEG, or WebP upload during signup or in Settings (max 256 KB, max 1024×1024 px). Validated by magic bytes and image dimensions (SVG/HTML rejected), stored per tenant inside SQLite `business_logos`, served only to the authenticated owning business at `/api/logo` with sandboxed headers, with clean initials fallback.
- Tailored business types (driven by centralized `BUSINESS_TYPES` schema):
  - **Gym (`gym`) / Yoga & Dance Studio (`yoga`)**: attendance (`present`/`off`/`absent`), scheduled days, missed-session reminders, membership renewal.
  - **Coaching Centre (`coaching`)**: class attendance, upcoming sessions calendar, fee renewal reminders (no academic grading).
  - **Café (`cafe`) / Restaurant (`restaurant`)**: visits, loyalty points/redemption, 30-day repeat-visit/repeat-order offers.
  - **Salon/Barbershop (`salon`), Spa (`spa`), Pet Grooming (`pet_grooming`)**: appointment calendar (`scheduled`/`completed`/`cancelled`/`no_show`), upcoming 24-hour reminders, rebooking reminders (28 days salon, 35 days spa/pet grooming).
  - **Small Clinic (`clinic`)**: strictly appointment administration, generic appointment reminders (date, time, business name only), and opening-hours/location/reschedule FAQ. Notes, offers, occasions, and medical advice are disabled/rejected — do not store health data, diagnoses, or symptoms.
- Occasions: birthday and anniversary checks by month/day (disabled for `clinic`). Server scans every minute, or click Scan now. Each customer, kind and occurrence has one outbox entry, so re-running doesn't create duplicates.
- Chatbot: deterministic, editable business FAQ replies (hours, location, offers, pricing/bookings, loyalty), persist conversation history. This is a functioning local rule-based chatbot, not an LLM; website/WhatsApp inbound integration is not yet connected.
- Opt-out cancels pending/failed outbox records. Editing a customer cancels outdated pending records for safety. Outbox messages never send by themselves. Owner reviews and actively opens WhatsApp (wa.me pre-filled composer); after manually sending the exact message, owner can mark it sent. A sent status marked owner-confirmed is not independently verified by the app. API acceptance does not prove recipient receipt.
- This is an operational localhost MVP, not production-ready multi-tenant hosted SaaS. Before serving outside the PC, add HTTPS, secure cookies, rate limiting across processes, robust CSRF/session rotation, email verification, recovery, backups, audit trails, background jobs, per-tenant provider credentials, inbound webhook signature verification, privacy/consent policies and a reliable provider status/retry reconciliation mechanism. Keep personal customer records private; the default database is local and not synced with the project, but SQLite is not application-level encrypted. Protect and back up the Windows account, use disk encryption and restrict local access. Never commit data/ or provider credentials.

## Optional official WhatsApp Cloud API outbound
Read Meta's current Cloud API onboarding and messaging policy at https://developers.facebook.com/docs/whatsapp/cloud-api/ before use. You need your own approved business phone, access token, applicable approved message templates and valid customer WhatsApp opt-in. No credentials are provided or used by this app. Configure these environment variables in your own PowerShell session (replace placeholders, not literal examples; keep secrets out of source and shell history):
    WHATSAPP_ENABLE=1
    WHATSAPP_BUSINESS_ID=your numeric business ID from SQLite
    WHATSAPP_PHONE_NUMBER_ID=your Meta number ID
    WHATSAPP_ACCESS_TOKEN=your server-side token
    WHATSAPP_API_VERSION=your supported Graph API version (vNN.N)
    WHATSAPP_TEMPLATE_LANGUAGE=en_US
    WHATSAPP_TEMPLATE_BIRTHDAY=approved birthday template name
    WHATSAPP_TEMPLATE_ANNIVERSARY=approved anniversary template name
    WHATSAPP_TEMPLATE_MISSED=approved missed workout template name
    WHATSAPP_TEMPLATE_RENEWAL=approved renewal template name
    WHATSAPP_TEMPLATE_RETURN=approved return offer template name
Templates must match your approved body schema exactly (this implementation passes three sanitized single-line textual parameters: customer name, business name and the generated message body). Confirm template copy, category, language and parameter structure with Meta before using; adapt provider_send for your actual approved template if necessary. All outbound sends require an explicit owner click. Provider access is deliberately bound to the operator-configured numeric `WHATSAPP_BUSINESS_ID` (never an unverified self-declared email). A returned provider message ID is recorded as accepted/sent; actual delivery requires provider status verification. Definite HTTP 4xx rejections (except ambiguous 408/409 responses) and pre-send checks mark the message `failed`; uncertain provider outcomes remain `sending` with owner-confirmed reconciliation actions (`Mark sent`, `Mark failed`, `Cancel`) and no automatic retry, to avoid duplicate delivery. Active requests cannot be reconciled before the provider returns or the server restarts. The dispatch holds the SQLite writer lock (up to the provider timeout) to serialize consent/recipient changes; other writes may wait. Never enable the API just for testing with real recipients. This optional adapter has not been tested with a live account.

## Tests
    python -B test_integration.py
    node --check web/app.js
    python -B test_independent_security.py
    python -B test_browser.py  # optional Playwright browser smoke test
Tests use a temporary separate database and fictional records, disable external sending, verify HTTP login, tenant isolation, attendance, opt-outs, duplicate suppression, café loyalty, chatbot, and the content entry point. They do not write any sample customer to the actual database.

## Clinic admin privacy
Clinic appointments use a fixed generic label, and the clinic assistant does not store question text or provide medical advice. No patient notes, diagnoses or treatment details belong in this local administration system. Earlier stored data, if any, is not silently deleted. Appointment reminders are withdrawn after the appointment has begun. Attendance and completed bookings are both used to recompute last-visit dates after corrections.

## Synthetic demo (separate local workspace)
100 fictional customers, 10,425 attendance records, six months of history and 50 pending reminders. This demo is separate from Core Fitness, and all outbound messaging is disabled.

Test-only demo: http://127.0.0.1:8076 (separate VisitRelay-Demo folder and database; not part of production). Gym login: demo@visitrelay.invalid / VisitRelay-Demo-2027! These credentials are intentionally public test-only credentials, never use them for real business accounts. The main app on port 8075 uses a separate database and cookie. The demo contains no real customer records, provider credentials or delivery status claims.

Create a fresh synthetic demo with `python -B demo/make_demo.py`. See [demo instructions](demo/DEMO-README.md) for all nine test-only account emails, data generation, and launch details. The generator copies source only, never a real business database.
