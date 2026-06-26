'use client';

import { Calendar, ExternalLink, FileText, MessageCircle } from 'lucide-react';

import { PageHeader } from '@/components/page-header';
import { PageShell } from '@/components/page-shell';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { track } from '@/lib/analytics';

// Env-overridable so we can repoint these without a rebuild flag tweak.
const CAL_LINK =
  process.env.NEXT_PUBLIC_HELP_CAL_URL || 'https://cal.com/terranova/feedback';
const DOCS_LINK =
  process.env.NEXT_PUBLIC_DOCS_URL ||
  'https://github.com/terranova/terranova-inspection-platform/tree/main/docs';
const STATUS_LINK =
  process.env.NEXT_PUBLIC_STATUS_URL || 'https://status.terranova.dev';

export default function HelpPage() {
  return (
    <PageShell>
      <PageHeader
        title="Help & feedback"
        description="Talk to the founder. Files-and-tickets feedback works, but real conversations move the product fastest."
      />

      <div className="grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <Calendar className="h-5 w-5" />
              <CardTitle className="text-lg">Schedule a 30-min session</CardTitle>
            </div>
            <CardDescription>
              30 minutes with the founder. Bring screenshots, edge cases,
              defect lists — whatever isn&apos;t flowing the way you&apos;d expect.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild size="lg" className="w-full">
              <a
                href={CAL_LINK}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => track('help_cal_clicked')}
              >
                <Calendar className="h-4 w-4" />
                Book on Cal.com
                <ExternalLink className="h-3 w-3" />
              </a>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <MessageCircle className="h-5 w-5" />
              <CardTitle className="text-lg">Quick feedback widget</CardTitle>
            </div>
            <CardDescription>
              The blue &ldquo;Feedback&rdquo; pill in the bottom-right corner. Lands in
              Slack + our DB; the founder replies most days.
            </CardDescription>
          </CardHeader>
          <CardContent className="text-xs text-muted-foreground">
            Specific is better than general. &quot;The sites table doesn&apos;t sort by
            capacity desc&quot; beats &quot;the table is weird.&quot;
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <div className="flex items-center gap-2 text-primary">
              <FileText className="h-5 w-5" />
              <CardTitle className="text-lg">Documentation</CardTitle>
            </div>
            <CardDescription>
              Architecture, ingestion CLI, correlation rules, and the inspection
              report template are all in the repo&apos;s <code>/docs</code> folder.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild variant="outline" size="sm">
              <a
                href={DOCS_LINK}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => track('help_docs_clicked')}
              >
                Open docs
                <ExternalLink className="h-3 w-3" />
              </a>
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-lg">Status &amp; outages</CardTitle>
            <CardDescription>
              If something looks broken, check the status page first. We post
              there before our DMs.
            </CardDescription>
          </CardHeader>
          <CardContent>
            <Button asChild variant="outline" size="sm">
              <a
                href={STATUS_LINK}
                target="_blank"
                rel="noopener noreferrer"
                onClick={() => track('help_status_clicked')}
              >
                Status page
                <ExternalLink className="h-3 w-3" />
              </a>
            </Button>
          </CardContent>
        </Card>
      </div>
    </PageShell>
  );
}
