import { cn } from '@/lib/utils';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';

interface DataCardProps {
  label: string;
  value: React.ReactNode;
  hint?: string;
  trend?: { value: string; direction: 'up' | 'down' | 'flat' };
  className?: string;
}

export function DataCard({ label, value, hint, trend, className }: DataCardProps) {
  return (
    <Card className={cn('overflow-hidden', className)}>
      <CardHeader className="pb-2">
        <CardDescription className="text-xs uppercase tracking-wider">
          {label}
        </CardDescription>
      </CardHeader>
      <CardContent>
        <CardTitle className="text-3xl font-bold tracking-tight">{value}</CardTitle>
        {hint || trend ? (
          <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
            {trend ? (
              <span
                className={cn(
                  'font-medium',
                  trend.direction === 'up' && 'text-severity-5',
                  trend.direction === 'down' && 'text-severity-2',
                )}
              >
                {trend.value}
              </span>
            ) : null}
            {hint ? <span>{hint}</span> : null}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
