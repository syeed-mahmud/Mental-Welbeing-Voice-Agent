import { useEffect } from 'react';
import { SITE_NAME, SITE_TITLE } from '@/content/site';

/**
 * Per-route <title> and robots meta.
 *
 * The prerendered "/" already carries the right title and no robots meta in
 * its static head. Other routes boot from dist/app.html, which ships
 * `noindex, follow`; this hook keeps that in place for them and removes it if
 * the user navigates client-side back to the landing page, so the document
 * always describes the route that is actually showing.
 *
 * No dependency: one title string and one meta element is not worth a library.
 */
export function usePageMeta(opts: { title?: string; robots?: 'index' | 'noindex' }) {
  const title = opts.title ? `${opts.title} · ${SITE_NAME}` : SITE_TITLE;
  const robots = opts.robots ?? 'noindex';

  useEffect(() => {
    document.title = title;

    let el = document.head.querySelector<HTMLMetaElement>('meta[name="robots"]');
    if (robots === 'index') {
      el?.remove();
    } else {
      if (!el) {
        el = document.createElement('meta');
        el.name = 'robots';
        document.head.appendChild(el);
      }
      el.content = 'noindex, follow';
    }
  }, [title, robots]);
}
