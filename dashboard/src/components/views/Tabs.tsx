"use client";

import type { ReactNode } from "react";

import { Tabs as TabsRoot, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

interface TabsProps {
  /** Title and the already rendered content of every tab. */
  tabs: readonly { title: string; content: ReactNode }[];
}

/**
 * Tabs of a view. All panels are rendered on the server and stay mounted (only hidden), so the text
 * of every tab is in the server HTML; the browser only switches between them.
 */
export function Tabs({ tabs }: TabsProps) {
  if (tabs.length === 0) return null;
  return (
    <TabsRoot defaultValue="0" className="min-w-0 gap-4">
      <TabsList>
        {tabs.map((tab, index) => (
          <TabsTrigger key={index} value={String(index)}>
            {tab.title}
          </TabsTrigger>
        ))}
      </TabsList>
      {tabs.map((tab, index) => (
        <TabsContent key={index} value={String(index)} forceMount className="flex min-w-0 flex-col gap-5 data-[state=inactive]:hidden">
          {tab.content}
        </TabsContent>
      ))}
    </TabsRoot>
  );
}
