# Smart Home Energy Monitoring & Cost Analysis System

MCA Mini Project (2026-27) - DYPIMED
Team: Gulshan Bhagwan Kumbhar (26236), Sachin Somnath Londhe (26241), Nikita Prakash Bhosale (26209)
Guide: Mr Harshal Morkhade

A web application that records monthly electricity consumption (from meter readings or
directly from the bill), estimates the bill with a configurable slab tariff, compares months,
draws charts, raises rule-based high-usage alerts and gives energy-saving suggestions.

**Stack:** Python 3 + Flask | SQLite | HTML, CSS, Bootstrap 5, JavaScript | Chart.js

## Login & accounts
The first page is a **Sign in / Create account** screen with a drag-to-explore bill dial. Every other page needs a login.
- Click **Create account** (name, username, password with a letter and a number, 8+ characters) - you are signed in straight away.
- Each account has its **own private records and tariff**; nobody can open another user's data.
- Passwords are stored only as salted PBKDF2 hashes. 5 wrong passwords lock that account for 5 minutes.
- Every form carries a CSRF token; sign-out is a POST; login redirects (`?next=`) only go to pages on this site.
- "Keep me signed in" lasts 30 days. The session key is created automatically in `instance/secret.key`
  (set the `SECRET_KEY` environment variable to override it).
- Upgrading from the no-login version: your existing `instance/energy.db` is kept and its records and tariff are
  attached to the **first account you create**.
- There is no email "forgot password" (out of scope for a local project). To reset one, delete `instance/energy.db`
  or ask for a small admin script.

## Run it (Windows 10/11)

1. Install Python 3.10+ (tick "Add Python to PATH").
2. Double-click `run.bat`  (or in a terminal:)
   ```
   python -m venv venv
   venv\Scripts\activate
   pip install -r requirements.txt
   python app.py
   ```
3. Open http://127.0.0.1:5000
4. Click **Load sample data** on the dashboard to see all features immediately.

The first run creates `instance/energy.db` automatically. Bootstrap and Chart.js load from a CDN,
so the browser needs internet access for styling and charts (the server itself works offline).

## Run the tests
```
python -m unittest discover -s tests -v
```
50 tests cover slab maths, validation, alert rules, every web route, a link crawler that proves every page, button and form is connected, and the whole login system (access control, lockout, data isolation, CSRF, open-redirect protection, upgrade of old data). The suite takes ~20 s because password hashing is deliberately slow.

## Project structure
```
app.py            Flask routes (controller)
database.py       SQLite schema + queries (every row belongs to a user)
auth.py           Login helpers: password rules, safe redirects, CSRF token
validation.py     Module 2  - unit calculation (Unit Delta) and input validation
tariff.py         Module 3  - slab-based bill estimation
analysis.py       Module 4  - monthly comparison, alert rules, saving suggestions
templates/        Jinja2 pages (Bootstrap)
static/           style.css, charts.js (Chart.js)
tests/            unit + integration tests
```

## Mapping to the synopsis modules
| Synopsis module | Where it lives |
|---|---|
| 1. Electricity Data Input | `/add`, `/edit/<id>` (templates/add.html), `database.py` |
| 2. Unit Calculation | `validation.calculate_units()` - Unit Delta = current - previous |
| 3. Bill Estimation | `tariff.estimate_bill()`, `/tariff` page, `/calculator` page |
| 4. Analysis & Reports | `analysis.py`, `/`, `/reports`, `/records`, `/api/chart-data` |

## Database design
```
users(id PK, username UNIQUE nocase, name, password_hash, created_at, failed_attempts, locked_until)
records(id PK, user_id FK, month 'YYYY-MM', entry_mode METER|DIRECT, prev_reading, curr_reading,
        units >= 0, notes, created_at, UNIQUE(user_id, month))
tariff_slabs(id PK, user_id FK, slab_order, lower_unit, upper_unit NULL=no limit, rate)
settings(user_id FK, key, value, PK(user_id,key))   -- fixed_charge, duty_percent, threshold_percent
```
Bills are **not stored**; they are computed from `units` using the current tariff each time,
so changing the tariff instantly re-estimates every month.

## Bill formula
```
energy  = sum over slabs of (units falling in slab x slab rate)
bill    = energy + fixed_charge + (energy + fixed_charge) x duty% / 100
```
Worked example (sample tariff, 250 units): 100 x 4.71 + 150 x 10.29 = 2014.50;
+ 128 fixed = 2142.50; + 16% duty = 342.80; total = **Rs 2,485.30**.

**The default slab rates, fixed charge and duty are sample values.** Open the *Tariff* page and enter
the figures printed on your own bill for accurate estimates.

## Alert rules (rule-based, no ML - as per scope)
| Status | Condition |
|---|---|
| HIGH | units > average of previous 3 months by more than the threshold (default 25%); needs >= 2 earlier months |
| RISING | units up more than the threshold vs last month (and not HIGH) |
| DROP | units down more than the threshold vs last month |
| NORMAL | otherwise |

Suggestions are chosen by rules too: status, three-month upward trend, how close you are to the
next (costlier) slab, and absolute usage level.

## Validation implemented
- Month must be a valid `YYYY-MM`; one record per month
- Readings must be numeric and non-negative; current reading cannot be below previous
- Units capped at 100,000 to catch typing mistakes
- Tariff slabs must have increasing upper limits and non-negative rates

## Out of scope (per synopsis)
Smart-meter/IoT integration, bill payment, official bill generation, utility-system integration, ML prediction.

## Sample test cases for the report
| # | Input | Expected |
|---|---|---|
| 1 | Prev 1000, Curr 1180 | Units = 180 |
| 2 | Prev 1000, Curr 900 | Error: current reading cannot be less than previous |
| 3 | 250 units, sample tariff | Rs 2,485.30 |
| 4 | Same month twice | Error: record already exists |
| 5 | Usage 100,100,100,200 (threshold 25%) | Last month flagged HIGH |
| 6 | Change tariff then open Records | All bills recalculated |
| 7 | Compare Jan vs Feb | Difference in units, bill and % shown with chart |
| 8 | Open /records while logged out | Redirected to Sign in, then back to /records after login |
| 9 | Wrong password 5 times | Account locked for 5 minutes |
| 10 | Register password `abcdefgh` | Error: needs a letter and a number |
| 11 | Two users add the same month | Both succeed; neither sees the other's data |

## How all the pages connect
```
Sign in / Create account --> Dashboard   (every other page redirects here until you sign in)
Navbar: Hi, <name> + Log out (any page)
Add Reading --save--> Dashboard (bill, alert, charts, tips)
Dashboard --alert--> Edit entry / Records      Dashboard --button--> Compare with last month (Reports)
Dashboard --link--> Tariff, Bill Calculator, Full reports
Records --row--> Compare (vs previous month) | Edit | Delete      Records --> Export CSV
Tariff --save--> every bill, alert tip and chart recalculates (bills are never stored)
Calculator --> "use my latest month" / Tariff
```
