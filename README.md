# Shivansh Trades — Hardware Store + Karigar Pragati

This is the **server-backed Shivansh Trades website**, combining a hardware storefront, a quote/order management system, the Karigar Pragati loyalty program and the searchable product master. It is not a standalone HTML/localStorage demo. The app uses Python, Starlette, Jinja HTML/CSS, and SQLite. The database is shared by every browser connected to the same running server. WhatsApp messages are notification copies, not the database.

## Start on Windows (recommended)

1. Install Python 3.10 or newer. Extract the entire ZIP into a normal folder. Open the **Shivansh_Trades** folder in VS Code, not the ZIP and not the outer download folder.
2. Double-click **START_SHIVANSH.bat** in File Explorer, or enter `.\START_SHIVANSH.bat` in the VS Code terminal. On the first run it creates the virtual environment and installs dependencies (internet required).
3. The browser opens automatically. On first start, use the private setup link (also printed in the terminal). Enter and confirm a password **in the web page**, not the terminal. Admin name is Jeet Kumar and mobile is **7004837998**. If you want to use the requested initial password, enter it yourself; it is not built into the app. Use a new unique strong password before live use.
4. Sign in using the admin mobile and your chosen password. Keep the server terminal open. Closing it stops the website; data remains in SQLite. On later starts just run START_SHIVANSH.bat again.

Home: http://127.0.0.1:8000/ | Admin: http://127.0.0.1:8000/auth/admin-login | Register: http://127.0.0.1:8000/auth/register | Products: http://127.0.0.1:8000/shop | Brand catalogue: http://127.0.0.1:8000/catalog | Karigar: http://127.0.0.1:8000/karigar

If the browser does not open, copy the **complete private setup URL** printed in the terminal. It is only valid once and only on the local computer. Do not share it. If your browser says connection refused, ensure the server remains running. Use one hostname consistently (127.0.0.1 rather than switching between localhost and 127.0.0.1).

### Manual VS Code terminal startup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:KARIGAR_OPEN_BROWSER = "1"
.\.venv\Scripts\python.exe app.py
```

If Python is installed as `py`, use `py -3 -m venv .venv` for the first command. On Linux/macOS, use `python3 -m venv .venv`, then `.venv/bin/python -m pip install -r requirements.txt` and `.venv/bin/python app.py`. Open the URL printed in the terminal.

### Forgot admin password

Stop the existing server (Ctrl+C), then double-click **RESET_ADMIN.bat**. It starts a localhost-only server and opens a one-time private link where the administrator can set a new password in the browser. Existing records remain. Old admin sessions are revoked. Never share the private link. Alternatively stop the existing server and run `python app.py reset-admin` from the virtual environment; that older terminal password prompt is intentionally hidden while typing.

## Storefront and real quote-order workflow

The homepage uses your supplied marketing artwork and navy/yellow identity, shop location and contact details. The storefront has 8 product categories and 58 general product types. The uploaded catalogues additionally supply 6,523 brand/SKU references. General products are requestable types, not proof of actual inventory, and prices are not invented. The customer can:

1. Browse `/shop`, search a category, or search specific product codes under `/catalog`.
2. Add up to 20 different products to the server-backed quote basket, adjust quantities and remove items.
3. Sign in for member-linked requests or continue as a guest, enter delivery/site details and consent, and submit. The order and line quantities are saved in SQLite. A private tracking code is displayed once; save the code and mobile, or track through the signed-in member account. No password or tracking code goes to the shop's WhatsApp log.
4. Send a prefilled WhatsApp notification to **7004837998**. The request is saved even if WhatsApp is closed or unavailable.
5. Track the current quotation and status. A member can also use Dashboard → My quote requests.

Administrator: select **Manage orders** on the admin dashboard, search and open a request, enter the actual quote total, write an update for the customer, and change status to Quote ready → Confirmed by shop → Completed. Cancel an open request if needed. The administrator may send a prepared WhatsApp update to the customer's submitted mobile. Staff must verify the customer, product specs, price, stock, delivery, and payment arrangements before confirming. No live inventory, payment gateway or tax invoice system is configured. Orders are quote requests rather than paid online purchases. There is no auto-crediting loyalty points: staff credit verified completed invoices separately, including the cement rule.

A quote's data is stored server-side in shop_orders and shop_order_lines, with status updates and admin audit entries. The session-scoped cart is stored in shop_cart. These tables are additive, so the prior SQLite database can be migrated by using a verified backup as described below. Previously registered members and their points are retained.

The website includes a customer-contact consent check and server-side form validation, access controls, private tracking hashes, encrypted-in-transit requirement for public use, and no hard-coded admin password. A real deployment still needs HTTPS, hosting and an appropriate published data/privacy/returns policy.

## Loyalty operations

- Members register name, mobile, profession, working area, optional referral, password and consent for non-secret shop WhatsApp notices. Admin can register members directly at the shop, without changing the admin session.
- Admin verifies and approves members; pending members cannot receive purchase points or claim gifts.
- Select **Catalogue purchase**, search any product code, then click **Credit**. Enter member's registered mobile, quantity, actual verified net invoice line value after discounts, and a unique invoice/line reference. The server determines the points, not the browser and not the MRP. One complete ₹100 earns 1 point per catalogue line.
- For non-catalogue purchases select **General purchase**. Cement requires whole bags and earns 5 points per complete group of 10, TMT earns 15 per tonne. Other general rules below remain.
- Duplicate invoice/line references are rejected across both purchase modes. For multi-item invoices, assign unique line IDs like INV-101-1 and INV-101-2. Enter only verified sales. No refund/chargeback automation is included; do not credit returned items.
- Members view a ledger and request gifts. Points are reserved on request. Admin approves, marks delivered, or rejects and refunds. Rejected gift refunds do not increase lifetime points.
- Admin views the WhatsApp log and exports members CSV. The log records messages even if no API is configured.

### Earning and redemption rules

| Category | Qualifying unit | Points |
|---|---:|---:|
| Catalogue items (Astral / CERA / Texaro) | ₹100 actual net sale value | 1 |
| Cement | 10 bags | 5 |
| General plumbing fittings | ₹1,000 | 10 |
| Electrical wires & switches | ₹1,000 | 8 |
| Paint, putty & waterproofing | ₹1,000 | 12 |
| TMT steel | 1 tonne | 15 |
| Tiles & flooring chemicals | ₹1,000 | 10 |

Catalogue sample: verified actual net line amount ₹1,250 earns 12 points. Cement: 10 bags = 5 points; 25 bags = 10 points. Only complete units earn points, per invoice line. An active verified referrer earns 50 points and an eligible referred member earns 25 points at initial approval.

Bronze 500 points = professional toolkit + digital member ID; Silver 1,500 points = premium hand-tool set + priority delivery; Gold 3,500 points = smartphone or power tool kit + contractors meet invitation. No cash redemption or rupee wallet. Validate margins and gift availability before launch.

### Catalogue references

The included CSV seeds 6,523 distinct brand/SKU records in SQLite: Astral Pipes 4,681, Astral Bathware 1,084, CERA Luxe 452, Texaro Bathware 54, Texaro Sanitaryware 252. 6,319 automatically extracted reference prices; 204 need verification. All are historical references from the five supplied PDFs, and some labels/prices may need checking against the original source page. The actual amount on the verified invoice is always the points basis. General shop rules are in the CSV too, but excluded from the SKU count. Existing IDs and transactions remain stable on restart. CSV is imported with INSERT OR IGNORE; editing a CSV row won't silently alter already-imported product records. Changes to existing products require an explicit migration or admin maintenance.

## WhatsApp to +91 7004837998

### Works immediately with no API key: manual send

Registration is saved first. A successful registration page includes a prefilled WhatsApp contact link. The member taps Send in WhatsApp. Admin can also open the prepared messages from **Admin dashboard → WhatsApp log**, then confirm manual sending. The log records manual confirmation, **not independently verified delivery**. If the member already sent the registration, mark it recorded rather than send a duplicate.

Shop quote requests, new-member registration, member approval/blocking, referral bonuses, purchase transactions, gift requests/status changes and password reset request/completion generate non-secret event snapshots. Registration details include name, mobile, trade, area, member ID, referral and membership status. Passwords, password hashes, login sessions and reset codes are never included in shop notifications. Legacy accounts imported from the previous server are asked to renew consent before sending future transaction notifications; old queued records requiring consent are not retroactively sent.

### Optional automatic delivery (official WhatsApp Business Platform)

This requires the shop to set up an authorized sender in Meta's WhatsApp Business Platform, a recipient capable of receiving messages (the fixed recipient here is +91 7004837998, which should be distinct from the sender), the recipient's consent, a phone number ID, a suitable access token with message permission, a supported Graph API version and an **approved** message template. No credentials are included. Provider onboarding, template approvals and billing are the shop's responsibility. Automatic sending is disabled until explicitly configured.

Configure a template with four positional body parameters, for example (subject to Meta approval):
```
Karigar Pragati shop update.
Event: {{1}}.
Member: {{2}}.
Registered mobile: {{3}}.
Details: {{4}}.
Review this event in your Karigar Pragati admin portal.
```
Use the actual approved template name and language. The following are PowerShell environment variable examples (replace placeholder values on the shop computer; do not share tokens in chat or source code):

```powershell
$env:KARIGAR_WA_AUTO = "1"
$env:KARIGAR_WA_GRAPH_VERSION = "vXX.X"
$env:KARIGAR_WA_PHONE_ID = "YOUR_NUMERIC_PHONE_NUMBER_ID"
$env:KARIGAR_WA_ACCESS_TOKEN = "YOUR_PRIVATE_ACCESS_TOKEN"
$env:KARIGAR_WA_TEMPLATE = "your_approved_template_name"
$env:KARIGAR_WA_LANGUAGE = "en_US"
.\START_SHIVANSH.bat
```

Use the current supported version from your Meta developer dashboard, not the placeholder. Keep secrets server-side. The worker submits consented queued messages using the official Graph API. Messages persist in the outbox before sending; **accepted** means that Meta returned a message ID, not that a phone received it. No webhook delivery tracking is configured. Rejected requests are marked failed; ambiguous provider results are marked unknown, not automatically retried. Confirm earlier delivery before retrying or sending manually. Stop the worker before manually sending an API-queued message. Long template detail parameters are normalized and capped; complete details stay in SQLite and are accessible via the admin portal. See the official overview: https://developers.facebook.com/documentation/business-messaging/whatsapp/overview

There is no unauthorized WhatsApp Web or browser automation. The bundled test substitutes a mock provider response; actual API delivery has not been tested and requires your account.

## Member forgot-password workflow

Member clicks Forgot password, enters mobile and requests a reset. Admin verifies the actual account owner, opens the reset request and generates a random one-time code, valid 15 minutes. Admin sends the code only to the verified member's registered number using the separate manual WhatsApp link. Member enters mobile, code, and matching new passwords on the reset page. Old sessions are revoked. Do not share reset tokens with the shop's notification log.

## Database and backup

The server creates **data/karigar.sqlite3** automatically. Tables store user accounts, sessions, products, general shop items, quote baskets, customer orders and line items, purchases, point ledger, gift claims, resets, limits, audit and WhatsApp message records. No browser-localStorage database is used. Users' passwords are salted PBKDF2 hashes, never plaintext. The data folder is not served by the website.

Double-click BACKUP_DATABASE.bat after installing the environment. It produces a consistent SQLite backup in data/backups. Keep secure off-device backups. To restore, stop all server processes, preserve the current database and its WAL/SHM files separately, replace data/karigar.sqlite3 with the selected backup, and restart. Restoring loses changes made after the backup.

**Upgrading an earlier Python/SQLite version:** stop the old server and back up its database. Extract this ZIP to a new folder. Copy the backup of the previous `data/karigar.sqlite3` into the new `data` folder before startup; the new tables/consent column are added automatically. Keep the old folder untouched until you verify. Existing HTML demo browser storage is not automatically migrated. No live records were copied into this deliverable.

## Access from customers' phones

Default local address 127.0.0.1 works on the PC running the server only. For **temporary test-data-only** Wi-Fi testing, first complete localhost admin setup, stop the server, then run:

```powershell
$env:KARIGAR_HOST = "0.0.0.0"
.\.venv\Scripts\python.exe app.py
```

Open the PC's local IPv4 address with port 8000 from another device on the same trusted network. Do not expose the development HTTP server publicly or use real member passwords over unencrypted network connections. For public access deploy to a managed host with HTTPS, firewall, controlled backups, monitoring, appropriate proxy/client-IP configuration, `KARIGAR_SECURE_COOKIE=1`, a security review and a privacy/consent policy. Do not use secure-cookie mode on ordinary local HTTP. Public hosting, domain configuration, delivery webhooks and real WhatsApp credentials are not included. The app is intended for a single server process/small shop, not high-scale concurrent production.

## Tests

From the extracted directory, install development requirements and run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m unittest -v test_app test_store
```

Tests cover browser first-time setup, account registration and approval, member/admin sessions and CSRF recovery, catalogue seeding/search, catalogue invoice credit, cement rule, duplicate protection, gift reservations/refunds/fulfilment, password reset, CSV export, account protection, notification persistence and mock API acceptance. The storefront tests also verify basket isolation, valid quantities, guest order tracking, admin quote/status updates, member-linked requests, and persistence after database reinitialization. A real local Uvicorn HTTP smoke test verified the first-start administrator setup, storefront, products, catalogue, Karigar, registration, tracking and poster endpoints. Browser pixel rendering was not verified in the test environment; the local browser binary was unavailable. No real customer data or live outgoing WhatsApp messages used in tests.
