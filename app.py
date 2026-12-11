"""Smart Home Energy Monitoring & Cost Analysis System  -  Flask application."""
import csv
import io
import math
import os
import random
import secrets
import sqlite3
from datetime import date, datetime, timedelta

from flask import (Flask, Response, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import analysis
import auth
import database as db                                                   
import tariff
import validation


def create_app(db_path=None):
    app = Flask(__name__)
    app.config["DB_PATH"] = db_path or db.DEFAULT_DB
    app.config["CSRF_ENABLED"] = True
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      PERMANENT_SESSION_LIFETIME=timedelta(days=30))

    def load_secret_key():
        """SECRET_KEY env var, else a random key kept in instance/secret.key (sessions survive restarts)."""
        env = os.environ.get("SECRET_KEY")
        if env:
            return env
        path = os.path.join(os.path.dirname(app.config["DB_PATH"]), "secret.key")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            with open(path, "w") as fh:
                fh.write(secrets.token_hex(32))
        with open(path) as fh:
            return fh.read().strip()

    app.config["SECRET_KEY"] = load_secret_key()

    # ------------------------------------------------------------------ db
    def get_db():
        if "db" not in g:
            g.db = db.connect(app.config["DB_PATH"])
            db.init_db(g.db)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    def uid():
        return g.user["id"]

    # ------------------------------------------------------------- helpers
    def billed_records(conn):
        """All records (oldest first) with bill + analysis, using the CURRENT tariff."""
        slabs = db.get_slabs(conn, uid())
        st = db.get_settings(conn, uid())
        recs = db.all_records(conn, uid())
        for r in recs:
            b = tariff.estimate_bill(r["units"], slabs, st["fixed_charge"], st["duty_percent"])
            r["bill"] = b["total"]
            r["bill_detail"] = b
        enriched = analysis.analyse(recs, st["threshold_percent"])
        for r in enriched:
            r["alert"] = analysis.alert_message(r, st["threshold_percent"])
        return enriched, slabs, st

    def month_label(m):
        y, mo = m.split("-")
        names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        return f"{names[int(mo) - 1]} {y}"

    app.jinja_env.filters["month_label"] = month_label
    app.jinja_env.filters["money"] = lambda v: f"{v:,.2f}"
    app.jinja_env.filters["num"] = lambda v: f"{v:,.2f}".rstrip("0").rstrip(".")

    def next_month(m):
        y, mo = map(int, m.split("-"))
        mo += 1
        if mo > 12:
            y, mo = y + 1, 1
        return f"{y:04d}-{mo:02d}"

    # -------------------------------------------------------------- routes
    @app.route("/")
    def dashboard():
        conn = get_db()
        recs, slabs, st = billed_records(conn)
        latest = recs[-1] if recs else None
        stats = None
        if recs:
            peak = max(recs, key=lambda r: r["units"])
            stats = {
                "months": len(recs),
                "avg_units": sum(r["units"] for r in recs) / len(recs),
                "total_bill": sum(r["bill"] for r in recs),
                "peak_month": peak["month"],
                "peak_units": peak["units"],
            }
        hint = tariff.next_slab_info(latest["units"], slabs) if latest else None
        tips = analysis.suggestions(latest, recs, hint, st["threshold_percent"])
        alerts = [r for r in recs if r["alert"]][-3:][::-1]
        prev = recs[-2] if len(recs) > 1 else None
        gauge = None
        if latest:
            top = max(latest["units"], stats["peak_units"], latest["avg_prev"] or 0) * 1.15 or 1
            gauge = {"fill": round(latest["units"] / top * 100, 1)}
            if latest["avg_prev"]:
                r = latest["avg_prev"] / top
                ang = math.pi * (1 - r)
                pt = lambda rad: (round(100 + rad * math.cos(ang), 1), round(100 - rad * math.sin(ang), 1))
                (gauge["x1"], gauge["y1"]), (gauge["x2"], gauge["y2"]) = pt(68), pt(92)
        return render_template("dashboard.html", latest=latest, prev=prev, stats=stats,
                               tips=tips[:6], alerts=alerts, st=st, gauge=gauge)

    @app.route("/add", methods=["GET", "POST"])
    @app.route("/edit/<int:rec_id>", methods=["GET", "POST"])
    def add_edit(rec_id=None):
        conn = get_db()
        existing = db.get_record(conn, uid(), rec_id) if rec_id else None
        if rec_id and not existing:
            flash("Record not found.", "danger")
            return redirect(url_for("records"))

        if request.method == "POST":
            try:
                data = validation.validate_entry(request.form)
                if db.month_exists(conn, uid(), data["month"], exclude_id=rec_id):
                    raise ValueError(f"A record for {month_label(data['month'])} already exists. "
                                     "Edit it from the Records page.")
                if rec_id:
                    db.update_record(conn, uid(), rec_id, data["month"], data["mode"], data["prev"],
                                     data["curr"], data["units"], data["notes"])
                    flash("Record updated.", "success")
                else:
                    db.insert_record(conn, uid(), data["month"], data["mode"], data["prev"],
                                     data["curr"], data["units"], data["notes"])
                    flash(f"Saved {month_label(data['month'])}: {data['units']:g} units.", "success")
                    return redirect(url_for("dashboard"))
                return redirect(url_for("records"))
            except ValueError as e:
                flash(str(e), "danger")
            form = request.form
        else:
            if existing:
                form = {"month": existing["month"], "entry_mode": existing["entry_mode"],
                        "prev_reading": existing["prev_reading"] or "",
                        "curr_reading": existing["curr_reading"] or "",
                        "units": existing["units"], "notes": existing["notes"]}
            else:
                last = db.latest_record(conn, uid())
                form = {"month": next_month(last["month"]) if last else date.today().strftime("%Y-%m"),
                        "entry_mode": "METER",
                        "prev_reading": last["curr_reading"] if last and last["curr_reading"] is not None else "",
                        "curr_reading": "", "units": "", "notes": ""}
        return render_template("add.html", form=form, editing=bool(rec_id), rec_id=rec_id)

    @app.route("/records")
    def records():
        conn = get_db()
        recs, _, st = billed_records(conn)
        return render_template("records.html", records=list(reversed(recs)), st=st)

    @app.route("/delete/<int:rec_id>", methods=["POST"])
    def delete(rec_id):
        conn = get_db()
        db.delete_record(conn, uid(), rec_id)
        flash("Record deleted.", "info")
        return redirect(url_for("records"))

    @app.route("/tariff", methods=["GET", "POST"])
    def tariff_page():
        conn = get_db()
        if request.method == "POST":
            if request.form.get("action") == "reset":
                db.save_slabs(conn, uid(), db.DEFAULT_SLABS)
                db.save_settings(conn, uid(), **db.DEFAULT_SETTINGS)
                flash("Tariff reset to sample defaults.", "info")
                return redirect(url_for("tariff_page"))
            slabs, err = tariff.validate_slabs(request.form.getlist("upper"), request.form.getlist("rate"))
            try:
                fixed = float(request.form.get("fixed_charge", 0))
                duty = float(request.form.get("duty_percent", 0))
                thr = float(request.form.get("threshold_percent", 25))
                if min(fixed, duty) < 0 or duty > 100:
                    raise ValueError
                if not 1 <= thr <= 500:
                    raise ValueError
            except ValueError:
                err = err or ("Fixed charge, duty % and alert threshold must be valid numbers "
                              "(duty 0-100, threshold 1-500).")
            if err:
                flash(err, "danger")
            else:
                db.save_slabs(conn, uid(), slabs)
                db.save_settings(conn, uid(), fixed_charge=fixed, duty_percent=duty, threshold_percent=thr)
                flash("Tariff saved. All bills have been re-estimated.", "success")
                return redirect(url_for("tariff_page"))
        slabs = db.get_slabs(conn, uid())
        st = db.get_settings(conn, uid())
        preview = tariff.estimate_bill(250, slabs, st["fixed_charge"], st["duty_percent"])
        return render_template("tariff.html", slabs=slabs, st=st, preview=preview)

    @app.route("/calculator")
    def calculator():
        """Quick what-if bill estimate without saving anything."""
        conn = get_db()
        st = db.get_settings(conn, uid())
        units = request.args.get("units", "")
        result = None
        if units != "":
            try:
                u = validation._num(units, "Units")
                result = tariff.estimate_bill(u, db.get_slabs(conn, uid()), st["fixed_charge"], st["duty_percent"])
            except ValueError as e:
                flash(str(e), "danger")
        last = db.latest_record(conn, uid())
        return render_template("calculator.html", units=units, result=result,
                               last_units=last["units"] if last else None)

    @app.route("/reports")
    def reports():
        conn = get_db()
        recs, _, _ = billed_records(conn)
        a, b = request.args.get("a"), request.args.get("b")
        comparison = None
        ra = next((r for r in recs if r["month"] == a), None)
        rb = next((r for r in recs if r["month"] == b), None)
        if ra and rb and ra["month"] != rb["month"]:
            if ra["month"] > rb["month"]:
                ra, rb = rb, ra
            comparison = {"a": ra, "b": rb, **analysis.compare_months(ra, rb)}
        elif a or b:
            flash("Select two different months that have records.", "warning")
        return render_template("reports.html", records=recs, comparison=comparison, a=a, b=b)

    # ----------------------------------------------------------------- API
    @app.route("/api/chart-data")
    def chart_data():
        conn = get_db()
        recs, _, _ = billed_records(conn)
        latest = recs[-1] if recs else None
        return jsonify({
            "labels": [month_label(r["month"]) for r in recs],
            "units": [r["units"] for r in recs],
            "bills": [r["bill"] for r in recs],
            "status": [r["status"] for r in recs],
            "latest_slabs": ([{"label": s["label"], "units": s["units"], "amount": s["amount"]}
                              for s in latest["bill_detail"]["slabs"] if s["units"] > 0]
                             if latest else []),
        })

    @app.route("/api/prev-reading")
    def prev_reading():
        """Previous month's closing reading, used to pre-fill the Add form."""
        conn = get_db()
        month = request.args.get("month", "")
        if not validation.MONTH_RE.match(month):
            return jsonify({"prev_reading": None})
        r = db.latest_record(conn, uid(), before_month=month)
        return jsonify({"prev_reading": r["curr_reading"] if r else None})

    @app.route("/export.csv")
    def export_csv():
        conn = get_db()
        recs, _, _ = billed_records(conn)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["Month", "Entry mode", "Previous reading", "Current reading", "Units",
                    "Estimated bill (Rs)", "Change vs last month (%)", "Status"])
        for r in recs:
            w.writerow([r["month"], r["entry_mode"], r["prev_reading"], r["curr_reading"],
                        r["units"], r["bill"], r["change_pct"], r["status"]])
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=energy_records.csv"})

    @app.route("/seed", methods=["POST"])
    def seed():
        """Load 12 months of sample data (only if no records exist yet)."""
        conn = get_db()
        if db.all_records(conn, uid()):
            flash("Sample data can only be loaded into an empty database.", "warning")
            return redirect(url_for("records"))
        rnd = random.Random(7)
        today = date.today()
        y, m = today.year, today.month
        months = []
        for _ in range(12):
            m -= 1
            if m == 0:
                y, m = y - 1, 12
            months.append((y, m))
        months.reverse()
        base = [185, 170, 210, 260, 340, 385, 360, 300, 240, 190, 175, 195]
        reading = 12000.0
        for i, (yy, mm) in enumerate(months):
            units = base[mm - 1] + rnd.randint(-12, 12)
            if i == len(months) - 1:
                recent = [r["units"] for r in db.all_records(conn, uid())[-3:]]
                units = int(sum(recent) / len(recent) * 1.5)   # latest month deliberately unusually high
            db.insert_record(conn, uid(), f"{yy:04d}-{mm:02d}", "METER", reading, reading + units, units, "sample")
            reading += units
        flash("Loaded 12 months of sample data.", "success")
        return redirect(url_for("dashboard"))

    # ---------------------------------------------------------- authentication
    PUBLIC = {"login", "register", "static"}

    @app.context_processor
    def inject_auth():
        return {"csrf_token": auth.csrf_token, "current_user": g.get("user")}

    @app.before_request
    def gate():
        # 1) CSRF check on every POST (including login/register)
        if request.method == "POST" and app.config["CSRF_ENABLED"]:
            sent = request.form.get("_csrf", "")
            if not sent or not secrets.compare_digest(sent, session.get("_csrf", "")):
                flash("Your session expired. Please try again.", "warning")
                return redirect(url_for("login"))
        # 2) who is the user?
        g.user = None
        if session.get("uid"):
            g.user = db.get_user(get_db(), session["uid"])
            if g.user is None:
                session.clear()
        # 3) everything except the login/register pages needs a signed-in user
        if request.endpoint in PUBLIC or request.endpoint is None or g.user:
            return None
        if request.path.startswith("/api/"):
            return jsonify({"error": "login required"}), 401
        nxt = request.path + ("?" + request.query_string.decode() if request.query_string else "")
        return redirect(url_for("login", next=nxt))

    def sign_in(user, remember):
        session.clear()                       # new session id/CSRF token on every login
        session["uid"] = user["id"]
        session.permanent = bool(remember)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user:
            return redirect(url_for("dashboard"))
        nxt = auth.safe_next(request.values.get("next"))
        form = {"username": ""}
        if request.method == "POST":
            conn = get_db()
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            form["username"] = username
            user = db.get_user_by_username(conn, username)
            locked = user and user["locked_until"] and user["locked_until"] > datetime.now().isoformat(timespec="seconds")
            if locked:
                mins = max(1, int((datetime.fromisoformat(user["locked_until"]) - datetime.now()).total_seconds() // 60) + 1)
                flash(f"Too many wrong attempts. Try again in about {mins} minute{'s' if mins != 1 else ''}.", "danger")
            elif user and check_password_hash(user["password_hash"], password):
                db.reset_failures(conn, user["id"])
                sign_in(user, request.form.get("remember"))
                flash(f"Welcome back, {user['name'].split()[0]}!", "success")
                return redirect(nxt or url_for("dashboard"))
            else:
                if user:
                    if db.record_failed_login(conn, user["id"]):
                        flash(f"Too many wrong attempts. This account is locked for {db.LOCK_MINUTES} minutes.", "danger")
                        return render_template("auth.html", mode="login", form=form, next=nxt), 429
                else:
                    check_password_hash(generate_password_hash("x", method="pbkdf2:sha256"), password)  # equalise timing
                flash("Incorrect username or password.", "danger")
        return render_template("auth.html", mode="login", form=form, next=nxt)

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user:
            return redirect(url_for("dashboard"))
        form = {"name": "", "username": ""}
        if request.method == "POST":
            conn = get_db()
            name = " ".join(request.form.get("name", "").split())
            username = request.form.get("username", "").strip()
            pw, confirm = request.form.get("password", ""), request.form.get("confirm", "")
            form.update(name=name, username=username)
            err = auth.validate_registration(name, username, pw, confirm)
            if not err and db.get_user_by_username(conn, username):
                err = "That username is already taken. Please choose another."
            if err:
                flash(err, "danger")
            else:
                try:
                    new_id = db.create_user(conn, username, name, generate_password_hash(pw, method="pbkdf2:sha256"))
                except sqlite3.IntegrityError:
                    flash("That username is already taken. Please choose another.", "danger")
                    return render_template("auth.html", mode="register", form=form, next=None)
                adopted = db.claim_legacy(conn, new_id) if db.user_count(conn) == 1 else 0
                sign_in(db.get_user(conn, new_id), False)
                flash(f"Account created. Welcome, {name.split()[0]}!" +
                      (f" Your {adopted} earlier records were attached to this account." if adopted else ""), "success")
                return redirect(url_for("dashboard"))
        return render_template("auth.html", mode="register", form=form, next=None)

    @app.route("/logout", methods=["POST"])
    def logout():
        session.clear()
        flash("You have been signed out.", "info")
        return redirect(url_for("login"))

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True,port = 5000)




#usename:admin_123 
#pass:Admin@123