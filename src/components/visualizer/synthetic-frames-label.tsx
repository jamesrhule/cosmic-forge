import { cn } from "@/lib/utils";

/**
 * R7 label for domain-visualizer frames that are not computed from a run. The API
 * serves none (P4-04); a build without it draws the bundled fixtures.
 */
export function SyntheticFramesLabel({ className }: { className?: string }) {
  return (
    <div
      data-testid="synthetic-fixture-label"
      className={cn(
        "rounded-md border border-amber-500/50 bg-amber-500/10 px-3 py-1.5 text-xs text-amber-700 dark:text-amber-400",
        className,
      )}
    >
      Synthetic fixture — illustrative frames bundled with the app, not a run result.
    </div>
  );
}
