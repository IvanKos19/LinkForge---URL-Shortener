# LinkForge – URL Shortener

Eine eigene Alternative zu Bitly, gebaut mit Python, Flask und SQLite.

## Funktionen
- Lange URLs verkürzen
- Eigene Kurznamen festlegen (z. B. `/mein-portfolio`)
- Klicks pro Link zählen
- QR-Codes als PNG oder SVG herunterladen
- Übersicht aller Links mit Löschfunktion

## Lokal starten

```bash
python -m venv venv
# Windows:  venv\Scripts\activate
# Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Dann im Browser `http://127.0.0.1:5000` öffnen.

## Einstellungen (Umgebungsvariablen)

| Name | Bedeutung |
|------|-----------|
| `ADMIN_PASSWORD` | Schützt "Neuer Link" und "Meine Links" per Passwort. Kurzlinks bleiben öffentlich. |
| `DATABASE_PATH` | Speicherort der SQLite-Datei (Standard: `linkforge.db` im Projektordner) |

## Veröffentlichen
GitHub Pages kann kein Python ausführen. Nutze einen Hosting-Dienst für Python-Apps (z. B. PythonAnywhere oder Render). Startbefehl bei Diensten mit gunicorn: `gunicorn app:app`.

## Hinweise
- Setze bei öffentlichem Betrieb unbedingt `ADMIN_PASSWORD`, sonst kann jeder Links erstellen und löschen.
- Auf Diensten mit flüchtigem Speicher (z. B. kostenlose Render-Instanzen) gehen SQLite-Daten bei einem Neustart verloren.
