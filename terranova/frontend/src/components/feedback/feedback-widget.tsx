'use client';

import * as DialogPrimitive from '@radix-ui/react-dialog';
import { MessageCircle, Send, X } from 'lucide-react';
import { usePathname } from 'next/navigation';
import { useState } from 'react';
import { toast } from 'sonner';

import { Button } from '@/components/ui/button';
import { useFeedbackMutation } from '@/hooks/use-feedback';
import { track } from '@/lib/analytics';
import { cn } from '@/lib/utils';

export function FeedbackWidget() {
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState('');
  const pathname = usePathname();
  const mutation = useFeedbackMutation();

  const submit = async () => {
    const text = message.trim();
    if (text.length === 0) {
      toast.error('Add a message before submitting.');
      return;
    }
    try {
      await mutation.mutateAsync({
        message: text,
        context: {
          page: pathname,
          user_agent:
            typeof navigator !== 'undefined' ? navigator.userAgent : 'unknown',
        },
      });
      track('feedback_submitted', { page: pathname });
      toast.success('Thanks — the founder reads every one of these.');
      setMessage('');
      setOpen(false);
    } catch (e) {
      toast.error((e as Error).message);
    }
  };

  return (
    <DialogPrimitive.Root open={open} onOpenChange={setOpen}>
      <DialogPrimitive.Trigger asChild>
        <button
          aria-label="Send feedback"
          onClick={() => track('feedback_widget_opened', { page: pathname })}
          className={cn(
            'fixed bottom-4 right-4 z-40 flex h-12 items-center gap-2 rounded-full',
            'bg-primary px-4 text-primary-foreground shadow-lg shadow-primary/30',
            'hover:bg-primary/90 transition-transform hover:scale-105',
          )}
        >
          <MessageCircle className="h-4 w-4" />
          <span className="text-xs font-medium">Feedback</span>
        </button>
      </DialogPrimitive.Trigger>

      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0" />
        <DialogPrimitive.Content
          className={cn(
            'fixed left-[50%] top-[50%] z-50 w-[92vw] max-w-md translate-x-[-50%] translate-y-[-50%]',
            'rounded-lg border border-border bg-background p-5 shadow-xl',
          )}
        >
          <div className="flex items-start justify-between gap-3">
            <div>
              <DialogPrimitive.Title className="text-base font-semibold">
                What&apos;s working? What&apos;s not?
              </DialogPrimitive.Title>
              <DialogPrimitive.Description className="mt-1 text-xs text-muted-foreground">
                Short notes are great. The founder reads every one and replies
                most days.
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close asChild>
              <Button size="icon" variant="ghost" aria-label="Close">
                <X className="h-4 w-4" />
              </Button>
            </DialogPrimitive.Close>
          </div>

          <textarea
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            rows={5}
            placeholder="Defect map is fast but the slide-over feels narrow on 13&quot; laptops…"
            className="mt-4 w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
          />

          <div className="mt-3 flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <span>Context: <code className="text-[11px]">{pathname}</code></span>
            <Button
              size="sm"
              onClick={submit}
              disabled={mutation.isPending || message.trim().length === 0}
            >
              <Send className="h-4 w-4" />
              {mutation.isPending ? 'Sending…' : 'Send'}
            </Button>
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
