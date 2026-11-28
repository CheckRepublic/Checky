"use client";

import { MoonIcon, SunIcon } from "lucide-react";
import { useTheme } from "next-themes";

/*
  Both icons are always rendered and the dark: variant picks one. The server
  does not know the theme, so reading it in render would flash the wrong icon
  until hydration; the CSS swap is right from the first paint.
*/
export function ThemeToggle({ className, label, labelClassName }: { className?: string; label?: string; labelClassName?: string }) {
  const { resolvedTheme, setTheme } = useTheme();

  return (
    <button
      type="button"
      className={className}
      aria-label="Switch between light and dark theme"
      title="Switch between light and dark theme"
      onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}
    >
      <SunIcon className="dark:hidden" aria-hidden="true" />
      <MoonIcon className="hidden dark:block" aria-hidden="true" />
      {label ? (
        <span className={labelClassName} aria-hidden="true">
          {label}
        </span>
      ) : null}
    </button>
  );
}
