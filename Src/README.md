# RC2_4A Bedienoberfläche

## Start in VS Code

Im Terminal des Repositorys einmal pySerial installieren und dann die Startdatei öffnen.

```powershell
python -m pip install -r Src/requirements.txt
python Src/bedienung.py
```

Die Oberfläche verwendet Tkinter aus der Python-Installation. **INFORM-Datei laden** funktioniert auch offline. Zum Ausprobieren liegt [ANZEIGE.JBI](beispiele/ANZEIGE.JBI) bei. Die Vorschau prüft die Grundstruktur und zeigt Jobname, Positionsdatensätze und Anweisungen. Sie führt keine Bewegungs- oder Befehlsprüfung durch. Die Datei bleibt auf dem PC.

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

Im RC2_4A-Modus meldet die Oberfläche **Verbunden** nach der Antwort des Boards. Die Firmware verwendet 115200 Baud, deaktiviert die RAMPS-Treiber und schaltet Ventil D8, Lüfter D9 und Pumpe D10 aus. [Archiv-Auswertung](../Archiv-Auswertung.md) · [INFORM-Dateiaufbau](https://knowledge.motoman.com/hc/en-us/articles/21577951275031-INFORM-Header-Fields)

## Achs-Inbetriebnahme mit Endschaltern

1. Für die Live-Prüfung die aktualisierte RC2_4A-Firmware aufspielen. Die Lastversorgung ausgeschaltet lassen und den Mega per USB versorgen. Herabsinkende Achsen bei freigegebenen Motoren vorher mechanisch abstützen.
2. Den Serial Monitor schließen, in der Oberfläche **RC2_4A-Firmware** auswählen und zum bekannten COM-Port verbinden. Danach **Einstellungen** öffnen.
3. Jeden mechanischen Schalter bei stehender Maschine einzeln von Hand drücken, kurz halten und wieder loslassen. Oben zeigt die Oberfläche den wechselnden Eingang an. Die RAMPS-Eingangsleiste führt X−/X+ auf D3/D2, Y−/Y+ auf D14/D15 und Z−/Z+ auf D18/D19. Auch A13–A15 sind sichtbar, falls die tatsächliche Verdrahtung einen der Thermistor-Eingänge verwendet.
4. Bei der passenden Achse den Eingang als **Referenzschalter**, **Min-Schalter** oder **Max-Schalter** wählen. Der ausgewählte Pegel ist der Zustand beim Drücken. Bei einem potentialfreien Kontakt zwischen Signal und GND mit Pull-up ist ein Schließer typischerweise **LOW** und ein Öffner **HIGH**. Maßgeblich ist der beobachtete Pegel bei deinem Schalter. Der zugeordnete Zustand muss in der Oberfläche beim Drücken von **Frei** auf **Betätigt** wechseln und beim Loslassen zurückwechseln.
5. Je Achse die passende Einheit wählen und bekannte Softwaregrenzen eintragen. **Achsprofil speichern** legt unter Windows die Datei `%LOCALAPPDATA%\RC2_4A\achsen.json` ab. Ein Schalter kann für dieselbe Achse zugleich Referenz und ein Wegende markieren, wenn der aktive Pegel übereinstimmt.

Die Eingänge werden mit Pull-up gelesen. Vor einem Umbau der Verdrahtung Versorgung und USB trennen. Für potentialfreie mechanische Schalter Signal und GND am tatsächlichen Shield identifizieren. Die 12-V-Lastversorgung gehört an die Leistungsklemmen. [RAMPS-Pinbelegung aus dem Archiv](../Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Circuit%20diagram/Sheild%20board%201.5/Sheild%20board%201.5.jpg) · [Mechanische Endschalter](https://reprap.org/wiki/Mechanical_Endstop)

## Handbetrieb und Grenzen einmessen

Unter **Treiberplatz** entsprechen **Steller 1** bis **Steller 5** der aufgedruckten RAMPS-Reihenfolge X, Y, Z, E0 und E1. Wähle pro Steller den Platz, an dem der zugehörige Motor tatsächlich steckt.

1. In **Einstellungen** pro Steller den Treiberplatz, den Referenzschalter, die Einheit, die Schritte pro Einheit, die Jograte in Schritten pro Sekunde, den Messweg in der gewählten Einheit, die Motor-DIR-Polarität und die Referenzrichtung eintragen. Die Einstellungen speichern. Der Messweg begrenzt den maximalen Suchweg der Referenzfahrt und den Bereich um den Nullpunkt beim anschließenden Einmessen. Die Jograte ist auf 400 Schritte pro Sekunde begrenzt. Zum ersten Test eine kleine Jograte und einen kurzen mechanisch vertretbaren Messweg wählen.
2. Bei abgesichertem Arbeitsbereich und geprüfter Schalteranzeige **Handbetrieb** öffnen und **Antriebe ein** klicken. Die Firmware gibt die Treiberplätze **Steller 1 bis 4** frei. Bei eingeschalteter Lastversorgung bestromen die Treiber diese Motoren im Stillstand. **Steller 5 mitbestromen** ist standardmässig abgewählt. Schalte diesen Treiberplatz erst dazu, wenn Motor, Verdrahtung und die zum Motor passende Strombegrenzung des Treibers geprüft sind. Dann den gewünschten Steller zum Verfahren auswählen. **Referenzfahrt halten** sucht den zugewiesenen Schalter in der eingestellten Richtung. Ist er beim Start bereits betätigt, fährt die Achse zunächst in Gegenrichtung frei. Danach sucht sie den Schalter erneut und setzt die Position beim Ansprechen auf null. Für einen Schalter, der beim Betätigen auf HIGH geht, muss die Einstellung entsprechend **HIGH** lauten.
3. Mit **− halten** oder **+ halten** in kleinen Abschnitten verfahren. Die Anzeige zeigt die aus den ausgegebenen Schritten berechnete Position. Die Firmware prüft die richtungsabhängigen Endschalter, den Messweg und die gespeicherten Softwaregrenzen vor den nächsten Schritten. Eine externe Messung ist nötig, um die tatsächliche mechanische Position und die Schritte pro Einheit zu überprüfen.
4. Die Taste loslassen und nach dem Stillstand **Als Software-Min. speichern** oder **Als Software-Max. speichern** drücken. Der Wert geht in das lokale Achsprofil und wird bei der nächsten Jog-Bewegung an die Firmware gesendet.

**Stopp**, Loslassen, Verlassen der Taste und Fokusverlust beenden die Fahrfreigabe. Bei ausbleibenden USB-Meldungen läuft die Fahrfreigabe 250 ms nach der letzten gültigen Verlängerung aus. Die Treiber behalten dabei ihr Haltemoment. **Antriebe aus** stoppt zuerst die Schrittausgabe und schaltet dann alle Treiber ab. Stütze Achsen, die absinken können, vor dem Ausschalten mechanisch ab. Nach dem Aus- und Einschalten müssen die Achsen neu referenziert werden. Beim Start oder Reset sind alle Antriebe ausgeschaltet. Für die Inbetriebnahme am angetriebenen Roboter muss eine unabhängige Möglichkeit zum Abschalten der Lastversorgung erreichbar sein.

Im **Handbetrieb** werden die Eingangspegel und der vom Controller gelesene Schaltzustand für DO 1 / D8 (Ventil), DO 2 / D9 (Lüfter) und DO 3 / D10 (Pumpe) angezeigt. **Ein** und **Aus** schalten Ventil und Pumpe einzeln. D9 schaltet automatisch ein, sobald die Treiber freigegeben sind, und bleibt während der Freigabe an. **Ein** und **Aus** setzen beim Lüfter den manuellen Zustand, der bei ausgeschalteten Antrieben wirksam ist. Die Anzeige beschreibt den tatsächlichen Controller-Pin. Bei USB-Verlust hält die Firmware den letzten Ausgangszustand bis zum erneuten Schalten oder Reset. Bei Reset starten D8–D10 ausgeschaltet. Die Jobdatei bleibt eine lokale INFORM-Vorschau.
