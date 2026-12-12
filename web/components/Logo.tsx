/** The app mark: a sun-yellow badge with "¿?" in the display serif. The same
 * badge sits on the topic card back and is rendered into app/icon.png. */
export default function Logo({ size = 74, className = "" }: { size?: number; className?: string }) {
  return (
    <span className={`logo-badge ${className}`} aria-hidden="true"
      style={{ ["--logo" as string]: `${size}px` }}>¿?</span>
  );
}
