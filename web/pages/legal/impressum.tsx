import Legal from "@/components/Legal";
import { Address, Email } from "@/components/Contact";

export default function Impressum() {
  return (
    <Legal title="Impressum">
      <h2>Angaben gemäß § 5 DDG</h2>
      <p><Address /></p>
      <h2>Kontakt</h2>
      <p>E-Mail: <Email /></p>
      <h2>Missbrauch melden</h2>
      <p>Hinweise auf Missbrauch oder rechtswidrige Inhalte bitte an die oben genannte E-Mail-Adresse.</p>
      <p className="legend">CachAI ist ein privates, nicht-kommerzielles Projekt. [Prüfen: ob weitere Angaben
        (z. B. nach § 18 Abs. 2 MStV oder § 36 VSBG) nötig sind; bei einem nicht-kommerziellen Angebot ohne
        journalistisch-redaktionelle Inhalte in der Regel nicht.]</p>
    </Legal>
  );
}
