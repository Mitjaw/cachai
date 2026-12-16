import { Email } from "@/components/Contact";
import Legal from "@/components/Legal";

export default function Terms() {
  return (
    <Legal title="Nutzungsbedingungen / Terms">
      <h2>1. Angebot</h2>
      <p>CachAI ist ein kostenloses Übungswerkzeug für chilenisches Spanisch, betrieben von der im Impressum genannten Person.
        Es gibt keinen Anspruch auf Verfügbarkeit; Funktionen und Kontingente können sich ändern.</p>
      <h2>2. Mindestalter</h2>
      <p>Die Nutzung ist ab 16 Jahren erlaubt (Art. 8 DSGVO). Wer jünger ist, darf CachAI nicht nutzen.</p>
      <h2>3. KI-Hinweis</h2>
      <p>Wortvorschläge, Übersetzungen und Beispielsätze werden automatisch von einem KI-Modell erzeugt.
        <b> KI-Feedback kann falsch sein.</b> Prüfen Sie wichtige Inhalte selbst. Die Transkription erfolgt
        automatisch und kann Fehler enthalten.</p>
      <h2>4. Faire Nutzung</h2>
      <p>Pro Tag gibt es ein begrenztes Kontingent an KI-Auswertungen. Automatisierte Zugriffe, Umgehung der
        Kontingente oder des Bot-Schutzes, Hochladen anderer Inhalte als eigener Sprachaufnahmen sowie Versuche,
        die KI zweckfremd zu nutzen, sind untersagt. Wir können Zugänge bei Missbrauch sperren.</p>
      <h2>5. Ihre Inhalte</h2>
      <p>Sie sprechen nur über die Themen der App; bitte nennen Sie keine sensiblen Daten über sich oder andere.
        Ihre Daten können Sie jederzeit exportieren und löschen (Konto-Bereich).</p>
      <h2>6. Haftung</h2>
      <p>[Haftungsbeschränkung – juristisch prüfen.]</p>
      <h2>7. Kontakt und Missbrauch</h2>
      <p>Kontakt und Hinweise auf Missbrauch: <Email /></p>
      <hr />
      <p lang="en"><b>English summary:</b> free practice tool, 16+ only, AI feedback can be wrong, daily AI quotas,
        no automated or abusive use, export or delete your data any time in Account. Contact: see Impressum.</p>
    </Legal>
  );
}
