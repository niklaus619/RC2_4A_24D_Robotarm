# RC2_4A – Archiv-Auswertung und Daten für die Inbetriebnahme

Das [Dateiinventar](Archiv-Dateiinventar.md) verlinkt 132 Dateien, listet die Inhalte der fünf ZIP-Pakete und zeigt bytegleiche Dateien. Die Zuordnungen unten unterscheiden zwischen deinen Angaben zum Aufbau, Schaltplan-Referenzen und noch zu erfassenden Werten.

## Tatsächlicher Aufbau

- Der Greifer ist **Achse 5**. Die separate Greiferelektronik aus der Herstelleranleitung entfällt. Der verwendete Treibersteckplatz und der Motor-/Treibertyp sind noch zu bestätigen.
- Bluetooth ist nicht verbaut. Für die neue Bedienoberfläche ist **USB/COM** zum Mega 2560 vorgesehen. Das Kommunikationsprotokoll der neuen Firmware kann unabhängig vom Herstellerprotokoll festgelegt werden.
- Ventil und Pumpe werden unabhängig geschaltet. Die DO-Nummern in der Tabelle sind ein Vorschlag für die spätere Zuordnung in INFORM. Die Pinbelegung stammt aus deinen Angaben.

| Logischer Ausgang | Funktion | RAMPS-Klemme |
|---|---|---|
| DO 1 | Pneumatikventil | D8 |
| DO 2 | Lüfter | D9 |
| DO 3 | Pumpe | D10 |

Bei D8 den versorgten RAMPS-Eingang am verbauten Shield prüfen. Der Archivschaltplan führt D8 über den separat abgesicherten Versorgungspfad. Das Anschlussfoto des Herstellers zeigt nur die ursprüngliche Verdrahtung. Für alle drei Verbraucher fehlen noch Nennspannung, Strom und das gewünschte Verhalten beim Start, Stopp und Fehler. Beim Ventil gehört dazu die mechanische Stellung ohne Strom. Für den Lüfter ist zu klären, ob bei aktiven Treibern eine automatische Kühlung Vorrang vor einem manuellen DO-Befehl braucht. [RAMPS-Schaltplan](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Circuit%20diagram/Sheild%20board%201.5/RAMPS1.4sch.png) · [Versorgungsfoto](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Power%20connect.png)

## Was die Archivquellen belegen

| Quelle | Befund für RC2_4A |
|---|---|
| Montagebilder EN01–EN48 und Master1–3 | Der mechanische Aufbau umfasst Getriebe, Zahnriemen, Mikroschalter und den Steuereinbau. EN41–42 zeigen Ventil und Sauger. EN43–47 zeigen den Originalgreifer sowie seine separate Elektronik und das Bluetooth-Modul. |
| Circuit diagrams 0–3 und Vergleichsbilder W0–W5 | Diagramm 2 zeigt vier Motorkanäle, vier Referenzschalter A–D und den Lüfter auf D9. Diagramm 3 zeigt für den Originalgreifer einen 28BYJ-48 mit separatem Treiber. W0–W3 sind bytegleiche Kopien der vier Pläne. W4/W5 ergänzen eine Pneumatikvariante und die Shield-Belegung. |
| Mega-Schaltplan und RAMPS-Unterlagen | Der Mega-Plan zeigt den ATmega2560 und die USB-Seriell-Anbindung. Die Shield-Unterlagen zeigen die Treibersockel, Endstop-Leiste, Versorgung und MOSFET-Ausgänge D8–D10. |
| Hersteller-Readme und Firmware | Die Anleitung dokumentiert G-Code für kartesische X/Y/Z-Positionen und E für eine optionale Schiene. M26/M27 sind dort für den Sauger und M14/M15 für den Originalgreifer dokumentiert. Die Geräte-Firmware liegt als `RobotArm.ino.hex` vor. Der zugehörige Sketch-Quellcode fehlt. Die im Uploadprofil genannten 115200 Baud sind eine Upload-Einstellung. Die Betriebsbaudrate der Hersteller-Firmware wurde am Gerät nicht gemessen. |
| PC-Software und Android-App | AXIS4UI ist als Windows-Programm mit Python-/Qt-Laufzeit verpackt. Die Android-App liegt als APK vor und ist im APP-ZIP nochmals identisch enthalten. Die Hersteller-Readme verlangt Bluetooth für den beschriebenen Originalablauf der Kalibrierung und erwähnt USB für die PC-Steuerung. Das Verhalten der Original-Firmware ohne Modul ist offen. |
| Zwölf Videos | Einzelbilder aus allen Clips zeigen den Firmware-Upload mit XLoader, die Versorgung, die COM-Verbindung mit AXIS4UI, die mechanische Referenzfahrt, Kalibrierung und einen G-Code-Ablauf am Vergleichsarm. Die drei App-Videos zeigen die Verdrahtung, Kopplung und Bedienung per Bluetooth. Die Sichtung erfolgte anhand von Einzelbildern ohne Auswertung der Tonspuren. |
| Studienprojekt von Florin Tobler | Der eigene Sketch und die Delphi-Oberfläche zeigen serielle G-/M-Befehle, Interpolation, Armgeometrie, Step/Dir-Treiber und Lüftersteuerung. Die alten ZIP-Fassungen gehören ebenfalls zum Studienprojekt. Der ausgepackte Sketch nutzt 9600 Baud und einen separat angesteuerten Greifer, definiert Endstop-Pins ohne sie im Sketch auszuwerten, und bestätigt `ok` bereits beim Einreihen. Die Mechanikparameter, das Protokoll und die Lizenzangabe CC BY-NC sind für eine Übernahme gesondert zu berücksichtigen. |

Die Herstellerdokumentation beschreibt G-Code. Im Archiv und den direkt enthaltenen Paketen liegt kein INFORM-Beispiel mit Endung `.jbi` oder `.inform`. Firmware- und App-Pakete wurden als kompilierte Dateien inventarisiert, die Originalprogramme wurden nicht gestartet. [Hersteller-Readme](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Readme%20first.txt) · [Verdrahtung Arm](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Installation%20Instructions/Circuit%20diagram%202.jpg) · [Verdrahtung Greifer/Pneumatik](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Installation%20Instructions/Circuit%20diagram%203.jpg) · [Studien-Sketch](Archiv/Only%20for%20stduy%20code%20not%20for%20this%20arm%20code/Only%20for%20stduy%20code%20not%20for%20this%20arm%20code/gift%20for%20study/robotArm-master/Arduino%20code%20for%20study/robotArm/robotArm.ino)

## Referenz für Treiber und Endschalter

Das Herstellerbild zeigt Motor 1 auf X, Motor 2 auf Y, Motor 3 auf Z und Motor 4 auf E0. E1 ist im Bild frei und ist ein möglicher Steckplatz für deinen Greifer. Diese Nummern bezeichnen die Motoren im Herstellerbild. Die Tabelle braucht für die spätere Software noch den Abgleich mit deiner mechanischen Achsennummerierung und deiner Verdrahtung. Die folgenden Pins sind die RAMPS-Referenz aus den Shield-Unterlagen und dem Studiencode.

| RAMPS-Steckplatz | STEP | DIR | ENABLE |
|---|---:|---:|---:|
| X | D54 | D55 | D38 |
| Y | D60 | D61 | D56 |
| Z | D46 | D48 | D62 |
| E0 | D26 | D28 | D24 |
| E1 | D36 | D34 | D30 |

Die reguläre Endstop-Leiste führt X−/X+ auf D3/D2, Y−/Y+ auf D14/D15 und Z−/Z+ auf D18/D19. Das Herstellerbild führt einen der vier Schalter an den Bereich der Thermistoranschlüsse. Deshalb für die Inbetriebnahme den tatsächlich benutzten Anschluss jedes Schalters A–D und eines etwaigen Greiferschalters erfassen. In der Bedienoberfläche sollte als Erstes der Rohzustand jedes Eingangs sichtbar sein, damit sich Pin und aktiver Pegel einzeln prüfen lassen. [Shield-Pinbelegung](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Circuit%20diagram/Sheild%20board%201.5/Sheild%20board%201.5.jpg) · [Hersteller-Schalterplan](Archiv/24D-Robot%20arm%20EN/24D%20Robot%20arm/Installation%20Instructions/Circuit%20diagram%202.jpg)

## Daten für Achs-Inbetriebnahme und Jog

| Je Achse erfassen | Inhalt |
|---|---|
| Antrieb | Mechanische Funktion, belegter RAMPS-Sockel, Motortyp, Treiber und Microstepping |
| Umrechnung | Motorschritte pro Umdrehung, Untersetzung und Schritte pro Grad oder pro mm. Die Einheit des Greifers am Aufbau bestimmen. |
| Richtung und Nullpunkt | Positive Verfahrrichtung, Referenzrichtung, Referenzoffset und Vorgehen für Achsen ohne Referenzschalter |
| Endschalter | Physischer Anschluss, Zuordnung zu Referenz/Min/Max, Öffner oder Schließer, aktiver Pegel und sichtbarer Signalzustand |
| Verfahrgrenzen | Tatsächlicher nutzbarer Bereich, daraus abgeleitete Softwaregrenzen und Schrittweite für den Tasten-Jog |
| Bewegung | Jog-Geschwindigkeit, Beschleunigung und Referenzfahrgeschwindigkeit |

Die Oberfläche soll A1–A5 einzeln joggen, Referenzfahrt und Positionsanzeige anbieten und Achsprofile mit Eingangszuordnung und Softwaregrenzen speichern. Die Firmware muss die wirksamen Grenzen und Schalter beim Verfahren selbst prüfen. Für kontinuierlichen Jog sind ein Stopp beim Loslassen und ein definierter Stopp bei Verbindungsverlust einzuplanen.

## INFORM über USB und VS Code

Die Arduino IDE ist optional. Mit **VS Code und PlatformIO** lässt sich Firmware für den Mega 2560 bauen und per USB laden. Das passende PlatformIO-Ziel ist `atmelavr` mit Board `megaatmega2560` und Framework `arduino`. Alternativ geht es mit **Arduino CLI** und dem AVR-Boardpaket `arduino:avr`. Das Projektziel für den ATmega2560 lautet `arduino:avr:mega:cpu=atmega2560`. Diese Auswertung richtet noch keine Toolchain ein und führt keinen Upload aus. [PlatformIO Mega 2560](https://docs.platformio.org/en/latest/boards/atmelavr/megaatmega2560.html) · [Arduino CLI](https://docs.arduino.cc/arduino-cli/commands)

Als Architektur bietet sich eine Windows-Oberfläche an, die INFORM-Jobs lädt, validiert und über USB an die Firmware übergibt. Als erster Umfang sind Gelenkbewegungen mit `MOVJ` und die drei getrennten Ausgänge mit `DOUT` naheliegend. `MOVL` braucht ein validiertes Kinematikmodell für die kartesische Bahn. Für den Import eines vorhandenen Yaskawa-Jobs müssen dessen Controllerformat, Positionsdarstellung, Einheiten und die Zuordnung der Achsen feststehen. Eine Original-`.JBI` aus der gewünschten Steuerung würde diese Entscheidungen absichern. [Yaskawa INFORM und JBI](https://knowledge.motoman.com/hc/en-us/articles/33634309555730-Programming-Languages-Developer-Tools)
