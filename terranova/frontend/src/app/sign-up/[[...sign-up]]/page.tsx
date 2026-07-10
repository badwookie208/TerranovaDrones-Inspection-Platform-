import Image from 'next/image';
import Link from 'next/link';
import { ArrowLeft } from 'lucide-react';
import { SignUp } from '@clerk/nextjs';

export default function SignUpPage() {
  return (
    <div
      className="flex min-h-screen flex-col items-center justify-center gap-6 bg-background p-6"
      data-testid="sign-up-page"
    >
      <Link
        href="/"
        className="flex items-center gap-2 text-primary"
        data-testid="auth-chrome-brand"
      >
        <Image
          src="/logo.png"
          alt="Terranova Drones"
          width={24}
          height={24}
          className="shrink-0"
          priority
        />
        <span className="text-sm font-semibold tracking-tight">Terranova Drones</span>
      </Link>
      <SignUp afterSignUpUrl="/dashboard" />
      <Link
        href="/"
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        data-testid="auth-chrome-back-home"
      >
        <ArrowLeft className="h-3.5 w-3.5" />
        Back to home
      </Link>
    </div>
  );
}
