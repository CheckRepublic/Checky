import type { CSSProperties, ReactNode } from "react";

interface JsonViewProps {
  value: unknown;
  /** Lines shown before the view is cut. */
  maxLines?: number;
}

// Code blocks are dark in both themes, so the syntax palette is fixed instead of following the theme tokens.
const PALETTE = {
  "--json-key": "#7dd3fc",
  "--json-string": "#fcd34d",
  "--json-number": "#6ee7b7",
  "--json-word": "#c4b5fd",
} as CSSProperties;

const TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?/g;

function colour(line: string, lineIndex: number): ReactNode[] {
  const parts: ReactNode[] = [];
  let last = 0;
  for (const match of line.matchAll(TOKEN)) {
    const start = match.index;
    if (start > last) parts.push(line.slice(last, start));
    const [text, quoted, colon, word] = match;
    const key = `${lineIndex}:${start}`;
    if (quoted && colon) {
      parts.push(
        <span key={key} className="text-(--json-key)">
          {quoted}
        </span>,
        colon,
      );
    } else if (quoted) {
      parts.push(
        <span key={key} className="text-(--json-string)">
          {quoted}
        </span>,
      );
    } else {
      parts.push(
        <span key={key} className={word ? "text-(--json-word)" : "text-(--json-number)"}>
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
    <div className="min-w-0 overflow-hidden rounded-lg bg-code-bg text-code-fg" style={PALETTE}>
      <pre className="m-0 max-h-[480px] overflow-auto px-4 py-3 font-mono text-[12.5px] leading-normal [tab-size:2]">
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
