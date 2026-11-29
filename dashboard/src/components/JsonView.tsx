import type { ReactNode } from "react";

interface JsonViewProps {
  value: unknown;
  /** Lines shown before the view is cut. */
  maxLines?: number;
}

const TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;

function colour(line: string, lineIndex: number): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of line.matchAll(TOKEN)) {
    const start = match.index;
    if (start > last) parts.push(line.slice(last, start));
    const [text, quoted, colon] = match;
    const key = `${lineIndex}:${start}`;
    if (quoted && colon) {
      parts.push(
        <span key={key} className="text-code-link">
          {quoted}
        </span>,
        colon,
      );
    } else if (quoted) {
      parts.push(
        <span key={key} className="text-code-string">
          {quoted}
        </span>,
      );
    } else {
      // true, false and null take the colour of numbers: both are literals.
      parts.push(
        <span key={key} className="text-code-number">
          {text}
        </span>,
      );
    }
    last = start + text.length;
  }
  if (last < line.length) parts.push(line.slice(last));
  return parts;
}

/** Raw JSON, indented and coloured. Long values are cut after maxLines. */
export function JsonView({ value, maxLines = 400 }: JsonViewProps) {
  const lines = (JSON.stringify(value, null, 2) ?? "null").split("\n");
  const shown = lines.slice(0, maxLines);
  const hidden = lines.length - shown.length;

  return (
    <div className="min-w-0 overflow-hidden rounded-lg bg-code-bg text-code-fg">
      <pre className="m-0 max-h-[480px] overflow-auto px-4 py-3 font-mono text-xs leading-normal [tab-size:2]">
        {shown.map((line, index) => (
          <span key={index} className="block">
            {colour(line, index)}
            {"\n"}
          </span>
        ))}
      </pre>
      {hidden > 0 ? <p className="px-4 pt-1.5 pb-2.5 text-xs text-code-faint">{hidden.toLocaleString("en-US")} more lines are not shown here.</p> : null}
    </div>
  );
}
