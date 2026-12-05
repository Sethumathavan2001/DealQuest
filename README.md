# Dealquest: ticket-deal store (Django)

Dealquest sells products through **ticket offers**. Each product has one offer set by the admin:

- an **original price** (for example ₹1,00,000, shown crossed out),
- a **ticket price** that every buyer pays (for example ₹30,000),
- a **ticket count** between 4 and 8.

When you buy a product at its ticket price you receive that many **ticket coupons** to share. Each coupon lets one person
buy **any product with the same ticket count and ticket price**. That person pays the same ticket price, gets their own
tickets, and can share them in turn.

Payments come from an internal **wallet**. There is **no payment gateway**. To add money, a customer submits a request,
pays the admin directly (Google Pay / UPI / bank transfer, using the details the admin publishes), and uploads a screenshot
or PDF of the payment. The admin checks it and approves, which credits the wallet. Withdrawals work the other way round:
the customer gives their GPay/UPI or bank details, the admin sends the money and approves the request.

Orders are delivered by the store's own **delivery partners** (employees). The admin adds their accounts, chooses a
partner when marking an order shipped, and the partner sees it in a separate **delivery app** (`/delivery/`), hands the
parcel over, and uploads a **photo as proof of delivery**, which the customer sees on their order page.

Stack: **Django 5 · SQLite · Bootstrap 5 (CDN) · HTMX (CDN) · Chart.js (CDN) · Pillow**. Everything runs locally for free.

| Home: every ticket deal | Cart: tickets people sent you | Using a ticket |
|---|---|---|
| ![Home](docs/screenshots/home.png) | ![Cart](docs/screenshots/cart.png) | ![Coupon products](docs/screenshots/coupon-products.png) |

| Sharing your tickets | Admin: add product + ticket offer | Admin: order with ticket chain |
|---|---|---|
| ![Share](docs/screenshots/share-tickets.png) | ![Add product](docs/screenshots/panel-add-product.png) | ![Order chain](docs/screenshots/panel-order-chain.png) |

| Admin: ship with a delivery partner | Delivery app (phone) | Customer: proof of delivery |
|---|---|---|
| ![Ship with partner](docs/screenshots/panel-ship-with-partner.png) | ![Delivery app](docs/screenshots/delivery-app.png) | ![Proof of delivery](docs/screenshots/order-delivery-proof.png) |

---

## Example flow

1. The admin adds *Nova X Pro Smartphone*: original price ₹1,00,000, ticket price ₹30,000, **4 tickets**.
2. Aarav buys it directly and pays ₹30,000 from his wallet. His order is placed straight away and he gets
   **4 ticket coupons** (`DQ-XXXX-XXXX`).
3. On the *Share your tickets* page, Aarav fills in one person per ticket. For each ticket he can:
   - send it to an **existing user** (by email or phone, e.g. `+91 98765 43210`),
   - create a **new user** (name, email, phone with country code, and a **password Aarav sets for them**). The account is
     created and they're emailed the ticket; they log in with that password or choose their own from the link in the email,
   - **keep it for himself**.
4. Diya receives one. It shows in her **Cart** tab (with a count badge in the navbar). Clicking it opens the home page
   filtered to the **4-ticket, ₹30,000 products** (the phone, a laptop and a TV in the demo data).
5. Diya picks the laptop and pays ₹30,000. Her order is placed and she gets **4 tickets of her own** to share.
   The tree continues the same way.
6. As soon as Aarav pays, his order appears in the admin's **Delivery → To ship** list. The admin chooses a delivery
   partner (say Ravi) and presses **Mark as shipped**. The order shows up in Ravi's delivery app; Aarav sees "Out for
   delivery with Ravi" and his phone number. Ravi hands the parcel over, takes a photo and presses **Mark as delivered**.
   Aarav sees the photo under *Proof of delivery*. Shipping never waits for his tickets to be used.

Rules:
- A ticket can be used once, only by the person it was sent to, and only on a product with the same ticket count and
  ticket price.
- One person can get at most one ticket from the same purchase.
- A sent ticket that hasn't been used can be **taken back** by the sharer and given to someone else.
- Tickets **never expire**.
- **Nobody earns money from anybody else's purchase.** The only money movements are buyer → store (purchase) and
  store → buyer (refund). This is deliberate: paying people for the purchases of those below them would turn the ticket
  tree into a money-circulation scheme, which is illegal in India (Prize Chits and Money Circulation Schemes (Banning) Act, 1978).
- For the same reason, **delivery never depends on other people buying**: what you paid for can be shipped right away.

## Features

**Customers**
- Register, log in with email, log out, forgot password (emails print to the console), edit profile, change password
- **Phone numbers with country codes**: a country list (245 countries, India first) next to the number, on registration,
  the profile and the *new user* ticket form. Numbers are checked for that country's length, a leading `0`, `+91` or
  `0091` is understood, and the country is stored with the number (`phone_country` = `IN`, `country_code` = `+91`,
  `phone` = `9876543210`). The same number may exist under two different country codes.
- **Show-password eye** on every password field (login, register, reset, change, share)
- **Tickets** (home): every active ticket deal with ticket-count pills (4–8), search, category filter, sorting
  (featured / newest / ticket price / biggest saving) and pagination
- Product page: original vs ticket price, saving, ticket count, buy button with wallet-balance check, **product description
  and specifications table**, more deals with the same ticket count
- **My tickets**: every purchase with its tickets (not shared / sent / used) and a *Share* page with one form per ticket
- **Cart**: tickets other people sent you, each linking to the products it can buy, plus tickets you've already used
- **My orders** with the delivery progress (Placed → Shipped → Delivered), the delivery partner's name and phone while
  it's out for delivery, the **delivery photo** once delivered, and the tickets each order gave you
- **Wallet**: balance, transaction history, **add-money requests** (see where to pay, upload a screenshot or PDF of the
  payment, follow the status) and **withdrawal requests** to a GPay/UPI number, UPI ID or bank account
- If the shipping address is missing at checkout, the buyer is sent to the profile page and brought back afterwards

**Roles**

| Role | Logs in at | Sees |
|---|---|---|
| Customer | `/accounts/login/` (email) | the shop: tickets, cart, orders, wallet |
| Delivery partner | `/delivery/login/` (email **or** phone number) | only the delivery app |
| Admin | `/accounts/login/` | the shop plus the admin panel |

There is no sign-up for delivery partners: only an admin can create their accounts. A partner who logs in through the
main login is sent to `/delivery/`, every other page redirects them back there, and customers and admins get a 403 on
`/delivery/`. The delivery login refuses customer accounts.

**Delivery app (`/delivery/`, delivery partners only)**
- Its own login page and layout in the shop's style (navy navbar with a *Delivery* badge, orange-pink buttons, orders
  shown as ticket-style slips), built for phones with a bottom tab bar: *To deliver* (with a count), *Delivered*,
  *Password*, *Log out*. The home page shows how many orders are left, delivered today and delivered in all
- **To deliver**: the orders allocated to me that are out for delivery, oldest first, with the customer's address,
  a **Call** button and a **Map** link (Google Maps search for the address)
- **Order page**: the address and a photo form. On a phone the file button opens the camera (`capture="environment"`),
  with a preview and a 3-step guide (hand it over → take a photo → mark delivered). A photo is required; a note is optional (e.g. "Received by the customer's father")
- The photo is checked (real JPG/PNG/WEBP, up to 15 MB), turned the right way up, shrunk to at most 1600 px and saved as
  JPEG **without EXIF data** (so no GPS location), in `PRIVATE_MEDIA_ROOT`. Only the customer, the partner who took it
  and admins can open it
- **Delivered**: my finished deliveries with their photos; **Password**: change my own password
- A partner can only see and deliver orders allocated to them, and only while they're out for delivery

**Admin panel (`/panel/`, staff only)**
- Dashboard: users, products, orders, revenue, tickets issued / not shared / sent / used / cancelled, redemption rate,
  wallet total, pending withdrawals, and charts (*orders per day*, *revenue by product*)
- **Products & tickets**: list and filter (category, ticket count, active); **add or edit** name, category, description,
  **specifications** (one `Name: Value` per line), image, stock, **original price, ticket price and ticket count** (with a
  live ticket preview); activate/deactivate; delete
  (blocked once a product has orders)
- Categories: add, edit, delete
- **Ticket coupons**: filter by status, ticket count, code, owner or recipient; per-ticket page to **give it to someone**,
  **take it back** or **cancel** it, see the orders placed with it and the products it can buy
- **Orders**: filter by status, source (direct / ticket) and code; detail page with the **ticket chain** from the first purchase
  down to the order, the tickets it issued, a Delivery card, and status changes PLACED → SHIPPED → DELIVERED or CANCELLED.
  Wherever an order can be marked shipped (Orders list, order page, Delivery page) there is a **Choose delivery partner**
  dropdown (with how many orders each partner is carrying), and shipping is refused without one
- **Delivery** (sidebar badge = orders to ship): tabs *To ship* (every paid order not shipped yet, oldest first),
  *Shipped* and *Delivered*; search by order #, customer, phone, product or partner name, filter by partner. Each row
  shows the address and **Choose delivery partner → Mark as shipped**. Shipped orders can be **reassigned** to another
  partner. Delivered orders show who delivered them, when, and the photo. An admin can still mark an order delivered
  without a photo if needed
- **Delivery partners** (Team): list with orders on the way, delivered count and last delivery; **add a partner** (name,
  login email, phone, password typed or generated and **shown once** with the login page address); per-partner page to edit
  details, deactivate (they can't log in or get new orders), **set a new password**, and see their current and past
  deliveries with photos
- **Ticket details** (read-only report): every purchase with its tickets issued, used, sent, not shared and remaining
  (sent + not shared), a progress bar, and an *All tickets used* badge. Switch to **By product** to add the purchases up
  per product. Filters: *All tickets used* / *Partly used* / *None used yet* (with counts), product, tickets per purchase,
  active / cancelled / all orders, search by buyer email, name, phone, product or order #, and sorting (newest, oldest,
  most used, most remaining). Totals for the current filter are shown on top. Delivery doesn't depend on it.
- Users: search, detail (profile, wallet, orders, tickets owned and received, withdrawals), activate/deactivate,
  **Add money / Deduct money**
- Passwords: the Users list shows whether each user has a password. Passwords are stored as one-way hashes, so they can't be
  displayed. Instead an admin can **set a new password** (typed or generated, shown once to pass on) or **email a reset link**.
  Only a superuser can change another admin's password.
- **Payment details**: the Google Pay / UPI numbers and bank accounts customers pay to when adding money (details,
  optional QR code, instructions, show/hide, order). Customers can't create add-money requests until at least one is shown.
- **Add-money requests**: queue of uploaded proofs (sidebar badge) with search by email, name, UTR or `DQ-TOPUP-<id>`;
  the detail page shows the screenshot or PDF next to the request, with *Approve & add money* or *Reject* (note required)
- Wallet-transactions ledger and **withdrawals** (shows where to send the money; approve once paid, or reject with a note)
- Everything is also registered in the Django admin (`/admin/`); order status is read-only there, so shipping always
  goes through the panel (which needs a partner) and cancelling always refunds

**Quality**
- Settings from `.env` through `django-environ`
- Business rules live in service modules (`wallet/services.py`, `coupons/services.py`, `orders/services.py`), never in views
- Row locks (`select_for_update`) inside `transaction.atomic`, and SQLite in `IMMEDIATE` mode, so a ticket can't be used twice
  and stock can't go negative under concurrent requests
- CSRF on every form, login and staff checks, custom 403/404/500 pages
- Payment proofs are checked (real PDF or image, up to 5 MB), stored in `PRIVATE_MEDIA_ROOT` outside the public media
  folder, and served only to their owner and staff
- Delivery photos get the same treatment: private storage, permission-checked view, `Cache-Control: private, no-store`
- 203 tests; GitHub Actions runs them on every push

---

## Setup

Requires Python 3.11+.

```bash
python -m venv venv
# Windows:  venv\Scripts\activate      macOS/Linux:  source venv/bin/activate
pip install -r requirements.txt

cp .env.example .env          # Windows: copy .env.example .env  (then set SECRET_KEY)
python manage.py migrate
python manage.py seed_demo    # demo data (use --reset to wipe and reseed)
python manage.py runserver
```

Open http://127.0.0.1:8000/. The admin panel is at http://127.0.0.1:8000/panel/.

### Demo logins

| Role | Email | Password |
|---|---|---|
| Admin (panel + Django admin) | `admin@dealquest.test` | `admin123` |
| Customers | `customer1@dealquest.test` … `customer10@dealquest.test` | `customer123` |
| Delivery partners (at `/delivery/login/`) | `delivery1@dealquest.test` (Ravi Kumar, or `9876500101`), `delivery2@dealquest.test` (Suresh Babu, or `9876500102`) | `delivery123` |

The seed creates 10 customers with ₹1.5–2.5 lakh wallet balances, 6 categories, 13 products covering every ticket count
(4 to 8) with descriptions and specs, a ticket tree three levels deep, tickets waiting in carts, orders in every delivery
state (delivered by a partner with a demo photo, out for delivery with each partner, waiting in Delivery → To ship, one cancelled), withdrawal requests, two **demo** payment-detail entries and three add-money requests (approved, waiting
for review with a proof, waiting for proof).

On a real site, open **Panel → Payment details** and replace the demo entries with your own GPay/UPI and bank details.

### Images

The logo (`static/img/logo.png`, `favicon.png`) and the 13 product illustrations (`core/seed_images/`) are drawn with Pillow by:

```bash
python scripts/generate_images.py
```

They are committed, so you only need to run it if you change the drawings.

### Running the tests

```bash
python manage.py test
```

The suite covers buying directly and with a ticket, the right number of tickets per purchase, ticket matching
(count and price), sharing to existing / new / self, one ticket per person per purchase, taking back, admin give / cancel,
cancellations (refund, unused tickets cancelled, used ticket returned to the cart), a three-level chain where nobody's
balance changes from anyone else's purchase, the wallet rules, add-money requests (proof checks, private access,
approve once only, reject with a note), withdrawal details, phone numbers with country codes, the password eye, product
specs, admin password tools, admin-only access, and the customer and panel pages.

---

## How tickets work

```mermaid
stateDiagram-v2
    [*] --> AVAILABLE: buyer's purchase issues N tickets
    AVAILABLE --> SENT: owner shares it (or keeps it for himself)
    SENT --> AVAILABLE: owner / admin takes it back
    SENT --> REDEEMED: recipient buys a matching product
    REDEEMED --> SENT: that order is cancelled (ticket goes back to the cart)
    AVAILABLE --> CANCELLED: admin cancels / issuing order cancelled
    SENT --> CANCELLED: admin cancels / issuing order cancelled
```

- `coupons/services.purchase()` locks the product and the ticket, checks the profile, stock and that the ticket was sent
  to this buyer and fits the product, creates the order, debits the wallet (`PURCHASE`, reference `order:<id>`),
  reduces stock, marks the ticket used and issues `ticket_count` new tickets to the buyer. If the balance is too low
  everything rolls back and the ticket stays in the cart.
- Changing a product's ticket count or ticket price later doesn't change tickets already issued; they keep matching
  products with their original count and price.
- **Cancelling an order** (admin) refunds the price paid, returns the unit to stock, cancels the order's unused tickets
  and gives the ticket it was bought with back to the buyer's cart (unless that ticket's own purchase was cancelled too).

## How the wallet works

- Each user has exactly one `Wallet`, created by a `post_save` signal.
- **`wallet/services.py` is the only code that changes a balance.** `credit()`, `debit()` and `refund()` lock the wallet row
  inside `transaction.atomic` and write a `WalletTransaction` with the signed amount, type, `balance_after`, reference,
  note and `created_by`. The ledger always adds up to the balance.
- A database `CHECK` keeps balances from going negative; `debit()` raises `InsufficientBalance`
  ("Insufficient balance, ask admin to add funds").
- `refund()` is idempotent per reference (`order:12`, `withdrawal:3`).
- **Adding money**: `create_topup()` opens a request (at most 3 open per user, up to ₹10,00,000 each); the customer pays
  to one of the admin's payment details with `DQ-TOPUP-<id>` in the note and uploads proof (`submit_topup_proof()`).
  `approve_topup()` locks the request so it can only be credited once (`TOPUP`, reference `topup:<id>`);
  `reject_topup()` needs a note, which the customer sees.

  ```
  AWAITING_PROOF → IN_REVIEW → APPROVED (wallet credited)
         │              └────→ REJECTED (note shown to the customer)
         └→ CANCELLED (by the customer, before approval)
  ```
- **Withdrawals** hold the amount when requested, together with where to send it (GPay/UPI number, UPI ID, or bank
  account name, number, IFSC and bank). The admin pays offline and approves, or rejects, which refunds the hold.

| Type | Direction | Created by |
|---|---|---|
| `TOPUP` | + | add-money request approved by the admin |
| `ADMIN_CREDIT` | + | admin "Add money" |
| `ADMIN_DEBIT` | − | admin "Deduct money" |
| `PURCHASE` | − | buying a product (directly or with a ticket) |
| `REFUND` | + | order cancelled, withdrawal rejected |
| `WITHDRAWAL` | − | withdrawal request (hold) |

## ER diagram

```mermaid
erDiagram
    User ||--|| Profile : has
    User ||--|| Wallet : owns
    Wallet ||--o{ WalletTransaction : records
    User ||--o{ WithdrawalRequest : requests
    User ||--o{ TopUpRequest : "adds money"
    PaymentMethod ||--o{ TopUpRequest : "paid via"
    Category ||--o{ Product : contains
    User ||--o{ Order : places
    Product ||--o{ Order : "ordered as"
    Order ||--o{ Coupon : "issues ticket_count"
    User ||--o{ Coupon : "owns (sharer)"
    User ||--o{ Coupon : "receives"
    Coupon ||--o{ Order : "used for"
    User ||--o{ Order : "delivers (role DELIVERY)"

    User { int id string email UK string phone_country "ISO, e.g. IN" string country_code "e.g. +91" string phone "UK with country_code" string role "CUSTOMER, ADMIN or DELIVERY" bool is_active bool is_staff }
    Profile { string full_name text address string city string pincode "PIN / postal code" }
    PaymentMethod { string kind "UPI or BANK" string label text details image qr_code text instructions bool is_active int sort_order }
    TopUpRequest { decimal amount string status file proof "private storage" string transaction_ref string admin_note fk processed_by }
    Wallet { decimal balance "CHECK >= 0" }
    WalletTransaction { decimal amount "signed" string type decimal balance_after string reference string note fk created_by }
    WithdrawalRequest { decimal amount text payout_details string status string admin_note fk processed_by }
    Category { string name string slug }
    Product { string name string slug text description text specs image image decimal price "original" decimal ticket_price "CHECK <= price" int ticket_count "4-8" int stock bool is_active bool is_featured }
    Order { decimal price_paid string source "DIRECT or COUPON" fk coupon string status text shipping_address "snapshot" fk delivery_partner datetime shipped_at datetime delivered_at file delivery_photo "private storage" string delivery_note }
    Coupon { string code UK int ticket_count decimal price fk source_order fk owner fk recipient string status datetime sent_at datetime redeemed_at }
```

## Project layout

```
dealquest/      settings, root urls
core/           home view, template filters (Indian ₹ formatting), seed_demo command, demo product details, seed_images/, testutils
accounts/       custom User (email login, phone with country code), Profile, auth views, phone.py + country_data.py
wallet/         Wallet, WalletTransaction, WithdrawalRequest, PaymentMethod, TopUpRequest, private proof storage,
                services.py (the only place balances change)
catalog/        Category, Product (ticket offer), ticket list / product / buy views
coupons/        Coupon, services.py (purchase, share, take back, admin actions), My tickets, Share and Cart pages
orders/         Order, services.py (status changes, cancellation, confirm_delivery), order pages, delivery-photo view
delivery/       delivery-partner app at /delivery/: login, allocated orders, photo upload, middleware keeping partners in it
panel/          staff admin panel at /panel/
scripts/        generate_images.py (logo + product illustrations)
templates/      Bootstrap 5 templates
static/         app.css, password-toggle.js (show-password eye), images
docs/           README screenshots
```
