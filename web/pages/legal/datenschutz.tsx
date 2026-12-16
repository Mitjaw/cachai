import { Address, Email } from "@/components/Contact";
import Legal, { StorageTable } from "@/components/Legal";

export default function Datenschutz() {
  return (
    <Legal title="Datenschutzerklärung">
      <h2>1. Verantwortlicher</h2>
      <p><Address inline />, E-Mail: <Email />. Ein Datenschutzbeauftragter ist nicht benannt (gesetzlich nicht erforderlich).</p>

      <h2>2. Was wir verarbeiten – kurz</h2>
      <ul>
        <li><b>Ohne Konto (Gast):</b> ein zufälliges Gast-Token und Ihre Lerndaten (Sitzungen, Transkripte, KI-Wortvorschläge,
          Karten, Lernstand). Gastdaten werden nach [30] Tagen ohne Besuch automatisch gelöscht.</li>
        <li><b>Mit Konto:</b> zusätzlich Ihre E-Mail-Adresse (bzw. bei GitHub-Login Ihre GitHub-ID und die primäre,
          bestätigte E-Mail-Adresse). Keine Passwörter.</li>
        <li><b>Sprachaufnahmen:</b> werden während der Aufnahme an unseren Server übertragen, dort auf unserem eigenen
          Server (nicht bei Dritten) in Text umgewandelt und <b>unmittelbar nach der Verarbeitung gelöscht</b>. Sie
          werden nie dauerhaft gespeichert und nie wieder ausgeliefert. Eine Kopie bleibt nur in Ihrem Browser (siehe 6).</li>
        <li><b>Technische Daten:</b> IP-Adresse und Zeitpunkt jeder Anfrage verarbeiten wir kurzfristig im Arbeitsspeicher
          zur Abwehr von Missbrauch (Ratenbegrenzung). Für das tägliche KI-Kontingent speichern wir nur einen täglich
          wechselnden, gesalzenen Hash der IP-Adresse (max. 2 Tage). Nutzungsprotokolle der KI (Anzahl Tokens/Sekunden,
          ohne Inhalte) speichern wir 30 Tage.</li>
      </ul>

      <h2>3. Zwecke und Rechtsgrundlagen</h2>
      <ul>
        <li>Bereitstellung der App, Lernfortschritt, KI-Feedback: Art. 6 Abs. 1 lit. b DSGVO (Nutzungsvertrag).</li>
        <li>Konto und Anmeldung (E-Mail-Link, GitHub): Art. 6 Abs. 1 lit. b DSGVO.</li>
        <li>Sicherheit, Missbrauchs- und Kostenschutz (Ratenbegrenzung, Kontingente, Bot-Schutz): Art. 6 Abs. 1 lit. f DSGVO;
          unser berechtigtes Interesse ist ein sicherer, bezahlbarer Betrieb.</li>
        <li>Reichweitenmessung mit Umami (siehe 7): Art. 6 Abs. 1 lit. f DSGVO. [Prüfen: Einordnung nach § 25 TDDDG.]</li>
      </ul>

      <h2>4. Empfänger und Drittlandübermittlung</h2>
      <table className="legal-table">
        <thead><tr><th>Anbieter</th><th>Welche Daten</th><th>Zweck</th><th>Ort / Übermittlung</th></tr></thead>
        <tbody>
          <tr><td>Hetzner Online GmbH, Gunzenhausen</td><td>alle oben genannten Daten</td><td>Hosting (Server, Datenbank)</td>
            <td>Deutschland/EU; Auftragsverarbeitungsvertrag [abschließen/prüfen]</td></tr>
          <tr><td>Anthropic, PBC (Claude-API), San Francisco, USA</td>
            <td>Text-Transkript Ihrer Aufnahme und das Thema bzw. Ihr eingegebenes Listenthema. <b>Keine Audiodateien,
            keine E-Mail-Adresse, keine IP-Adresse.</b></td><td>Erzeugung der Wortvorschläge</td>
            <td>USA. [Prüfen: Rechtsgrundlage der Übermittlung, z. B. Angemessenheitsbeschluss EU-US Data Privacy Framework,
            falls zertifiziert, sonst Standardvertragsklauseln gemäß Anthropic-DPA.] Aufbewahrung beim Anbieter: [laut
            Anthropic-Bedingungen eintragen].</td></tr>
          <tr><td>Google Ireland Limited, Dublin (Gmail, Versand der Anmelde-E-Mails)</td><td>E-Mail-Adresse, Anmelde-Link</td>
            <td>Versand des Anmelde-Links</td>
            <td>EU; Übermittlung in die USA möglich (Google LLC, EU-US Data Privacy Framework). [Prüfen]</td></tr>
          <tr><td>GitHub, Inc., USA (verschlüsselte Datensicherung)</td><td>Datenbanksicherung, vor dem Upload mit AES-256
            verschlüsselt; der Schlüssel liegt nur bei uns</td><td>Wiederherstellung nach Datenverlust</td>
            <td>USA; GitHub kann die Inhalte nicht lesen. [Prüfen: Data Privacy Framework]</td></tr>
          <tr><td>GitHub, Inc., USA (nur wenn Sie „Mit GitHub fortfahren“ wählen)</td><td>Ihre GitHub-Anmeldung; wir erhalten
            GitHub-ID und bestätigte E-Mail-Adresse</td><td>Anmeldung</td>
            <td>USA. [Prüfen: Data Privacy Framework / eigene Verantwortlichkeit von GitHub]</td></tr>
          <tr><td>[Cloudflare, Inc. – nur DNS]</td><td>[Prüfen: Cloudflare ist für die Domain nur DNS-Anbieter, kein Proxy;
            dann keine Verarbeitung von Besucherdaten. Falls Proxy aktiviert wird, ergänzen.]</td><td>DNS</td><td>[–]</td></tr>
        </tbody>
      </table>
      <p>Die Umwandlung von Sprache in Text (Whisper) läuft auf unserem eigenen Server; dafür werden keine Daten an
        Dritte gegeben. Die KI erhält keine Werkzeuge, keinen Datenbank- und keinen Internetzugang.</p>

      <h2>5. Live-Text (optional, standardmäßig aus)</h2>
      <p>Wenn Sie im Konto-Bereich „Live-Text beim Sprechen“ einschalten, nutzt Ihr Browser seine eingebaute
        Spracherkennung. In Google Chrome wird Ihr Audio dafür von Ihrem Browser an Google gesendet. Darauf haben wir keinen
        Einfluss; es ist eine Funktion Ihres Browsers. Ohne diese Einstellung findet das nicht statt.</p>

      <h2>6. Cookies und Speicher auf Ihrem Gerät</h2>
      <p>Wir verwenden nur, was für die von Ihnen gewünschte Funktion unbedingt erforderlich ist (§ 25 Abs. 2 Nr. 2 TDDDG),
        deshalb gibt es kein Cookie-Banner. Keine Werbe-, Tracking- oder Drittanbieter-Cookies, keine externen Schriftarten,
        Skripte oder CDNs.</p>
      <StorageTable />
      <p>Den Schutz vor automatisierten Anfragen erledigt ein selbst gehostetes Rechenrätsel (Proof-of-Work) in Ihrem
        Browser; dabei werden keine Daten an Dritte übertragen und nichts auf Ihrem Gerät gespeichert.</p>

      <h2>7. Reichweitenmessung mit Umami</h2>
      <p>Wir nutzen Umami, selbst betrieben auf unserem Server (keine Weitergabe an Dritte). Umami setzt keine Cookies und
        speichert nichts auf Ihrem Gerät. Erfasst werden aufgerufene Seite, Referrer-Domain, Browser, Betriebssystem,
        Gerätetyp, Bildschirmgröße, Sprache und Land (aus der IP-Adresse abgeleitet; die IP-Adresse selbst wird nicht
        gespeichert). Besuche werden über einen gesalzenen Hash gezählt, dessen Salz monatlich wechselt; ein Wiedererkennen
        ist daher höchstens innerhalb eines Kalendermonats möglich. [Prüfen: Angabe gegen die eingesetzte Umami-Version
        verifizieren.] Wenn Ihr Browser „Do Not Track“ oder „Global Privacy Control“ sendet, wird Umami nicht
        geladen. [Prüfen: Speicherdauer der Umami-Daten festlegen, z. B. 13 Monate.]</p>

      <h2>8. Speicherdauer</h2>
      <ul>
        <li>Audio: sofort nach der Transkription gelöscht (auch bei Fehlern; Reste spätestens nach 15 Minuten).</li>
        <li>Konto- und Lerndaten: bis Sie Ihr Konto löschen.</li>
        <li>Gastdaten: bis Sie sie löschen, spätestens 30 Tage nach dem letzten Besuch.</li>
        <li>Anmelde-Sitzungen: max. 30 Tage, nach 7 Tagen Inaktivität ungültig. Anmelde-Links: 15 Minuten, einmalig.</li>
        <li>KI-Nutzungsprotokolle (ohne Inhalte): 30 Tage. IP-Hashes für Kontingente: max. 2 Tage.</li>
        <li>Datensicherungen: 14 Tage (auf dem Server und verschlüsselt bei GitHub); gelöschte Daten verschwinden spätestens dann auch aus den Sicherungen.</li>
      </ul>

      <h2>9. Ihre Rechte</h2>
      <p>Sie haben das Recht auf Auskunft (Art. 15), Berichtigung (Art. 16), Löschung (Art. 17), Einschränkung (Art. 18),
        Datenübertragbarkeit (Art. 20) und Widerspruch gegen Verarbeitungen auf Grundlage berechtigter Interessen (Art. 21
        DSGVO). <b>Export und Löschung können Sie direkt in der App im Konto-Bereich auslösen</b> („Meine Daten
        herunterladen“ als JSON, „Konto löschen“ bzw. „Meine Daten löschen“). Sie können sich außerdem bei einer
        Datenschutz-Aufsichtsbehörde beschweren, z. B. beim Landesbeauftragten für den Datenschutz Sachsen-Anhalt.</p>

      <h2>10. Mindestalter</h2>
      <p>CachAI richtet sich an Personen ab 16 Jahren.</p>

      <p className="legend">Stand: Dezember 2026</p>
    </Legal>
  );
}
