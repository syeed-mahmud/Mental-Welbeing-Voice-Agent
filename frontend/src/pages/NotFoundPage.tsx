import { Link } from 'react-router-dom';
import AuthShell from '@/components/auth/AuthShell';
import { usePageMeta } from '@/lib/pageMeta';

/** Rendered for any path that isn't a real route. On the server the same
 *  shell is served as 404.html with an HTTP 404 status (vercel.json only
 *  rewrites real routes to app.html), so search engines see a true 404
 *  instead of a "soft 404". */
export default function NotFoundPage() {
  usePageMeta({ title: 'Page not found' });
  return (
    <AuthShell status="Page not found">
      <div className="auth-mode-in">
        <p className="text-white/70 text-sm leading-relaxed mb-5">
          This page doesn't exist. It may have moved, or the link may be mistyped.
        </p>
        <Link to="/" className="text-cyan-300 underline underline-offset-4 text-sm">
          Go to the home page
        </Link>
      </div>
    </AuthShell>
  );
}
