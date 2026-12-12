/** The app name: "CachAI" in the display serif, "AI" in the amber accent. */
export default function Wordmark({ className = "" }: { className?: string }) {
  return <span className={`wm ${className}`}>Cach<span className="wm-ai">AI</span></span>;
}
