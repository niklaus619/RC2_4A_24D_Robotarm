# RC2_4A Bedienoberfläche

## Start in VS Code

Im Terminal des Repositorys einmal pySerial installieren und dann die Startdatei öffnen.

```powershell
python -m pip install -r Src/requirements.txt
python "Src/Home All.py"
```

Die Oberfläche verwendet Tkinter aus der Python-Installation. **INFORM-Datei laden** funktioniert auch offline. Die Vorschau prüft die Grundstruktur und zeigt Jobname, Positionsdatensätze und Anweisungen. RC2-Jobs wie Cube1 unterstützen `RC2_HOME ALL` und die mit **Teach-Punkt speichern** erstellten `RC2_MOVEJ`-Anweisungen.

## USB-Verbindung zum Mega 2560

Beim vorhandenen Controller **Stop Monitoring** im VS-Code-Serial-Monitor wählen, damit der COM-Port frei wird. In der Bedienoberfläche **Hersteller-Firmware (passiv)** wählen, den COM-Port auswählen und **Verbinden** drücken. Der beobachtete Anschluss ist COM5 bei 115200 Baud. Sobald die Startmeldung empfangen wird, zeigt die Oberfläche den Kalibrierbedarf an. Die Oberfläche hört in diesem Modus nur mit. Die INFORM-Datei bleibt in der lokalen Vorschau.

### Optional mit eigener RC2_4A-Firmware

Das Projekt liegt in [firmware](firmware/platformio.ini). Das Aufspielen ersetzt das aktuell installierte Programm des Mega. Für den ersten USB-Verbindungstest die Lastversorgung des RAMPS-Shields ausgeschaltet lassen.

1. In VS Code die PlatformIO-IDE-Erweiterung verwenden und den Ordner `Src/firmware` als PlatformIO-Projekt öffnen.
2. **Build** ausführen und danach **Upload** für den Mega 2560 auf dem passenden COM-Port. Bei mehreren Geräten lässt sich der Upload-Port an der Kommandozeile ausdrücklich angeben.
3. Die Bedienoberfläche starten, **RC2_4A-Firmware** wählen, den COM-Port auswählen und **Verbinden** drücken. Ein noch offener serieller Monitor muss den COM-Port zuerst freigeben.

Mit installierter PlatformIO CLI geht das ebenfalls vom Repository aus. `COM3` ist ein Beispiel.

```powershell
pio run -d Src/firmware
pio run -d Src/firmware -t upload --upload-port COM3
```

Im RC2_4A-Modus meldet die Oberfläche **Verbunden** nach der Antwort des Boards. Die Firmware verwendet 115200 Baud und startet mit deaktivierten RAMPS-Treibern und ausgeschalteten Ausgängen D8 bis D10. **Home All** und **Cube1** benötigen die aktualisierte RC2-Firmware. [Archiv-Auswertung](../Archiv-Auswertung.md) · [INFORM-Dateiaufbau](https://knowledge.motoman.com/hc/en-us/articles/21577951275031-INFORM-Header-Fields)

## Achs-Inbetriebnahme mit Endschaltern

1. Für die Live-Prüfung die aktualisierte RC2_4A-Firmware aufspielen. Die Lastversorgung ausgeschaltet lassen und den Mega per USB versorgen. Herabsinkende Achsen bei freigegebenen Motoren vorher mechanisch abstützen.
2. Den Serial Monitor schließen, in der Oberfläche **RC2_4A-Firmware** auswählen und zum bekannten COM-Port verbinden. Danach **Einstellungen** öffnen.
3. Jeden mechanischen Schalter bei stehender Maschine einzeln von Hand drücken, kurz halten und wieder loslassen. Oben zeigt die Oberfläche den wechselnden Eingang an. Die RAMPS-Eingangsleiste führt X−/X+ auf D3/D2, Y−/Y+ auf D14/D15 und Z−/Z+ auf D18/D19. Auch A13–A15 sind sichtbar, falls die tatsächliche Verdrahtung einen der Thermistor-Eingänge verwendet.
4. Bei der passenden Achse den Eingang als **Referenzschalter**, **Min-Schalter** oder **Max-Schalter** wählen. Der ausgewählte Pegel ist der Zustand beim Drücken. Bei einem potentialfreien Kontakt zwischen Signal und GND mit Pull-up ist ein Schließer typischerweise **LOW** und ein Öffner **HIGH**. Maßgeblich ist der beobachtete Pegel bei deinem Schalter. Der zugeordnete Zustand muss in der Oberfläche beim Drücken von **Frei** auf **Betätigt** wechseln und beim Loslassen zurückwechseln.
5. Je Achse die passende Einheit wählen und bekannte Softwaregrenzen eintragen. **Achsprofil speichern** schreibt in [Axis/achsen.json](../Axis/achsen.json) im Repository. Ein Schalter kann für dieselbe Achse zugleich Referenz und ein Wegende markieren, wenn der aktive Pegel übereinstimmt.

Die Eingänge werden mit Pull-up gelesen. Vor einem Umbau der Verdrahtung Versorgung und USB trennen. Für potentialfreie mechanische Schalter Signal und GND am tatsächlichen Shield identifizieren. Die 12-V-Lastversorgung gehört an die Leistungsklemmen. [RAMPS-Pinbelegung aus dem Archiv](../Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Circuit%20diagram/Sheild%20board%201.5/Sheild%20board%201.5.jpg) · [Mechanische Endschalter](https://reprap.org/wiki/Mechanical_Endstop)

## Handbetrieb und Grenzen einmessen

Unter **Treiberplatz** entsprechen **Steller 1** bis **Steller 5** der aufgedruckten RAMPS-Reihenfolge X, Y, Z, E0 und E1. Wähle pro Achse A1 bis A5 den Platz, an dem der zugehörige Motor tatsächlich steckt. Eine Achse ohne zugewiesenen Platz lässt sich im Handbetrieb nicht verfahren.

1. In **Einstellungen** pro Achse den Treiberplatz, den Referenzschalter, die Einheit, die Schritte pro Einheit, die Jograte in Schritten pro Sekunde, den Messweg in der gewählten Einheit, die Motor-DIR-Polarität und die Referenzrichtung eintragen. Die Einstellungen speichern. Der Messweg begrenzt den maximalen Suchweg der Referenzfahrt und den Bereich um den Nullpunkt beim anschließenden Einmessen. Die Jograte ist auf 10 000 Schritte pro Sekunde begrenzt. Zum ersten Test eine kleine Jograte und einen kurzen mechanisch vertretbaren Messweg wählen.
2. Bei abgesichertem Arbeitsbereich und geprüfter Schalteranzeige **Handbetrieb** öffnen und **Antriebe ein** klicken. Für Cube1 müssen alle benötigten Treiber einschliesslich Steller 5 freigegeben sein. Bei eingeschalteter Lastversorgung bestromen die freigegebenen Treiber ihre Motoren im Stillstand. Eine einzelne **Referenzfahrt** sucht den zugewiesenen Schalter mit der eingestellten Jograte, fährt nach dem ersten Kontakt frei und tastet den Schalter anschliessend mit einem Fünftel der Jograte erneut an. Erst der zweite Kontakt setzt die Position auf null. **Stopp** bricht die Fahrt ab. Der Messweg begrenzt jede Such- und Freifahrphase. Für einen Schalter, der beim Betätigen auf HIGH geht, muss die Einstellung entsprechend **HIGH** lauten.
3. Starte auch bei bereits betätigtem Referenzschalter die **Referenzfahrt**. Die Achse fährt zunächst vom Schalter weg. Nach dem zweiten bestätigten Schalterkontakt übernimmt sie den Nullpunkt automatisch und **−** und **+** stehen zum Verfahren bereit. Beim Loslassen bremst die Achse bis zum Stillstand. Beim Joggen gilt der gemeinsame Bereich aus Messweg und Softwaregrenzen. Die Firmware sperrt die Fahrt weiter in Richtung eines betätigten Endschalters. Die Anzeige berechnet die Position aus den ausgegebenen Motorschritten.
4. Die Taste loslassen und nach dem Stillstand **Als Software-Min. speichern** oder **Als Software-Max. speichern** drücken. Der Wert geht in das Achsprofil im Repository und wird bei der nächsten Jog-Bewegung an die Firmware gesendet.

### A5 · Greifer ohne Endschalter

Für A5 den tatsächlich verdrahteten Treiberplatz wählen. Die drei Schalterzuweisungen bleiben leer und die Referenzrichtung wird bei manuellem Nullpunkt ignoriert. Einheit, Schritte pro Einheit, Motor-DIR, Jograte und einen kurzen Messweg eintragen. Nach Prüfung von Motor und Treiber kann A5 im Stillstand über **Position als Nullpunkt setzen** auf null gesetzt werden. Beim erneuten Nullen denselben mechanischen Punkt verwenden, damit gespeicherte Softwaregrenzen wieder zur Mechanik passen. Nach Ausschalten oder Reset geht der Nullpunkt verloren. Beim Joggen gelten der eingetragene Messweg und die Softwaregrenzen. Die Software erfasst die ausgegebenen Schritte. Sie kann einen mechanischen Anschlag ohne Schalter nicht erkennen.

### Rampeneditor je Achse

Unter **Einstellungen → Rampeneditor** je Achse **Anfahrzeit** und **Bremszeit** in Millisekunden einstellen, **Übernehmen** klicken und das Achsprofil speichern. Die Zeiten beziehen sich auf den Übergang zwischen Stillstand und eingestellter Jograte. Erlaubt sind 0 bis 5 000 ms. Mit 0 ms ist die entsprechende Rampe ausgeschaltet. Vorhandene Profile erhalten beim Öffnen standardmässig je 250 ms.

Die Firmware beschleunigt beim Joggen und bei der Referenzfahrt. Sie bremst beim Loslassen von **−** oder **+** und vor berechenbaren Weggrenzen. Ein Endschalter, **Stopp** und eine abgelaufene Fahrfreigabe beenden die Schrittausgabe sofort.

### Home All und Teach-Punkte für Cube1

1. Mit der aktualisierten RC2-Firmware verbinden und im **Handbetrieb** die benötigten Antriebe freigeben.
2. Im **Handbetrieb** auf **Home All** klicken. A4 referenziert zuerst. Erst nach ihrem zweiten Schalterkontakt starten A1, A2 und A3 gemeinsam. Jede Achse fährt nach dem ersten Kontakt frei und tastet ihren Schalter mit einem Fünftel der Jograte erneut an. Der zweite Kontakt setzt den Nullpunkt. A5 behält ihre Position. **Stopp** bricht die Referenzfahrt ab.
3. **Teach-Betrieb** öffnen und [Jobs/Cube1.JBI](../Jobs/Cube1.JBI) laden. In **Achsen** zum gewünschten Punkt joggen, anhalten und **Teach-Punkt speichern** drücken. Das Fenster zeigt die gespeicherten Punkte an. Die Datei enthält die Positionen von A1 bis A4 in Motorschritten.
4. Den Teach-Betrieb schliessen und **RC2-Job ausführen** drücken. Cube1 startet erneut Home All und fährt anschliessend die gespeicherten Punkte in der Reihenfolge des Teachens an. Die Firmware prüft Referenzen, Endschalter und Softwaregrenzen. **Job stoppen** bricht den gesamten Ablauf ab, auch wenn nur A4 verfahren wird.

**Dauerlauf starten** führt einmal Home All aus und wiederholt danach die Fahrpunkte, Schaltpunkte und Wartezeiten des geladenen Jobs. **Job stoppen** beendet den Dauerlauf.

Im Teach-Betrieb **Ventil** (DO 1 / D8) oder **Pumpe** (DO 3 / D10) und **Ein** oder **Aus** auswählen. **Schaltpunkt hinzufügen** speichert die Aktion nach der markierten Zeile. Ohne Auswahl wird sie ans Ende angehängt. Beim Teach-Vorgang bleibt der Ausgang in seinem aktuellen Zustand. Die Schaltpunkte werden beim Ausführen des Jobs in der Reihenfolge der Liste ausgelöst.

```text
RC2_MOVEJ C00000
RC2_DOUT DO1 ON
RC2_MOVEJ C00001
RC2_DOUT DO1 OFF
```

Im selben Auswahlfeld **Pause** wählen, die Dauer in Millisekunden eingeben und **Pause hinzufügen** drücken. Die Pause wird nach der markierten Zeile eingefügt oder ohne Auswahl ans Ende angehängt. `RC2_WAIT 5000` hält den Job für fünf Sekunden an. Ventil und Pumpe behalten während der Pause ihren Schaltzustand. **Job stoppen** bricht auch während der Pause den Ablauf ab.

### Geschwindigkeit im JBI-Job

Unter **Einstellungen → Antrieb und Inbetriebnahme** stehen zwei Werte pro Achse in Schritten pro Sekunde. Die **Jograte** gilt im Handbetrieb und bei der Referenzfahrt, auch beim Start eines Jobs. Die Feinanfahrt am Referenzschalter verwendet weiterhin ein Fünftel der Jograte. Die **Produktionsgeschwindigkeit** gilt für die Fahrten zu den Teach-Punkten im JBI-Job.

Die Jograte ist auf 10 000 Schritte/s begrenzt. Für die Produktionsgeschwindigkeit kannst du mit der aktualisierten Mega-Firmware bis zu 800 000 Schritte/s als Zielrate einstellen. Die tatsächlich ausgegebene Schrittfrequenz hängt unter anderem von Rampen, Fahrstrecke und verfügbarer Rechenzeit ab. Die Firmware hält jeden Schrittimpuls 5 µs lang und verarbeitet gleichzeitig fahrende Achsen nacheinander.

Die mechanisch erreichbare Geschwindigkeit hängt unter Last von der Versorgungsspannung und dem verfügbaren Strom des Netzteils (PSU) sowie vom zulässigen und eingestellten Motorstrom der Schrittmotortreiber ab. Beim gleichzeitigen Verfahren mehrerer Achsen muss das Netzteil den Strombedarf aller aktiven Antriebe decken. Mit zunehmender Drehzahl sinkt das verfügbare Drehmoment der Schrittmotoren. Je nach Nutzlast und Beschleunigung können die Achsen bei einer zu hohen Sollgeschwindigkeit Schritte verlieren.

Der in diesem Projekt verwendete, über AliExpress erhältliche Roboterarm ist für leichte Aufgaben ausgelegt und hat begrenzte Reserven bei Nutzlast, Geschwindigkeit und Beschleunigung. Die 800 000 Schritte/s sind ein einstellbarer Sollwert der Firmware. Die am Roboter zuverlässig erreichbare Geschwindigkeit muss für die jeweilige Nutzlast und Bewegung ermittelt werden.

Während einer Jobfahrt sendet der PC die Fahrfreigabe alle 60 ms. Die Statusabfragen laufen unabhängig davon im Abstand von 200 ms. Bei ausbleibender Statusantwort bricht die Bedienoberfläche die Fahrt ab. Mit aktualisierter Firmware zeigt **Letzter Teach-Punkt** die durchschnittlich ausgegebenen Schrittimpulse pro Sekunde je Achse, einschliesslich Anfahr- und Bremsrampe. Die Anzeige lässt sich mit der Produktions-Sollrate vergleichen. Die Firmware ermittelt diesen Wert aus der Impulszahl und Fahrzeit. Eine Achse, die für den Punkt stehen blieb, zeigt 0.

```text
RC2_HOME ALL
RC2_MOVEJ C00000 VJ=25
RC2_MOVEJ C00001 VJ=75
```

`VJ` gibt den Anteil an der Produktionsgeschwindigkeit jeder Achse an. Zulässig sind 0,01 bis 100 Prozent mit bis zu zwei Nachkommastellen. Bei 4 000 Schritten/s Produktionsgeschwindigkeit bedeutet `VJ=25` eine Zielrate von 1 000 Schritten/s. Eine Zeile ohne `VJ` verwendet 100 Prozent. Nach dem Editieren die JBI-Datei erneut laden.

Im Teach-Betrieb neben **Teach-Punkt speichern** den Bewegungstyp **MoveL** wählen. Der zugehörige JBI-Befehl lautet zum Beispiel `RC2_MOVEL C00001`. Ausgangspunkt ist die vorherige Fahrposition, bei der ersten Bewegung die Referenzpose. Im Dauerlauf beginnt die erste Bewegung der nächsten Runde an der letzten Fahrposition der vorigen Runde. Bei ungünstiger Referenzpose zuerst mit **MoveJ** in eine geeignete Ausgangsstellung fahren.

MoveL benötigt eine vermessene, freigegebene Geometrie und RC2-Firmware mit Bahnpuffer. Die Oberfläche berechnet kleine Teilstücke der TCP-Geraden, die Firmware fährt sie ohne einzelne Startfreigabe zwischen den Teilstücken ab. Die nominelle Obergrenze beträgt 5 mm/s. A4 wird zwischen den gespeicherten Gelenkwinkeln interpoliert, wobei sich die Werkzeugausrichtung ändern kann. Die Software prüft die Zwischenziele und die erreichbare Gerade im Modell vor dem Jobstart.

In **Achsen**, **Global** und **TCP** die Taste **−** oder **+** gedrückt halten und zum Stoppen loslassen. **Global** verwendet die feststehenden Weltachsen. **TCP** verwendet die aktuelle Ausrichtung des Werkzeugs. Beide kartesischen Modi berechnen während des Haltens aus jeder bestätigten Position den nächsten Schritt von 0,1 bis 1 mm. A4 hält dabei ihren Gelenkwinkel. Die Ausrichtung des Werkzeugs kann sich durch die Bewegung von A1–A3 ändern.

Für Global, TCP und MoveL die Kinematik am tatsächlichen Aufbau vermessen. [Axis/geometrie.json](../Axis/geometrie.json) beschreibt vier seriell angeordnete, unabhängige Drehgelenke. Alle Angaben beziehen sich auf ein gemeinsames, rechtshändiges Weltkoordinatensystem, wenn A1 bis A4 auf ihrem referenzierten Nullpunkt stehen.

- Pro Achse einen Punkt auf der Drehachse in mm und einen Richtungsvektor entlang der Drehachse eintragen. Die positive Gelenkbewegung folgt der Rechte-Hand-Regel um diesen Vektor.
- Unter `tcp` den Werkzeugpunkt in mm und die rechtwinkligen Richtungsvektoren `x` und `z` des Werkzeugs in derselben Referenzpose eintragen.
- Die Referenzsignaturen müssen zum Achsprofil passen. Nach einer Änderung der Referenz oder Schrittumrechnung die Geometrie erneut prüfen und erst danach `freigegeben` auf `true` setzen. Anschliessend den Teach-Betrieb neu öffnen.

### Temperatur und Versorgungsspannung

Die Firmware unterstützt optionale I²C-Sensoren am RAMPS-I²C-Anschluss (SDA D20, SCL D21). Die Motorgehäuse-Temperatur erscheint im **Handbetrieb** pro Achse. Die Lastversorgungsspannung erscheint im **Hauptfenster**.

| Messung | Sensor | I²C-Adresse |
|---|---|---|
| Motorgehäuse A1–A5 | Je ein MCP9808 | A1: 0x18, A2: 0x19, A3: 0x1A, A4: 0x1B, A5: 0x1C |
| Lastversorgung | INA226 | 0x40 |

Die MCP9808-Adressen richten sich nach der Achse, der der Sensor am Motorgehäuse zugeordnet ist. Beim INA226 den vorgesehenen Messeingang des Moduls für die Lastversorgung verwenden. Der RAMPS-I²C-Anschluss führt die Logiksignale und braucht dazu passende Module. Die Firmware liest die Sensoren im Stillstand aus, damit der I²C-Zugriff die Schrittimpulse nicht verzögert. Während der Fahrt, bei fehlenden Sensoren oder bei einem Lesefehler erscheint ein Strich. [RAMPS-Schaltplan](../Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Circuit%20diagram/Sheild%20board%201.5/RAMPS1.4sch.png) · [MCP9808](https://ww1.microchip.com/downloads/en/DeviceDoc/MCP9808-0.5C-Maximum-Accuracy-Digital-Temperature-Sensor-Data-Sheet-DS20005095B.pdf) · [INA226](https://www.ti.com/product/INA226)

**Stopp**, Fokusverlust und das Verlassen einer gedrückt gehaltenen Taste beenden die Fahrfreigabe. Bei ausbleibenden USB-Meldungen läuft die Fahrfreigabe 250 ms nach der letzten gültigen Verlängerung aus. Die Treiber behalten dabei ihr Haltemoment. **Antriebe aus** stoppt zuerst die Schrittausgabe und schaltet dann alle Treiber ab. Stütze Achsen, die absinken können, vor dem Ausschalten mechanisch ab. Nach dem Aus- und Einschalten müssen die Achsen neu referenziert werden. Beim Start oder Reset sind alle Antriebe ausgeschaltet. Für die Inbetriebnahme am angetriebenen Roboter muss eine unabhängige Möglichkeit zum Abschalten der Lastversorgung erreichbar sein.

Im **Handbetrieb** werden die Eingangspegel und der vom Controller gelesene Schaltzustand für DO 1 / D8 (Ventil), DO 2 / D9 (Lüfter) und DO 3 / D10 (Pumpe) angezeigt. **Ein** und **Aus** schalten Ventil und Pumpe einzeln. D9 schaltet automatisch ein, sobald die Treiber freigegeben sind, und bleibt während der Freigabe an. **Ein** und **Aus** setzen beim Lüfter den manuellen Zustand, der bei ausgeschalteten Antrieben wirksam ist. Die Anzeige beschreibt den tatsächlichen Controller-Pin. Bei USB-Verlust hält die Firmware den letzten Ausgangszustand bis zum erneuten Schalten oder Reset. Bei Reset starten D8–D10 ausgeschaltet. Andere INFORM-Befehle werden weiterhin nur angezeigt, nicht ausgeführt.
