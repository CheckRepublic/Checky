import { formatCost, formatPercent } from "@/lib/format";
import type { ProviderBudget } from "@/lib/types";
import { cn } from "@/lib/utils";

function Bar({ label, spent, of }: { label: string; spent: number; of: number }) {
  const share = of > 0 ? Math.min(1, spent / of) : 0;
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div className="flex items-baseline justify-between gap-3 text-[13px]">
        <span className="text-muted-foreground">{label}</span>
        <span className="tabular-nums">
          {formatCost(spent)} of {formatCost(of)} <span className="text-muted-foreground">({formatPercent(of > 0 ? spent / of : 0)})</span>
        </span>
      </div>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="img" aria-label={`${label}: ${formatPercent(share)} used`}>
        <i className={cn("block h-full rounded-full bg-chart-1", share >= 0.9 && "bg-destructive")} style={{ width: `${Math.round(share * 100)}%` }} />
      </div>
    </div>
  );
}

/** Per provider: what is spent against the budget, and today against the limit per day when one is set. */
export function BudgetBars({ budget }: { budget: Record<string, ProviderBudget> }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,18rem),1fr))] gap-x-8 gap-y-4">
      {Object.entries(budget).map(([provider, item]) => (
        <div key={provider} className="flex min-w-0 flex-col gap-2">
          <span className="font-mono text-[13px] font-semibold">{provider}</span>
          <Bar label="in all" spent={item.spent_usd} of={item.budget_usd} />
          {item.per_day_usd !== null ? (
            <Bar label="today" spent={item.spent_today_usd} of={item.per_day_usd} />
          ) : (
            <span className="text-[13px] text-muted-foreground">{formatCost(item.spent_today_usd)} today, no limit per day</span>
          )}
        </div>
      ))}
    </div>
  );
}
