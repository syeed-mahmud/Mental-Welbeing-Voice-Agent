import { renderToString } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server';
import App from './App';
import { landingStructuredData, structuredDataScript } from './seo/structuredData';

export { seoFiles } from './seo/files';
export { landingHead, shellHead } from './seo/head';

export interface Rendered {
  /** Markup for #root. */
  html: string;
  /** Extra tags for <head>: structured data for crawlers. Empty for non-landing routes. */
  head: string;
}

/**
 * Build-time renderer used by scripts/prerender.mjs. Only "/" is rendered —
 * every other route is auth-gated or token-driven and its first paint is a
 * spinner, which is worse than an empty root.
 *
 * No StrictMode (client-only diagnostics) and no CSS import (the client
 * bundle owns styles; the template already links the built stylesheet).
 */
export function render(url: string): Rendered {
  const html = renderToString(
    <StaticRouter location={url}>
      <App />
    </StaticRouter>,
  );
  const head = url === '/' ? structuredDataScript(landingStructuredData()) : '';
  return { html, head };
}
