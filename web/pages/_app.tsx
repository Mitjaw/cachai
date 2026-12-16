import type { AppProps } from "next/app";
import Head from "next/head";
import { Fraunces, Work_Sans } from "next/font/google";
import "../styles.css";

// next/font downloads the font files at build time and serves them from our
// own origin: no request to Google from the visitor's browser.
const fraunces = Fraunces({ subsets: ["latin"], variable: "--font-display", axes: ["opsz", "SOFT"], display: "swap" });
const work = Work_Sans({ subsets: ["latin"], variable: "--font-body", display: "swap" });

export default function CachAI({ Component, pageProps }: AppProps) {
  return (
    <>
      <Head>
        <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
        <title>CachAI</title>
      </Head>
      <div className={`font-root ${fraunces.variable} ${work.variable}`}>
        <Component {...pageProps} />
      </div>
    </>
  );
}
