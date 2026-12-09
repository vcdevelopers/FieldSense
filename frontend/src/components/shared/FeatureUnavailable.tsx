import { AlertTriangle } from "lucide-react";

interface FeatureUnavailableProps {
  feature: string;
}

export function FeatureUnavailable({ feature }: FeatureUnavailableProps) {
  return (
    <section
      role="status"
      className="flex min-h-64 flex-col items-center justify-center gap-3 rounded-xl border bg-card p-8 text-center"
    >
      <AlertTriangle className="h-8 w-8 text-muted-foreground" aria-hidden="true" />
      <h2 className="text-xl font-semibold">{feature} is temporarily unavailable</h2>
      <p className="max-w-xl text-sm text-muted-foreground">
        This feature is being reviewed for a separate release. Existing records have not been removed.
      </p>
    </section>
  );
}
