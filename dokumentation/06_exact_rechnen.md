# 06 – Rechnen: Rückfragen, Dauer, Hinweise

[← Bedienung](03_bedienung.md)

**Rapid** rechnet auf der Grafikkarte (Voxelnetz), **Exact** mit einem Tetraedernetz. Diese Seite erklärt, was das Programm vor und
während einer Rechnung fragt und meldet.

## „Referenzlauf (Rapid) zuerst rechnen?“ (Exact)

Exact kann sein Netz dort fein machen, wo eine Rapid-Rechnung hohe Spannungen und Kontaktstellen zeigt. Fehlt dieses Ergebnis, fragt
das Programm vor dem Vernetzen.

* **Ja, zuerst Rapid (empfohlen):** genauer, vor allem bei Kontakt. Die Frage nennt die geschätzte Dauer.
* **Nein, ohne Referenz:** Das Netz richtet sich nur nach der Geometrie. Das Ergebnis trägt dann einen Hinweis.
* **Nicht mehr fragen** lässt sich in den Exact-Einstellungen (Knopf **Einstellungen** im Reiter Netz & Modus) wieder einschalten.

Bricht der Referenzlauf ab, fragt das Programm noch einmal. Fehlt dabei eine Kontaktfläche, wählen Sie **Abbrechen und Modell
prüfen**: Auch Exact würde an dieser Stelle falsch rechnen.

## „Zwischenschritte mitrechnen?“

Das Programm kann den Weg vom unbelasteten Zustand bis zum Ende in Zwischenschritten rechnen. Danach lässt sich die Bewegung mit
**Schritte abspielen** ansehen. Gefragt wird in Rapid bei Kontakt „Reibungsfrei“ oder „Reibung“, in Exact bei nichtlinearer Rechnung
(zum Beispiel Kontakt, Plastizität, große Verformungen).

* **Ja, 5 Zwischenschritte:** schneller, gut für Variantenstudien.
* **Ja, 10 Zwischenschritte:** flüssiger abzuspielen, dauert in Rapid etwa doppelt so lange.
* **Nein, nur Endergebnis.**

Die Frage kommt nicht, wenn es keine Zwischenschritte gibt oder das Programm sie ohnehin selbst wählt.

## Voranschlag, Fortschritt, Restzeit

Die Exact-Netzeinstellungen zeigen vorab Freiheitsgrade, Zeit und Speicher. Das sind **Schätzungen**: Die Dauer hängt davon ab, wie
viele Anläufe der Kontakt braucht, und kann deutlich abweichen. Während der Rechnung zeigt das Fortschrittsfenster Phase,
Lastschritt, Residuum und Restzeit. Die Kurve wächst in Schüben, weil der Rechenkern seine Werte gebündelt ausgibt. **Rechnung
abbrechen** beendet sofort.

## Hinweise zum Exact-Netz

| Meldung | Bedeutung und Abhilfe |
|---|---|
| „Netz an der Kontaktfläche zu grob“ | Kräfte am Kontakt können deutlich falsch sein. Kontakt-Netzgröße unter **Erweitert** auf „automatisch“ stellen, Obergrenze der Freiheitsgrade erhöhen oder Feinheit „Mittel“ wählen. |
| „Netz vergröbert …“ | Die Obergrenze der Freiheitsgrade hat das Netz gröber gemacht als vorgesehen. Wenn Rechner und Zeit es erlauben, die Obergrenze erhöhen. |
| „Ohne Referenzlauf gerechnet“ | Unter **Einstellungen** „Aus dem Rapid-Ergebnis verfeinern“ einschalten und neu rechnen. |

## Kontakt in Exact: Gleiten über Kanten und Rundungen – Einschränkungen (Stand v5.3.139)

Wenn ein Teil über ein anderes gleitet (Schnapphaken, Rastnase, Schieber), gilt in Exact:

* **Kleine Rundungen (Kantenrundung, über die das Gegenstück gleitet):** das Programm vernetzt die Rundung und den Streifen, über den
  sie gleitet, automatisch fein und rechnet dort in kleinen Schritten. Spannung und Kontaktkraft sitzen dann an der Berührstelle.
  Dafür dauert die Rechnung deutlich länger: Beispiel Schnapphaken bei „Mittel“ etwa 2 h, bei „Grob“ etwa 1 h (vorher wenige Minuten,
  aber mit der Spannung neben der Kontaktstelle).
* **Scharfe Kanten:** Gleitet ein Teil über eine scharfe Kante, tauscht das Programm an der Kante die Rollen der Kontaktseiten. Die
  Kräfte stimmen; der Kontaktdruck und die Spannung direkt an der scharfen Kante sind rechnerisch unbegrenzt und hängen vom Netz ab
  (Hinweis „Kontakt an einer scharfen Kante“). Für Werte an der Kante: Kante im Modell runden.
* **Teil verlässt eine Fläche ganz (gleitet über ihr Ende hinaus, ohne Rundung):** die Kontaktkraft geht danach nicht sicher auf 0 –
  das Programm misst den Abstand gegen die gedachte Verlängerung der Fläche. **Noch nicht gelöst** (Folgepaket). Abhilfe: Kante runden
  oder das Ende der Bewegung vor das Flächenende legen.
* **„Kontakt in dieser Stellung unzuverlässig“:** In einzelnen Zwischenstellungen direkt nach einem Rollentausch kann Druck über einem
  kleinen Spalt stehen. Die Stellung ist in der Wiedergabe markiert; das Endergebnis ist davon nicht betroffen, wenn es selbst keinen
  Hinweis trägt.
* **Ohne NVIDIA-Grafikkarte (ohne Rapid-Vorlauf)** rechnet Exact dieselben Fälle, braucht aber meist einen Durchlauf mehr.
* **Kontaktwerte auf beiden Teilen:** Kontaktdruck, -status, -spalt und -schlupf werden auf beiden Teilen gezeigt; auf einer Seite
  sind sie von der Gegenseite übertragen (Rechenkern gibt sie nur auf einer Seite aus).

## Kontakt in Rapid

* Teile dürfen mit **Spiel** nur durch den Kontakt gehalten sein (zum Beispiel eine Welle in einer Buchse). Rapid hält sie so lange
  mit einer Hilfsfeder, bis der Kontakt anliegt.
* **„Kontaktfläche fehlt“:** Ein Teil dringt in ein anderes ein, weil an dieser Stelle keine Kontaktfläche gewählt ist. Die Meldung
  nennt Bauteil und Ort. Nehmen Sie die Fläche in den Kontakt auf. Bei größeren Stellen bricht Rapid mit einem Teilergebnis ab, bei
  sehr kleinen rechnet es weiter und markiert das Ergebnis als unsicher.
