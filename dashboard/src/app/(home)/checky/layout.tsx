import type { ReactNode } from "react";

import { shellMain } from "@/components/shell";

export default function CheckyLayout({ children }: { children: ReactNode }) {
  return <main className={shellMain}>{children}</main>;
}
