"use client";

import { ThemeProvider as NextThemesProvider } from "next-themes";
import type { ComponentProps } from "react";

/*
  next-themes renders its inline theme script on every render. When a page calls notFound(), React
  mounts the root of the tree again on the client and, in development, logs "Encountered a script
  tag" for that script. A script React creates on the client never runs anyway, so on the client it
  is marked as a data block, which React does not warn about. The server keeps the real type, so
  the script in the HTML still sets the theme before the first paint. next-themes puts
  suppressHydrationWarning on the element, so the differing attribute is not a hydration error.
*/
const scriptProps = { type: typeof window === "undefined" ? "text/javascript" : "application/json" } as const;

export function ThemeProvider(props: ComponentProps<typeof NextThemesProvider>) {
  return <NextThemesProvider scriptProps={scriptProps} {...props} />;
}
