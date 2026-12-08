# plakkoLEDx Backend

WLED Server Backend für die zentrale Verwaltung und Steuerung von WLED-Geräten.

## Übersicht

Dieses Backend bietet:
- **Geräteverwaltung**: CRUD-Operationen für WLED-Geräte
- **Gruppenverwaltung**: gemeinsame Steuerung mehrerer Geräte
- **Automatische Entdeckung**: mDNS-basierte Geräteerkennung
- **REST API**: Vollständige API für alle Funktionen
- **Web-UI**: Einfache HTML-Oberfläche für die Verwaltung
- **Zustandssteuerung**: Steuerung von Helligkeit, Farbe, Effekten, etc.

## Projektstruktur

```
backend/
├── main.py                  # FastAPI Anwendung
├── config.py                # Konfiguration
├── database.py              # Datenbank-Verbindung
├── models/
│   ├── __init__.py
│   ├── db_models.py         # SQLAlchemy Modelle
│   └── schemas.py           # Pydantic Schemas
├── services/
│   ├── __init__.py
│   ├── device_service.py    # Geräte-Service
│   ├── group_service.py     # Gruppen-Service
│   └── discovery_service.py # Discovery-Service
├── adapters/
│   ├── __init__.py
│   ├── wled_adapter.py      # WLED-Kommunikation
│   └── discovery_adapter.py # mDNS-Entdeckung
├── api/
│   └── v1/
│       ├── __init__.py
│       ├── router.py        # API-Router
│       └── endpoints/
│           ├── __init__.py
│           ├── devices.py   # Geräte-Endpoints
│           ├── groups.py    # Gruppen-Endpoints
│           └── discovery.py # Discovery-Endpoints
├── templates/               # Jinja2-Templates
│   ├── base.html
│   ├── index.html
│   ├── devices/
│   │   ├── list.html
│   │   ├── new.html
│   │   ├── detail.html
│   │   ├── edit.html
│   │   └── _table.html
│   └── groups/
│       ├── list.html
│       ├── new.html
│       ├── detail.html
│       ├── edit.html
│       └── _cards.html
├── static/
│   ├── css/
│   │   └── style.css
│   └── js/
│       └── app.js
├── tests/
│   ├── __init__.py
│   ├── conftest.py
│   ├── test_device_service.py
│   ├── test_group_service.py
│   └── test_api.py
├── requirements.txt
├── pyproject.toml
├── Dockerfile
└── README.md
```

## Schnellstart

### 1. Entwicklungsumgebung einrichten

```bash
# Python 3.11 wird vorausgesetzt

# Virtual Environment im Projektroot erstellen
python -m venv .venv

# Aktivieren (Windows)
.venv\Scripts\activate

# Aktivieren (Linux/Mac)
source .venv/bin/activate

# Abhängigkeiten installieren
pip install -r requirements.txt

# Umgebungsvariablen (optional)
cp .env.example .env
# .env anpassen

# Anwendung starten
python main.py
```

Die Anwendung ist dann unter `http://localhost:8000` erreichbar.

### 2. Mit Docker

```bash
# Docker Container bauen und starten
docker-compose up --build
```

Das Backend ist dann unter `http://localhost:8000` erreichbar.

## API-Dokumentation

Die API-Dokumentation ist automatisch verfügbar:
- **Swagger UI**: `http://localhost:8000/api/docs`
- **ReDoc**: `http://localhost:8000/api/redoc`

## Web-UI

Die Web-UI bietet eine einfache Oberflächen für:
- Geräteliste mit Suche und Filtern
- Geräte-Details
- Gruppenverwaltung
- Einfache Steuerungsfunktionen

- **Dashboard**: `http://localhost:8000/`
- **Geräte**: `http://localhost:8000/devices`
- **Gruppen**: `http://localhost:8000/groups`

## Wichtige Endpunkte

### Geräte
- `GET /api/v1/devices/` - Alle Geräte auflisten
- `POST /api/v1/devices/` - Neues Gerät erstellen
- `GET /api/v1/devices/{id}` - Gerätedetails
- `PUT /api/v1/devices/{id}` - Gerät aktualisieren
- `DELETE /api/v1/devices/{id}` - Gerät löschen
- `POST /api/v1/devices/{id}/toggle` - Gerät umschalten
- `POST /api/v1/devices/{id}/state` - Gerätestatus setzen

### Gruppen
- `GET /api/v1/groups/` - Alle Gruppen auflisten
- `POST /api/v1/groups/` - Neue Gruppe erstellen
- `GET /api/v1/groups/{id}` - Gruppendetails
- `PUT /api/v1/groups/{id}` - Gruppe aktualisieren
- `DELETE /api/v1/groups/{id}` - Gruppe löschen
- `POST /api/v1/groups/{id}/devices/{device_id}` - Gerät zu Gruppe hinzufügen
- `DELETE /api/v1/groups/{id}/devices/{device_id}` - Gerät aus Gruppe entfernen
- `POST /api/v1/groups/{id}/on` - Alle Geräte in Gruppe einschalten
- `POST /api/v1/groups/{id}/off` - Alle Geräte in Gruppe ausschalten
- `POST /api/v1/groups/{id}/toggle` - Alle Geräte in Gruppe umschalten

### Discovery
- `POST /api/v1/discovery/scan` - Manuell nach Geräten suchen
- `POST /api/v1/discovery/rescan` - Vollständiger Rescan
- `GET /api/v1/discovery/devices` - Entdeckte Geräte
- `GET /api/v1/discovery/stats` - Discovery-Statistiken
- `GET /api/v1/discovery/status` - Discovery-Status

### Gesundheit
- `GET /health` - Gesundheitscheck
- `GET /api/health` - API-Gesundheitscheck

## Technologien

- **Backend**: FastAPI + Uvicorn
- **Datenbank**: SQLite + SQLAlchemy 2.0
- **WLED-Kommunikation**: python-wled
- **Discovery**: python-zeroconf (mDNS)
- **Frontend**: Jinja2 + HTMX + Tailwind CSS
- **Testing**: pytest + pytest-asyncio + httpx
- **Linting**: Ruff + mypy

## Konfiguration

Die Konfiguration erfolgt über Umgebungsvariablen oder die `.env`-Datei:

```bash
# Server
HOST=0.0.0.0
PORT=8000
DEBUG=true

# Datenbank
DATABASE_URL=sqlite+aiosqlite:///./data/plakkoledx.db

# Discovery
DISCOVERY_SCAN_INTERVAL=60
DISCOVERY_TIMEOUT=5

# WLED
WLED_TIMEOUT=10
WLED_MAX_RETRIES=3

# CORS
CORS_ORIGINS=http://localhost:8000,http://127.0.0.1:8000
```

## Entwicklung

### Tests ausführen

```bash
# Unit Tests
pytest tests/ -v

# Nur bestimmte Tests
pytest tests/test_device_service.py -v

# Mit Coverage
pytest tests/ --cov=backend --cov-report=html
```

### Linting

```bash
# Ruff (schnell)
ruff check backend/

# Ruff (automatische Korrektur)
ruff check --fix backend/

# mypy (Typprüfung)
mypy backend/
```

## Docker

### Image bauen

```bash
docker build -t plakkoledx-backend -f backend/Dockerfile .
```

### Container starten

```bash
docker run -d \
  --name plakkoledx-backend \
  -p 8000:8000 \
  -v $(pwd)/backend/data:/app/data \
  --network=host \
  plakkoledx-backend
```

**Wichtig**: `--network=host` ist für mDNS-Discovery erforderlich!

### Docker Compose

```bash
# Starten
docker-compose up -d

# Stoppen
docker-compose down

# Logs anzeigen
docker-compose logs -f
```

## Problembehandlung

### mDNS funktioniert nicht in Docker

Stellen Sie sicher, dass der Container mit `--network=host` läuft:

```yaml
# docker-compose.yml
services:
  backend:
    network_mode: host
```

### Geräte werden nicht entdeckt

1. Verifizieren Sie, dass die WLED-Geräte eingeschaltet sind
2. Überprüfen Sie, ob mDNS auf dem Gerät aktiviert ist (standardmäßig aktiviert)
3. Testen Sie mit `avahi-browse -all` (Linux) oder `dns-sd -B _wled._tcp` (macOS)
4. Alternativ: Geräte manuell hinzufügen

### Verbindung zu WLED-Geräten fehlgeschlagen

1. Verifizieren Sie die IP-Adresse
2. Überprüfen Sie, ob der Port korrekt ist (standardmäßig 80)
3. Testen Sie die Verbindung mit `curl http://<IP-ADRESSE>/json`
4. Stellen Sie sicher, dass keine Firewall die Verbindung blockiert

## Lizenz

MIT License

## Autoren

- Oli

## Version

0.1.0
