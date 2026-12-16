import Legal from "@/components/Legal";

export default function Impressum() {
  return (
    <Legal title="Impressum">
      <h2>Angaben gemäß § 5 DDG</h2>
      <p>[NAME]<br />[STRASSE HAUSNUMMER]<br />[PLZ ORT]<br />[LAND]</p>
      <h2>Kontakt</h2>
      <p>E-Mail: [KONTAKT-E-MAIL]<br />[TELEFON – oder anderer schneller elektronischer Kontaktweg]</p>
      <h2>Verantwortlich für den Inhalt nach § 18 Abs. 2 MStV</h2>
      <p>[NAME, ANSCHRIFT – nur falls journalistisch-redaktionelle Inhalte angeboten werden; sonst Abschnitt streichen]</p>
      <h2>Umsatzsteuer-ID</h2>
      <p>[USt-IdNr. nach § 27a UStG – falls vorhanden, sonst Abschnitt streichen]</p>
      <h2>Missbrauch melden</h2>
      <p>Hinweise auf Missbrauch oder rechtswidrige Inhalte bitte an [ABUSE-E-MAIL].</p>
      <h2>Verbraucherstreitbeilegung</h2>
      <p>[Prüfen: Hinweis nach § 36 VSBG nur erforderlich, falls gesetzlich verpflichtet.]</p>
    </Legal>
  );
}
