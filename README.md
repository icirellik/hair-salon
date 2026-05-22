# Snip & Style — a tiny HTMX salon booking site

A small salon booking app, written as a sandbox for learning
[HTMX](https://htmx.org/). FastAPI on the backend, server-rendered Jinja2
templates, SQLite for storage. **No JS framework, no bundler, no build step.**
The only client-side dependency is the HTMX script tag in `base.html`.

If you've spent time with React/Vue/Svelte, the interesting question to hold
in your head while reading the code is: *where would I have written
JavaScript here, and what replaces it?*

---

## What's in the demo

- **3 stylists**, each with their own working hours, working days, bio, and
  service menu. Maya works Mon–Sat 9–5, Theo Tue–Sat 10–7, Sofia Wed–Sun
  11–6. Pick the wrong day and the UI tells you which days that stylist
  takes off.
- **5 services** with variable durations and prices. A 30-minute haircut and
  a 90-minute color use the same booking flow — the time-slot grid adapts.
- **Per-stylist availability** that respects overlapping bookings (a Color
  booking at 10:00 blocks 10:00, 10:30, *and* 11:00 because it runs 90
  minutes).
- **Blackout dates** — admin can mark a stylist as unavailable on a specific
  date and customers immediately stop seeing slots for them.
- **Optional customer email** with a fake confirmation. The "we sent you an
  email" message is real-feeling; the email itself is just logged to the
  server console (look for `[fake email] To: ...` in the uvicorn output).

---

## The mental model in one paragraph

In a typical SPA, the server speaks JSON and the client owns the DOM. The
client fetches data, runs it through a component tree, decides what to
render, manages local state, and writes to the DOM. HTMX deletes most of
that. **The server returns HTML fragments, and the browser swaps them into
the page.** No JSON, no client-side state, no virtual DOM, no router. Every
interactive moment in this app is one HTTP request that returns a chunk of
HTML, plus an attribute on an element telling the browser *where to put it*.

Everything below is a consequence of that.

---

## What's actually novel about it

Most of HTMX's individual ideas are old (`<iframe target>`, XHR, jQuery's
`$.load`). What's novel is the **packaging** — it makes that style of
development comfortable enough that you can build a real app this way
without fighting the platform.

### 1. HTML attributes *are* the behavior

Every interaction in this app is declared in the markup, not in script. The
admin filter row (`templates/admin.html`) is two `<select>` / `<input>`
elements that both fire the same `hx-get`:

```html
<form class="filter-row">
  <input type="date" name="date"
         hx-get="/admin/appointments"
         hx-target="#appointments"
         hx-trigger="change, load"
         hx-include="closest form" />
  <select name="stylist_id"
          hx-get="/admin/appointments"
          hx-trigger="change"
          hx-include="closest form">
    ...
  </select>
</form>
```

`hx-include="closest form"` means "send every other input in this form
along with the request." Changing the date sends the current stylist too,
and vice versa. The server doesn't need to know or care which one moved.
Zero JavaScript.

### 2. State lives in the database and the URL — not in the client

There's no `useState`, no store, no reactive signal anywhere in this app.
"Is this slot taken?" is a SQL query. "Which stylist did I pick?" is a
hidden input the server put in the booking form. When the customer books
and the form swaps for a confirmation, the *server* decided what to show
next — the browser just dropped the HTML in.

This matters because the bugs you write when state is duplicated
client-side (stale caches, optimistic-update reconciliation, "why doesn't
this re-render") simply cannot happen. There is one source of truth and it
is on the server.

### 3. The server is allowed to return *any HTML it wants*

`POST /book` is the clearest example (`main.py:152`). On success it returns
a green confirmation card. On a race-condition conflict it returns the
booking form again, pre-filled with the customer's input and an inline
error banner, status 409. Same endpoint, two completely different shapes.
The browser doesn't know or care — it just swaps whatever came back into
`#booking-form`.

Try doing that in a JSON API. You'd invent a `result.type` discriminator,
write a switch in the client, keep both branches in sync, and end up with
the rendering logic in two places. Here it's one Jinja `if` on the server.

### 4. Race conditions are handled at the database, not the UI

With variable-duration services, "is this slot free?" can't be a UNIQUE
constraint anymore — a 30-minute Haircut at 10:30 conflicts with a Color
that started at 10:00. So `create_appointment` (`db.py:267`) runs an
overlap check and the insert in the same connection:

```python
overlap = conn.execute(
    """SELECT 1 FROM appointments
       WHERE stylist_id = ? AND date = ?
         AND start_time < ? AND end_time > ?
       LIMIT 1""",
    (stylist_id, date, end_time, start_time),
).fetchone()
if overlap:
    raise SlotTakenError(...)
```

SQLite's writes are serialized so the check and the insert race-safely
within one logical transaction. The client doesn't poll, lock, or
coordinate. There is no "is this slot still available" check before
submitting — the only check that matters is the one the database does at
INSERT time.

### 5. Cascading swaps — the headline HTMX pattern

Booking a haircut is **five distinct partial swaps** on a single page, with
no JavaScript at all:

```
1. Click a stylist card    → service picker swaps in       (#booking-area)
2. Click a service tile    → date+slots widget swaps in    (#booking-area)
3. Change date input       → slot grid swaps in            (#slots inside widget)
4. Click a time slot       → booking form swaps in         (#booking-form)
5. Submit form             → confirmation swaps in         (#booking-form)
```

Each response is a fragment of HTML. Each fragment contains the HTMX
attributes for the *next* step in the cascade. The client never knows what
the flow is — it just keeps swapping in what the server hands it. Adding a
sixth step (a tip selector, an upsell, a captcha) means adding one route
and one template; the client doesn't change.

### 6. Partials are just templates

`templates/partials/service_picker.html` is a Jinja file with no `<html>`,
no `<head>`, no `<body>` — just a `<section>` with the service tiles.
FastAPI returns it through the same `Jinja2Templates` it uses for full
pages. There is no concept of "this is a component" vs "this is a page." A
response is a string of HTML; sometimes that string is a whole page,
sometimes it's a `<table>`, sometimes it's a single `<tr>` (when you cancel
an appointment, the row deletes itself by being replaced with nothing).

### 7. The Network tab is the dev tools

Open it while clicking around. Every interaction is one request returning
plain, readable HTML. You can see *exactly* what the server sent and where
it went. Compare this to debugging a React app where the network shows
opaque JSON and the actual rendering happens in a tree of components you
have to inspect separately.

---

## Walkthroughs

### A. The cascading booking flow

1. **Landing page (`/`)** renders three stylist cards
   (`partials/stylist_card.html`). Each "Book with X" button has
   `hx-get="/book/services?stylist_id=X"` `hx-target="#booking-area"`.
2. The server returns `partials/service_picker.html` — a section listing
   just the services *this* stylist offers (Theo doesn't see Color). Each
   tile has `hx-get="/book/widget?stylist_id=X&service_id=Y"` targeting
   the same `#booking-area`. The picker replaces itself.
3. The widget (`partials/booking_widget.html`) contains a date input plus
   two hidden inputs holding stylist_id and service_id. The date input
   uses `hx-include` to ship those hidden values along with the date —
   so the slot URL stays clean: `/slots`, no IDs in the path.
4. `partials/slots.html` renders only the start times where the service
   fits, the stylist is working, and nothing overlaps. Each button has
   `hx-get="/book/form?..."` `hx-target="#booking-form"`.
5. The form (`partials/booking_form.html`) submits via `hx-post` targeting
   itself (`hx-swap="innerHTML"` on `#booking-form`). Success returns the
   confirmation card; conflict returns the form again with an error.

Five swaps, three target divs (`#booking-area`, `#slots`, `#booking-form`),
zero lines of JavaScript.

### B. Expand a stylist bio in place

Each stylist card lives inside `<article id="stylist-card-{id}">`. The
"Read more" button is:

```html
<button
  hx-get="/stylists/{{ stylist.id }}"
  hx-target="#stylist-card-{{ stylist.id }}"
  hx-swap="outerHTML">
  Read more
</button>
```

The server returns `partials/stylist_card_expanded.html` — the same
`<article id="stylist-card-{id}">` wrapper, but bigger, with the full bio
and a "Show less" button that does the reverse. Only that one card swaps.
The other two are untouched.

### C. Admin: filter and lazy-load

The admin page (`/admin`) loads with **empty** appointments and blackouts
divs. They populate themselves via `hx-trigger="load"`:

```html
<div id="blackouts" hx-get="/admin/blackouts" hx-trigger="load"></div>
```

This pattern is "lazy load" — useful when a section is heavy or needs auth
that wasn't yet validated. The main page renders fast and each section
fetches itself. The same `hx-trigger="load"` is on the date input so
today's appointments appear without a click.

### D. Admin: cancel an appointment row

In `partials/appointments.html`, each row's Cancel button:

```html
<button
  hx-delete="/admin/appointments/{{ appt.id }}"
  hx-confirm="Cancel this booking?"
  hx-target="closest tr"
  hx-swap="outerHTML swap:200ms">
  Cancel
</button>
```

- `hx-confirm` triggers a native `confirm()` dialog before sending.
- `hx-target="closest tr"` walks up the DOM to the row.
- `hx-swap="outerHTML swap:200ms"` waits 200ms before doing the swap, so
  the `.htmx-swapping` CSS class can fade the row out.
- The server returns an empty 200 — the row gets replaced with nothing
  and vanishes.

Same pattern is reused in `partials/blackouts.html` for removing time-off
entries.

### E. Admin: add a blackout (form-resubmits-self)

The "add time off" form posts to `/admin/blackouts`, which **re-renders
the whole `#blackouts` fragment**:

```html
<form hx-post="/admin/blackouts" hx-target="#blackouts" hx-swap="innerHTML">
```

On success: the fragment comes back with the new row added.
On duplicate: the fragment comes back with an error banner and the form
pre-filled. Either way the client doesn't have to know — it just swaps in
what the server sent.

---

## Run it

Requires Python 3.12+.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env       # then edit ADMIN_PASSWORD and SESSION_SECRET
uvicorn main:app --reload
```

Open <http://localhost:8000>. Watch the uvicorn console as you book — the
fake confirmation email shows up there.

Reset the demo by deleting `salon.db`. (Stylists, services, and the
stylist↔service mapping reseed automatically on next start.)

---

## Route map

### Customer

| Method | Path | Returns |
|---|---|---|
| GET | `/` | full page with stylist cards |
| GET | `/stylists/{id}` | fragment — expanded card |
| GET | `/stylists/{id}/collapsed` | fragment — collapsed card |
| GET | `/book/services?stylist_id=X` | fragment — service picker |
| GET | `/book/widget?stylist_id=X&service_id=Y` | fragment — date + slot grid |
| GET | `/slots?stylist_id=X&service_id=Y&date=Z` | fragment — available windows |
| GET | `/book/form?stylist_id=X&service_id=Y&date=Z&start=W` | fragment — booking form |
| POST | `/book` | fragment — confirmation OR form-with-error (409) |

### Admin (cookie-protected)

| Method | Path | Returns |
|---|---|---|
| GET | `/admin` | full page — login OR appointments |
| POST | `/admin/login` | 303 to `/admin` |
| POST | `/admin/logout` | 303 to `/admin` |
| GET | `/admin/appointments?date=Z&stylist_id=X` | fragment — table |
| DELETE | `/admin/appointments/{id}` | empty 200 |
| GET | `/admin/blackouts` | fragment — list + add form |
| POST | `/admin/blackouts` | fragment — re-rendered list |
| DELETE | `/admin/blackouts/{id}` | empty 200 |

Three things worth noticing:

1. **No JSON anywhere.** Every response is HTML.
2. **HTTP verbs used as designed.** Cancel is `DELETE`, not `POST /cancel`.
   HTMX lets any element issue DELETE/PUT/PATCH.
3. **The customer flow is one URL.** The user stays at `/` for the entire
   booking experience. No client-side router, no URL changes, just swaps.

---

## Layout

```
htmlx/
├── main.py           # FastAPI routes
├── db.py             # SQLite + helpers, schema + seed data
├── slots.py          # window generation: hours, blackouts, overlap check
├── auth.py           # password + signed session cookie
├── templates/
│   ├── base.html             # shell with the HTMX <script> tag
│   ├── index.html            # customer page (stylist grid + #booking-area)
│   ├── admin.html            # staff page (filters + appointments + blackouts)
│   ├── admin_login.html
│   └── partials/
│       ├── stylist_card.html
│       ├── stylist_card_expanded.html
│       ├── service_picker.html
│       ├── booking_widget.html
│       ├── slots.html
│       ├── booking_form.html
│       ├── confirmation.html
│       ├── appointments.html
│       └── blackouts.html
├── static/style.css   # ~250 lines of hand-rolled CSS, no framework
├── requirements.txt
├── .env.example
└── salon.db           # created on first run, ignored by git
```

---

## When this style breaks down

To be honest about it: HTMX is great for CRUD-shaped apps where the server
already has all the data, and it scales further than people assume — but
it's not free. A few cases where you'd reach for something else:

- **Rich client-side interaction** with no server round-trip (drag-and-drop
  reordering, real-time canvas, complex form wizards that branch heavily on
  prior answers). You can do these with HTMX + a sprinkle of Alpine.js or
  vanilla JS, but if it's the whole product, an SPA is the right tool.
- **Offline-first.** HTMX assumes a network.
- **Latency-sensitive interactions** where even a 50ms round-trip is too
  much.

For a booking app like this? Wildly overkill to ship a SPA. The HTMX
version is genuinely shorter, simpler, and easier to debug.

---

## Non-goals

Single-salon, no real auth (just an admin password), no email/SMS/calendar
integration, no payments, no timezone handling beyond the server's local
time. The point was to learn HTMX, not to ship to a salon.
