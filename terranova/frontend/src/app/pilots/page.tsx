'use client';

import { Check, MapPin, X } from 'lucide-react';
import { toast } from 'sonner';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import {
  pilotCredentialLabel,
  usePilotMeQuery,
  usePilotRequestActionMutation,
  usePilotRequestsQuery,
  type PilotAction,
  type PilotRequest,
} from '@/hooks/use-pilot-portal';

const STATUS_VARIANT: Record<
  string,
  'default' | 'secondary' | 'destructive' | 'outline'
> = {
  requested: 'secondary',
  accepted: 'default',
  completed: 'default',
  declined: 'outline',
  cancelled: 'outline',
};

function formatDate(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleDateString('en-US', {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      });
}

function RequestCard({
  request,
  onAction,
  pending,
}: {
  request: PilotRequest;
  onAction: (requestId: string, action: PilotAction) => void;
  pending: boolean;
}) {
  const { id, status } = request;
  return (
    <Card data-testid={`pilot-request-${id}`}>
      <CardHeader className="flex flex-row items-start justify-between gap-2 space-y-0">
        <div>
          <CardTitle className="text-base">{request.site_name}</CardTitle>
          <p className="text-sm text-muted-foreground">
            {request.customer_org_name} · {formatDate(request.inspection_date)}
          </p>
        </div>
        <Badge
          variant={STATUS_VARIANT[status] ?? 'secondary'}
          data-testid={`request-status-${id}`}
        >
          {status}
        </Badge>
      </CardHeader>
      <CardContent className="space-y-3">
        {request.site_location_text && (
          <p className="flex items-center gap-1.5 text-sm text-muted-foreground">
            <MapPin className="h-3.5 w-3.5" />
            {request.site_location_text}
          </p>
        )}
        {request.notes && (
          <p className="rounded-md bg-muted px-3 py-2 text-sm">{request.notes}</p>
        )}

        {status === 'requested' && (
          <div className="flex gap-2">
            <Button
              size="sm"
              data-testid={`accept-${id}`}
              disabled={pending}
              onClick={() => onAction(id, 'accept')}
            >
              <Check className="h-4 w-4" />
              Accept
            </Button>
            <Button
              size="sm"
              variant="outline"
              data-testid={`decline-${id}`}
              disabled={pending}
              onClick={() => onAction(id, 'decline')}
            >
              <X className="h-4 w-4" />
              Decline
            </Button>
          </div>
        )}
        {status === 'accepted' && (
          <Button
            size="sm"
            data-testid={`complete-${id}`}
            disabled={pending}
            onClick={() => onAction(id, 'complete')}
          >
            <Check className="h-4 w-4" />
            Mark flight complete
          </Button>
        )}
      </CardContent>
    </Card>
  );
}

export default function PilotPortalPage() {
  const { data: me } = usePilotMeQuery();
  const { data: requests, isLoading, isError } = usePilotRequestsQuery();
  const action = usePilotRequestActionMutation();

  const onAction = async (requestId: string, act: PilotAction) => {
    try {
      await action.mutateAsync({ requestId, action: act });
      const verb =
        act === 'accept' ? 'accepted' : act === 'decline' ? 'declined' : 'completed';
      toast.success(`Request ${verb}.`);
    } catch (err) {
      toast.error((err as Error).message);
    }
  };

  return (
    <div className="space-y-6" data-testid="pilot-portal">
      <div>
        <h1 className="text-xl font-semibold">Your dispatch requests</h1>
        {me && (
          <p className="text-sm text-muted-foreground" data-testid="pilot-name">
            {me.name} · {pilotCredentialLabel(me.credential_level)}
          </p>
        )}
      </div>

      {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {isError && (
        <p className="text-sm text-destructive" data-testid="pilot-requests-error">
          Couldn&apos;t load your dispatch requests. Try again.
        </p>
      )}

      {requests && requests.length === 0 && (
        <p
          className="text-sm text-muted-foreground"
          data-testid="pilot-requests-empty"
        >
          No dispatch requests yet. When a customer requests you for an
          inspection, it&apos;ll appear here.
        </p>
      )}

      {requests && requests.length > 0 && (
        <div className="space-y-4">
          {requests.map((r) => (
            <RequestCard
              key={r.id}
              request={r}
              onAction={onAction}
              pending={action.isPending}
            />
          ))}
        </div>
      )}
    </div>
  );
}
