# Reproducible Visit Relay synthetic demos

Run from the main repository folder:
    python -B demo/make_demo.py

The generator creates a separate sibling folder named VisitRelay-Demo, copies only the application source, seeds fictional data, and hard-disables all outbound provider operations and WhatsApp composer links. It refuses to overwrite an existing demo folder. An optional --destination path is supported; the folder must still be named VisitRelay-Demo. It never reads the main app's database or copies live records.

Start VisitRelay-Demo/Start-VisitRelay-Demo.cmd, then visit http://127.0.0.1:8076 on the hosting PC. Choose a demo account from the sign-in selector or type its email manually. All nine demo accounts use the intentionally public test-only password VisitRelay-Demo-2027!:
- Gym: demo@visitrelay.invalid
- Café: cafe@visitrelay.invalid
- Salon/barbershop: salon@visitrelay.invalid
- Spa/wellness: spa@visitrelay.invalid
- Pet grooming: pet@visitrelay.invalid
- Yoga/dance: yoga@visitrelay.invalid
- Coaching: coaching@visitrelay.invalid
- Restaurant: restaurant@visitrelay.invalid
- Clinic (administration only): clinic@visitrelay.invalid

The original January 1, 2027 local sample contained 100 fictional gym customers, 10,425 attendance records, six months of history and 50 pending reminders. The eight other workspaces have 30 fictional members each, with realistic synthetic attendance, bookings or loyalty balances. Fresh generation uses the current date, so exact counts may vary. Clinic data contains only administrative scheduling, no medical history.

All phone numbers are from reserved fictional NANP 555-0100–0199 ranges. No real records, real tokens, seeded database files, or customer delivery receipts are included in this repository. Never use the demo credentials for a real workspace. The demo session cookie differs from the main app's cookie. Data persists within the separate demo folder after creation and is not intended for actual business use.
