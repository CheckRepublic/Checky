"use client";

import { Info } from "lucide-react";
import { useRef, useState, type ComponentProps, type ReactNode } from "react";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

interface InfoTipProps {
  /** The explanation. Keep it to a few sentences. */
  children: ReactNode;
  /** Accessible name of the icon button. */
  label?: string;
  side?: ComponentProps<typeof TooltipContent>["side"];
  className?: string;
}

/**
 * A small info icon that explains something in a tooltip. Hover and keyboard focus open it,
 * a tap toggles it, so the explanation is reachable on touch screens too.
 */
export function InfoTip({ children, label = "More information", side = "top", className }: InfoTipProps) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const pointer = useRef("");

  return (
    <Tooltip open={open} onOpenChange={setOpen}>
      <TooltipTrigger asChild>
        <button
          ref={trigger}
          type="button"
          aria-label={label}
          className={cn(
            "inline-flex size-5 shrink-0 items-center justify-center rounded-full align-middle text-faint transition-colors hover:text-foreground data-[state=delayed-open]:text-foreground data-[state=instant-open]:text-foreground",
            className,
          )}
          onPointerDown={(event) => {
            pointer.current = event.pointerType;
            // Radix closes the tooltip on pointerdown; on touch that would undo the tap that should toggle it.
            if (event.pointerType !== "mouse") event.preventDefault();
          }}
          onClick={(event) => {
            // Without this Radix closes the tooltip on click, which hides it right after a tap opened it.
            event.preventDefault();
            const mouse = pointer.current === "mouse";
            pointer.current = "";
            // A mouse has already opened it by hovering, so a click only keeps it open.
            setOpen((current) => (mouse ? true : !current));
          }}
        >
          <Info className="size-3.5" aria-hidden="true" />
        </button>
      </TooltipTrigger>
      <TooltipContent
        side={side}
        sideOffset={4}
        className="block max-w-80 text-left text-[13px] leading-snug font-normal whitespace-normal"
        onPointerDownOutside={(event) => {
          // A tap on the icon itself is handled by its click toggle, not as a tap outside.
          if (trigger.current?.contains(event.target as Node)) event.preventDefault();
        }}
      >
        {children}
      </TooltipContent>
    </Tooltip>
  );
}
