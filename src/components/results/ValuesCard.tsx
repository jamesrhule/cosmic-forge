/**
 * QCompass — card with labelled values and, under them, what they stand for.
 *
 * @example
 *   <ValuesCard title="Computed values" fields={[{ label: "Energy", value: -1.137, units: "Ha" }]} />
 */
import type { ReactNode } from "react";
import { Card } from "@/components/ui/card";
import { Sci } from "@/components/sci";

export interface ValueField {
  label: string;
  value: number | string | null | undefined;
  units?: string;
}

export interface ValuesCardProps {
  title: string;
  description?: ReactNode;
  fields: ValueField[];
  /** A drawing of the same values, above them. */
  children?: ReactNode;
  testId?: string;
}

export function ValuesCard({ title, description, fields, children, testId }: ValuesCardProps) {
  return (
    <Card className="space-y-3 p-4" data-testid={testId}>
      <header>
        <h3 className="font-medium">{title}</h3>
        {description && <p className="text-xs text-muted-foreground">{description}</p>}
      </header>
      {children}
      {fields.length > 0 && (
        <dl className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {fields.map((f) => (
            <div key={f.label} className="flex flex-col gap-0.5">
              {/* Not in capitals: the labels hold symbols, and t is not T. */}
              <dt className="text-xs text-muted-foreground">{f.label}</dt>
              <dd className="font-mono text-sm">
                {typeof f.value === "number" ? <Sci value={f.value} /> : (f.value ?? "—")}
                {f.units ? (
                  <span className="ml-1 text-xs text-muted-foreground">{f.units}</span>
                ) : null}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </Card>
  );
}
