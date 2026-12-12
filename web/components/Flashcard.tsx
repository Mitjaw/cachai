"use client";
/**
 * Card faces shared by the group grid and the study screen.
 *   Front: the word and nothing else but a quiet word-type label (and a
 *   small sun dot for chilenismos).
 *   Back: an index card. The prompt side small at the top, the answer big,
 *   then the example sentence with the word marked.
 */
import { Fragment, ReactNode } from "react";
import { Card } from "@/lib/api";

const ARTICLES = /^(el|la|los|las|un|una|unos|unas)\s+/i;
const TYPE_SHORT: Record<string, string> = {
  noun: "sust.", verb: "verbo", adjective: "adj.", adverb: "adv.", expression: "expresión", connector: "conector", other: "",
};

const escRe = (x: string) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** Regex sources (already escaped) to find the word in its example. */
function stems(es: string): string[] {
  const head = es.split("/")[0].replace(/[¡!¿?.,]/g, "").trim().replace(ARTICLES, "");
  const words = head.split(/\s+/).filter(Boolean);
  const stem = (w: string) => {
    let x = w.toLowerCase();
    if (x.endsWith("se") && x.length > 5) x = x.slice(0, -2); // levantarse → levantar
    return escRe(x.length > 5 ? x.slice(0, x.length - 2) : x.length > 3 ? x.slice(0, x.length - 1) : x);
  };
  if (words.length > 1) {
    // Expressions: the whole phrase with each word's stem, else the longest word.
    const longest = [...words].sort((a, b) => b.length - a.length)[0];
    return [words.map(stem).join("\\p{L}*\\s+"), stem(longest)];
  }
  return words.length ? [stem(words[0])] : [];
}

/** Wrap the first occurrence of the card's word in the example in <mark>. */
export function highlight(example: string, es: string): ReactNode {
  for (const src of stems(es)) {
    if (src.length < 2) continue;
    let re: RegExp;
    try { re = new RegExp(`(?<![\\p{L}])(${src}\\p{L}*)`, "iu"); } catch { continue; }
    const m = example.match(re);
    if (m && m.index !== undefined) {
      return (
        <Fragment>
          {example.slice(0, m.index)}<mark>{m[0]}</mark>{example.slice(m.index + m[0].length)}
        </Fragment>
      );
    }
  }
  return example;
}

type Side = "es" | "en";

export function CardFace({ card, side, size = "lg", hint }: { card: Card; side: Side; size?: "sm" | "lg"; hint?: string }) {
  const type = card.word_type ? TYPE_SHORT[card.word_type] ?? "" : "";
  return (
    <span className={`fcard-face fcard-front ${size}`}>
      <span className="fcard-meta">
        <span className="fcard-type">{side === "es" ? type : "english"}</span>
        {card.is_chilenismo && side === "es" && <span className="fcard-cl" title="Chilenismo" aria-label="Chilenismo" />}
      </span>
      <span className={side === "es" ? "fcard-word es" : "fcard-word en"}>{side === "es" ? card.es : card.en}</span>
      {hint && <span className="fcard-hint">{hint}</span>}
    </span>
  );
}

export function CardBack({ card, side, size = "lg" }: { card: Card; side: Side; size?: "sm" | "lg" }) {
  const answerEs = side === "en";
  return (
    <span className={`fcard-face fcard-back ${size}`}>
      <span className="fcard-from">{side === "es" ? card.es : card.en}</span>
      <span className={answerEs ? "fcard-answer es" : "fcard-answer en"}>{answerEs ? card.es : card.en}</span>
      {!answerEs && card.de && <span className="fcard-de">{card.de}</span>}
      {card.is_chilenismo && <span className="fcard-cl-tag">chilenismo</span>}
      {card.example_es && (
        <span className="fcard-ex">
          <span className="fcard-ex-es">{highlight(card.example_es, card.es)}</span>
          {size === "lg" && card.example_en && <span className="fcard-ex-en">{card.example_en}</span>}
        </span>
      )}
    </span>
  );
}
