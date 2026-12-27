# BSB seriell für Home Assistant 

## Installation über HACS
1. HACS öffnen -> Menü oben rechts -> "Benutzerdefinierte Repositories".
2. `https://github.com/micha3l41/bsb_serial` eintragen, Typ "Integration".
3. "BSB seriell (Brötje)" suchen, herunterladen und Home Assistant neu starten.
4. Einstellungen -> Geräte & Dienste -> Integration hinzufügen -> "BSB seriell".
   Port möglichst als /dev/serial/by-id/... angeben (bei USB-Adaptern stabil).

Wer die Integration schon von Hand kopiert hat, lädt sie einfach über HACS herunter. Die
Einrichtung bleibt erhalten.

Optional für das Protokoll in `/config/configuration.yaml`:

    logger:
      logs:
        custom_components.bsb_serial: info   # debug zeigt zusätzlich alle Rohbytes

Ein Beispiel-Dashboard liegt in `examples/dashboard.yaml`.

## Steuern (ab 0.4.0)
- Thermostat je Heizkreis: Komfortsollwert (710/1010), Betriebsart (700/1000).
  Aus = Schutzbetrieb, Auto = Zeitprogramm, Heizen = Komfort oder Eco (= Reduziert).
- Trinkwasser: Nennsollwert (1610), Betriebsart (1600); "Gas" bedeutet "Ein".
- Jeder Schreibvorgang braucht ein ACK des Reglers und wird zurückgelesen.
- "Störung" / "Störungsmeldung" aus 6700 (Aufbau noch nicht an einer echten Störung geprüft).
- Option "Alle Telegramme im Protokoll anzeigen" abschalten, um das Protokoll zu entlasten.

## Raumtemperatur senden (ab 0.3.0)
In den Optionen der Integration je Heizkreis optional einen Temperatursensor wählen. Sein Wert
(5 bis 45 °C) wird beim Start und bei jeder Änderung als INF an Parameter 10000 bzw. 10001 gesendet.
Kontrolle: Sensoren "Raumtemperatur HK1/HK2" (8740/8770). Der Regler regelt damit anders
(Parameter 750/1050 Raumeinfluss, 760/1060 Raumtemperaturbegrenzung).

## Sensoren (ab 0.2.0)
Sensoren unter dem Gerät "Heizung": Temperaturen, Status, Gebläsesollwert, Modulation, Ionisationsstrom,
Pumpe, Betriebsstunden und Brennerstarts. Abfrage alle 60 s, dazwischen Übernahme mitgelesener
Antworten. "unbekannt" heißt: Der Regler liefert gerade keinen Wert.

## Was passiert
- Jedes Telegramm auf dem Bus wird dekodiert protokolliert, mit den Rohbytes in [ ].
- Nach dem Start werden die Parameter 6224-6227 (Identifikation) abgefragt.
- Danach (abschaltbar) alle passenden Parameter bis 9999. Gelieferte Werte stehen in
  `/config/bsb_scan.txt` (wird bei jeder Abfrage neu geschrieben).
- Protokoll: Einstellungen -> System -> Protokolle, dort das vollständige Protokoll öffnen.

## Aktionen (Entwicklerwerkzeuge -> Aktionen)
- `bsb_serial.query` mit `parameter: 8700`
- `bsb_serial.scan` mit `start` / `end`
- `bsb_serial.stop_scan`

## Fehlersuche
| Meldung / Verhalten | Prüfen |
|---|---|
| Bytes empfangen, kein gültiges Telegramm | "UART-Daten invertieren" umschalten, Port, Verkabelung |
| Keine Bytes (debug-Log leer) | Port, RX-Leitung, Interface |
| Mitlesen geht, Abfragen nicht | TX-Leitung; eigene Adresse 66 darf nicht doppelt vergeben sein |

## Herkunft, Lizenz und Grenzen
- Lizenz: CC BY-NC-SA 4.0 (wie BSB-LAN), keine kommerzielle Nutzung. Siehe `LICENSE`.
- Getestet an einer Brötje WBS 22 (Familie 97, Variante 100). Nutzung auf eigene Gefahr.
- 8323 (Gebläsedrehzahl) fehlt bewusst: Der Regler liefert dort den Vorlauf HK1.
- Protokoll und Dekodierung: nach BSB-LAN `master` (src/BSB/bsb.cpp, include/print_telegram.h).
- `params.json`: aus BSB-LAN Release **v2.2.3**, weil `master` nur rund 18 Parameter enthält.
  Die BSB-LAN-Doku warnt, dass diese alte Gesamtliste Mehrdeutigkeiten und Fehler enthält.
  Werte am Regler-Display gegenprüfen.
- Die Core-Integration `bsblan` wird nicht verwendet: Sie arbeitet nur über das Netzwerk.
- Per SET werden nur 700, 710, 1000, 1010, 1600, 1610 geschrieben, per INF nur 10000/10001.
- Eigene, gerätespezifische Liste von BSB-LAN verwenden (C-Format wie v2.2.3, sonst ist eine
  Anpassung des Konverters nötig):

       python3 tools/generate_params.py <BSB_LAN-Ordner v2.2.3> custom_components/bsb_serial/params.json <custom_defs.h>
