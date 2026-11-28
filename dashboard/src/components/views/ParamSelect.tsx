"use client";

import { usePathname, useRouter } from "next/navigation";
import { useId, useOptimistic, useTransition } from "react";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

export interface ParamOption {
  value: string;
  label: string;
}

interface ParamSelectProps {
  /** Name of the search param the select writes. */
  param: string;
  label: string;
  /** Where the label goes. "inside" reads "Module: all modules" in the trigger. Default: inside. */
  labelPlacement?: "inside" | "beside" | "hidden";
  /** Current value. The empty string stands for "all". */
  value: string;
  options: readonly ParamOption[];
  /** Text of the entry that removes the param. */
  allLabel?: string;
  /** Search params to remove when the value changes, for example a page number. */
  reset?: readonly string[];
  className?: string;
}

// Radix Select refuses an empty item value, so "all" travels under this name and never reaches the URL.
const ALL = "__all__";

/** A select that writes one search param and keeps the others, so the server renders the filtered page. */
export function ParamSelect({ param, label, labelPlacement = "inside", value, options, allLabel = "all", reset = [], className }: ParamSelectProps) {
  const router = useRouter();
  const pathname = usePathname();
  const labelId = useId();
  // Shows the chosen entry while the server renders the filtered page, instead of snapping back to the old one.
  const [shown, setShown] = useOptimistic(value);
  const [, startTransition] = useTransition();

  const select = (
    <Select
      value={shown || ALL}
      onValueChange={(next) => {
        // Read at change time instead of through useSearchParams, which would need a Suspense boundary
        // and leave a gap where the select should be during the server render.
        const params = new URLSearchParams(window.location.search);
        if (next && next !== ALL) params.set(param, next);
        else params.delete(param);
        for (const name of reset) params.delete(name);
        const text = params.toString();
        startTransition(() => {
          setShown(next === ALL ? "" : next);
          router.push(text ? `${pathname}?${text}` : pathname, { scroll: false });
        });
      }}
    >
      <SelectTrigger
        size="sm"
        className={cn("max-w-72 rounded-full text-[13px]", labelPlacement !== "beside" && className)}
        aria-label={labelPlacement === "hidden" ? label : undefined}
        aria-labelledby={labelPlacement === "beside" ? labelId : undefined}
      >
        {labelPlacement === "inside" ? <span className="text-muted-foreground">{label}:</span> : null}
        <SelectValue placeholder={allLabel} />
      </SelectTrigger>
      <SelectContent position="popper" align="start" className="max-h-80">
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value}>
            {option.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );

  if (labelPlacement !== "beside") return select;
  return (
    <div className={cn("inline-flex items-center gap-2", className)}>
      <span id={labelId} className="text-[13px] text-muted-foreground">
        {label}
      </span>
      {select}
    </div>
  );
}
