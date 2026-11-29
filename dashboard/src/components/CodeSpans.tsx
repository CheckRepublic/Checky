import { Fragment } from "react";

/**
 * Model text with names of code in back-ticks ("`core`", "`src/main/.../Repository.java`"). A back-ticked part is
 * shown as code without its back-ticks, and a long path may break at any sign, so it never runs out of its card.
 * An odd back-tick stays as it is.
 */
export function CodeSpans({ text }: { text: string }) {
  const parts = text.split(/`([^`\n]+)`/);
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? (
          <code
            key={index}
            className="rounded-sm bg-muted/70 px-1 font-mono text-[0.92em] [overflow-wrap:anywhere]"
          >
            {part}
          </code>
        ) : (
          <Fragment key={index}>{part}</Fragment>
        ),
      )}
    </>
  );
}
