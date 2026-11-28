import type { ReactNode } from "react";

import { Empty, EmptyContent, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import type { MascotMood } from "@/lib/mascot";
import { cn } from "@/lib/utils";

import { Mascot } from "./Mascot";

interface EmptyStateProps {
  title: string;
  /** What is missing and what to do next. */
  children?: ReactNode;
  /** A shell command that creates the missing data. */
  command?: string;
  /** A button or link that leads on, for example back to the overview. */
  action?: ReactNode;
  mood?: MascotMood;
  /** "card" draws its own surface; "plain" is for use inside a Panel. */
  variant?: "card" | "plain";
  className?: string;
}

/** Shown where a page has no data yet. Says what is missing and how to get it. Checky sleeps by default. */
export function EmptyState({ title, children, command, action, mood = "sleepy", variant = "card", className }: EmptyStateProps) {
  return (
    <Empty className={cn("col-span-12 gap-3 py-8", variant === "card" && "rounded-lg bg-card shadow-card", className)}>
      <EmptyHeader className="max-w-xl">
        <EmptyMedia>
          <Mascot mood={mood} size={72} perch />
        </EmptyMedia>
        <EmptyTitle className="text-base font-semibold">
          <h2>{title}</h2>
        </EmptyTitle>
        {children ? <EmptyDescription className="[&_code]:font-mono [&_code]:text-[0.92em] [&_code]:text-foreground">{children}</EmptyDescription> : null}
      </EmptyHeader>
      {command || action ? (
        <EmptyContent className="max-w-xl">
          {command ? <code className="rounded-md bg-code-bg px-2.5 py-1 font-mono text-xs text-code-fg">{command}</code> : null}
          {action}
        </EmptyContent>
      ) : null}
    </Empty>
  );
}
