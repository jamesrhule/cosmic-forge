import { DataErrorPanel } from "@/components/data-error-panel";
import { signInHref, type UserError } from "@/lib/serviceErrors";

/**
 * The error state of a list, form or page that reads the compute API: what
 * went wrong, Retry, and "Sign in" when that is what is missing (gate-live-7).
 */
export function ServiceErrorPanel({
  error,
  onRetry,
  title = error.title,
  dense,
}: {
  error: UserError;
  onRetry?: () => void;
  title?: string;
  dense?: boolean;
}) {
  return (
    <DataErrorPanel
      title={title}
      description={error.description}
      // What this build does not have yet will not be there on a second try.
      onRetry={error.code === "NOT_IMPLEMENTED" ? undefined : onRetry}
      dense={dense}
      secondaryAction={
        error.action === "sign-in" ? (
          <a
            href={signInHref()}
            className="inline-flex items-center rounded-md bg-primary px-2.5 py-1 text-xs font-medium text-primary-foreground hover:bg-primary/90"
          >
            Sign in
          </a>
        ) : undefined
      }
    />
  );
}
