# plakkoLEDx

Zentrale Verwaltung und Steuerung von WLED-LED-Controllern im lokalen Netzwerk.

plakkoLEDx findet WLED-Geräte automatisch per mDNS, verwaltet sie in einer
SQLite-Datenbank und steuert sie über die WLED JSON-API: Ein/Aus, Helligkeit,
Effekte und Paletten – einzeln oder in Gruppen. Über das 3D-Raummodell
("Szene") lassen sich Lichter im Raum platzieren und live steuern.

## Projektstruktur

| Verzeichnis  | Inhalt                                                        |
|--------------|---------------------------------------------------------------|
| `backend/`   | FastAPI-Server: REST-API, Web-UI, Discovery, SQLite-Datenbank |
| `frontend/`  | Build-Werkzeuge: Tailwind CSS + TypeScript/Three.js für die Web-UI |
| `simulator/` | Virtuelles WLED-Gerät zum Testen ohne Hardware                |

## Schnellstart

Voraussetzung: Python 3.11+ (optional Docker).

```bash
# Virtual Environment im Projektroot erstellen
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/Mac

# Abhängigkeiten installieren und Backend starten
pip install -r backend/requirements.txt
cd backend
python main.py
```

Die Anwendung ist dann unter http://localhost:8000 erreichbar,
die API-Dokumentation unter http://localhost:8000/api/docs.

Alternativ mit Docker (Host-Netzwerk für mDNS-Discovery):

```bash
docker compose --profile dev up --build
```

## Dokumentation

Alle Details zum Backend – API-Endpunkte, Konfiguration, Tests,
Docker-Betrieb und Problembehandlung – stehen im
[Backend-README](backend/README.md).

## Lizenz

MIT
