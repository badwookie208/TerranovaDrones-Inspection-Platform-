'use client';

import { Mic, MicOff } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';

interface Props {
  onAppend: (text: string) => void;
}

/** Minimal Web Speech API wrapper. Falls back to a disabled button on
 * browsers without SpeechRecognition (Safari needs the webkit prefix; we
 * cover both). Each "stop" appends final transcript to the parent's notes. */
export function VoiceInputButton({ onAppend }: Props) {
  const [supported, setSupported] = useState(false);
  const [listening, setListening] = useState(false);
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const recRef = useRef<any>(null);

  useEffect(() => {
    if (typeof window === 'undefined') return;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const w = window as any;
    const Recognition = w.SpeechRecognition || w.webkitSpeechRecognition;
    setSupported(!!Recognition);
  }, []);

  const start = () => {
    if (typeof window === 'undefined') return;
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const w = window as any;
    const Recognition = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Recognition) return;

    const rec = new Recognition();
    rec.continuous = false;
    rec.interimResults = false;
    rec.lang = 'en-US';

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    rec.onresult = (event: any) => {
      const transcript: string = Array.from(event.results)
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        .map((r: any) => r[0]?.transcript ?? '')
        .join(' ')
        .trim();
      if (transcript) onAppend(transcript);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);

    recRef.current = rec;
    setListening(true);
    rec.start();
  };

  const stop = () => {
    recRef.current?.stop?.();
    setListening(false);
  };

  if (!supported) {
    return (
      <Button
        size="lg"
        variant="outline"
        disabled
        title="Voice input not supported in this browser"
        className="h-12"
      >
        <MicOff className="h-5 w-5" />
        Voice
      </Button>
    );
  }

  return (
    <Button
      size="lg"
      variant={listening ? 'destructive' : 'outline'}
      onClick={listening ? stop : start}
      className="h-12"
      aria-pressed={listening}
    >
      <Mic className="h-5 w-5" />
      {listening ? 'Listening — tap to stop' : 'Voice'}
    </Button>
  );
}
