"""LinkForge – ein eigener URL-Verkürzer (Flask + SQLite)."""
import io
import os
import re
import secrets
import sqlite3
from datetime import datetime, timezone
from functools import wraps
from urllib.parse import urlparse

import segno
from flask import Flask, Response, abort, g, redirect, render_template, request, url_for
from werkzeug.middleware.proxy_fix import ProxyFix

# ---------- Einstellungen ----------
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DB_PATH = os.environ.get("DATABASE_PATH", os.path.join(BASE_DIR, "linkforge.db"))
# Wenn gesetzt, sind "Neuer Link" und "Meine Links" passwortgeschützt (Benutzername: egal).
# Die Kurzlinks selbst bleiben immer öffentlich, sonst würden sie ja nicht funktionieren.
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

ALPHABET = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # ohne verwechselbare Zeichen
CODE_LENGTH = 6
ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,30}$")
RESERVED = {"links", "qr", "static", "admin", "api", "delete", "favicon.ico", "robots.txt"}
MAX_URL_LENGTH = 2048

app = Flask(__name__)
# Nötig, wenn die App hinter einem Hosting-Dienst läuft (damit https-Links stimmen)
app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)


# ---------- Datenbank ----------
def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close_db(_exc):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    con = sqlite3.connect(DB_PATH)
    con.execute(
        """CREATE TABLE IF NOT EXISTS links (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               code TEXT NOT NULL UNIQUE COLLATE NOCASE,
               url TEXT NOT NULL,
               clicks INTEGER NOT NULL DEFAULT 0,
               created_at TEXT NOT NULL
           )"""
    )
    con.commit()
    con.close()


init_db()


# ---------- Hilfsfunktionen ----------
def require_admin(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if ADMIN_PASSWORD:
            auth = request.authorization
            given = (auth.password or "") if auth else ""
            if not auth or not secrets.compare_digest(given.encode(), ADMIN_PASSWORD.encode()):
                return Response("Bitte einloggen.", 401, {"WWW-Authenticate": 'Basic realm="LinkForge"'})
        return view(*args, **kwargs)

    return wrapper


def short_url(code):
    return url_for("follow", code=code, _external=True)


def clean_url(raw):
    """Prüft die Ziel-URL. Gibt (url, fehlertext) zurück."""
    raw = raw.strip()
    if not raw:
        return None, "Bitte gib eine URL ein."
    if len(raw) > MAX_URL_LENGTH:
        return None, "Die URL ist zu lang (maximal %d Zeichen)." % MAX_URL_LENGTH
    if re.search(r"\s", raw):
        return None, "Die URL darf keine Leerzeichen enthalten."
    if "://" not in raw:
        raw = "https://" + raw
    parsed = urlparse(raw)
    try:
        parsed.port  # löst einen Fehler aus, wenn der Port ungültig ist
    except ValueError:
        return None, "Das ist keine gültige Web-Adresse (erlaubt: http und https)."
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return None, "Das ist keine gültige Web-Adresse (erlaubt: http und https)."
    if parsed.hostname.lower() == request.host.split(":")[0].lower():
        return None, "Links auf LinkForge selbst können nicht verkürzt werden."
    return raw, None


def insert_link(code, url):
    db = get_db()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        db.execute("INSERT INTO links (code, url, created_at) VALUES (?, ?, ?)", (code, url, now))
        db.commit()
        return True
    except sqlite3.IntegrityError:  # Kürzel gibt es schon
        return False


def create_link(url, alias):
    if alias:
        return alias if insert_link(alias, url) else None
    for _ in range(10):
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        if insert_link(code, url):
            return code
    raise RuntimeError("Kein freies Kürzel gefunden")


# ---------- Seiten ----------
@app.route("/", methods=["GET", "POST"])
@require_admin
def index():
    if request.method == "GET":
        return render_template("index.html", form={})

    form = {"url": request.form.get("url", ""), "alias": request.form.get("alias", "").strip()}
    url, error = clean_url(form["url"])
    alias = form["alias"]
    status = 400

    if not error and alias:
        if not ALIAS_RE.match(alias):
            error = "Der eigene Name darf nur Buchstaben, Zahlen, - und _ enthalten (3 bis 30 Zeichen)."
        elif alias.lower() in RESERVED:
            error = "Dieser Name ist reserviert. Bitte wähle einen anderen."

    if not error:
        code = create_link(url, alias)
        if code is None:
            error, status = "Dieser Name ist leider schon vergeben.", 409
        else:
            return render_template("index.html", form={}, code=code, short=short_url(code), target=url)

    return render_template("index.html", form=form, error=error), status


@app.route("/<code>")
def follow(code):
    db = get_db()
    row = db.execute("SELECT code, url FROM links WHERE code = ?", (code,)).fetchone()
    if row is None:
        abort(404)
    db.execute("UPDATE links SET clicks = clicks + 1 WHERE code = ?", (code,))
    db.commit()
    # 302 statt 301: so fragt der Browser jedes Mal neu an und jeder Klick wird gezählt
    return redirect(row["url"], code=302)


@app.route("/qr/<code>.<fmt>")
def qr(code, fmt):
    if fmt not in ("svg", "png"):
        abort(404)
    row = get_db().execute("SELECT code FROM links WHERE code = ?", (code,)).fetchone()
    if row is None:
        abort(404)
    buf = io.BytesIO()
    qrcode = segno.make(short_url(row["code"]), error="m")
    if fmt == "svg":
        qrcode.save(buf, kind="svg", scale=8, border=2, xmldecl=False)
        mimetype = "image/svg+xml"
    else:
        qrcode.save(buf, kind="png", scale=10, border=2)
        mimetype = "image/png"
    headers = {}
    if request.args.get("download"):
        headers["Content-Disposition"] = 'attachment; filename="qr-%s.%s"' % (row["code"], fmt)
    return Response(buf.getvalue(), mimetype=mimetype, headers=headers)


@app.route("/links")
@require_admin
def links():
    rows = get_db().execute("SELECT * FROM links ORDER BY id DESC").fetchall()
    items = [dict(r, short=short_url(r["code"]), date=r["created_at"][:10]) for r in rows]
    total_clicks = sum(r["clicks"] for r in rows)
    return render_template("links.html", items=items, total_clicks=total_clicks)


@app.route("/links/<code>/delete", methods=["POST"])
@require_admin
def delete(code):
    db = get_db()
    db.execute("DELETE FROM links WHERE code = ?", (code,))
    db.commit()
    return redirect(url_for("links"))


@app.errorhandler(404)
def not_found(_e):
    return render_template("404.html"), 404


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
