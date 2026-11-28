"use client";

import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useId } from "react";

import styles from "./ParamSelect.module.css";

export interface ParamOption {
  value: string;
  label: string;
}

interface ParamSelectProps {
  /** Name of the search param the select writes. */
  param: string;
  label: string;
  /** Current value. The empty string stands for "all". */
  value: string;
  options: readonly ParamOption[];
  /** Text of the entry that removes the param. */
  allLabel?: string;
  /** Search params to remove when the value changes, for example a page number. */
  reset?: readonly string[];
}

function Select({ param, label, value, options, allLabel = "all", reset = [] }: ParamSelectProps) {
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const id = useId();

  return (
    <label className={styles.select} htmlFor={id}>
      <span>{label}</span>
      <select
        id={id}
        value={value}
        onChange={(event) => {
          const params = new URLSearchParams(search.toString());
          if (event.target.value) params.set(param, event.target.value);
          else params.delete(param);
          for (const name of reset) params.delete(name);
          const text = params.toString();
          router.push(text ? `${pathname}?${text}` : pathname, { scroll: false });
        }}
      >
        <option value="">{allLabel}</option>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

/** A select that writes one search param and keeps the others, so the server renders the filtered page. */
export function ParamSelect(props: ParamSelectProps) {
  return (
    <Suspense fallback={null}>
      <Select {...props} />
    </Suspense>
  );
}
