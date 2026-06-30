import { redirect } from 'next/navigation';

// γ ships only the create form + detail page. The list view lands in
// PR δ — at which point this redirect file is replaced with the
// real list page.
export default function QuotesIndex() {
  redirect('/admin/quotes/new');
}
