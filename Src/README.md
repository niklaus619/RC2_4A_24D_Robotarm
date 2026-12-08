# RC2_4A Bedienoberfläche

## Start in VS Code

Im Terminal des Repositorys einmal pySerial installieren und dann die Startdatei öffnen.

```powershell
python -m pip install -r Src/requirements.txt
python Src/bedienung.py
```

Die Oberfläche verwendet Tkinter aus der Python-Installation. **INFORM-Datei laden** funktioniert auch offline. Zum Ausprobieren liegt [ANZEIGE.JBI](beispiele/ANZEIGE.JBI) bei. Die Vorschau prüft die Grundstruktur und zeigt Jobname, Positionsdatensätze und Anweisungen. Sie führt keine Bewegungs- oder Befehlsprüfung durch. Die Datei bleibt auf dem PC.

## USB-Verbindung zum Mega 2560

Die Oberfläche erwartet die RC2_4A-Firmware aus [firmware](firmware/platformio.ini). Das Aufspielen ersetzt das aktuell installierte Programm des Mega. Für den ersten USB-Verbindungstest die Lastversorgung des RAMPS-Shields ausgeschaltet lassen.

1. In VS Code die PlatformIO-IDE-Erweiterung verwenden und den Ordner `Src/firmware` als PlatformIO-Projekt öffnen.
2. **Build** ausführen und danach **Upload** für den Mega 2560 auf dem passenden COM-Port. Bei mehreren Geräten lässt sich der Upload-Port an der Kommandozeile ausdrücklich angeben.
3. Die Bedienoberfläche starten, **Aktualisieren** wählen, den COM-Port auswählen und **Verbinden** drücken. Ein noch offener serieller Monitor muss den COM-Port zuerst freigeben.

Mit installierter PlatformIO CLI geht das ebenfalls vom Repository aus. `COM3` ist ein Beispiel.

```powershell
pio run -d Src/firmware
pio run -d Src/firmware -t upload --upload-port COM3
```

Die Oberfläche meldet erst nach der Antwort des Boards **Verbunden**. Die Firmware verwendet 115200 Baud, deaktiviert die RAMPS-Treiber und schaltet Ventil D8, Lüfter D9 und Pumpe D10 aus. Diese Version bietet den USB-Verbindungscheck und die lokale INFORM-Vorschau. Für Jobausführung, Achs-Inbetriebnahme, Jog und DO-Bedienung fehlen noch die Hardwarezuordnung und die Bewegungssteuerung. [Archiv-Auswertung](../Archiv-Auswertung.md) · [INFORM-Dateiaufbau](https://knowledge.motoman.com/hc/en-us/articles/21577951275031-INFORM-Header-Fields)
