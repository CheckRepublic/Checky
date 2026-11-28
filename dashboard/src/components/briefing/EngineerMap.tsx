import type { ReactNode } from "react";

import { Panel } from "@/components/Panel";
import { ModuleMap } from "@/components/views/ModuleMap";
import { ParamSelect } from "@/components/views/ParamSelect";

/** The id of the map on the page, for a link that jumps to it. */
export const MAP_ANCHOR = "briefing-map";

interface ModulePickerProps {
  /** The modules to choose from, sorted. */
  modules: readonly string[];
  /** The chosen module, or empty for the whole repository. */
  module: string;
}

/**
 * The module of the Engineer. It writes the search param "module", and the page cuts its news to that module.
 * On a phone the picker is narrower, so the switch between map and matrix fits next to it in the card.
 */
export function ModulePicker({ modules, module }: ModulePickerProps) {
  return (
    <ParamSelect
      param="module"
      label="My module"
      value={module}
      allLabel="whole repository"
      options={modules.map((name) => ({ value: name, label: name }))}
      className="max-sm:max-w-[11.5rem]"
    />
  );
}

interface EngineerMapProps extends ModulePickerProps {
  repo: string;
  /** Modules marked while no module is chosen: the ones the first tile is about. */
  marked: readonly string[];
  /** More controls at the right end of the header, after the module picker. */
  actions?: ReactNode;
}

/**
 * How the system hangs together, directly under the news of the Engineer: the module graph of the newest
 * snapshot with the module picker. The chosen module is marked in the map.
 */
export function EngineerMap({ repo, modules, module, marked, actions }: EngineerMapProps) {
  const description = module
    ? `How the modules connect, ${module} marked`
    : marked.length > 0
      ? "How the modules connect, the modules of the first tile marked"
      : "How the modules connect";
  return (
    <Panel
      id={MAP_ANCHOR}
      data-checky-target="map"
      title="Module map"
      description={description}
      className="scroll-mt-4"
      actions={
        <>
          <ModulePicker modules={modules} module={module} />
          {actions}
        </>
      }
    >
      <ModuleMap repo={repo} highlight={module ? [module] : [...marked]} hideTable />
    </Panel>
  );
}
