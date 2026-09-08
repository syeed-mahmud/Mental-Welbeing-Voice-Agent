import React from 'react';
import { createRoot, hydrateRoot } from 'react-dom/client';
import { BrowserRouter } from 'react-router-dom';
import App from './App';
import './styles/global.css';

const root = document.getElementById('root')!;

const app = (
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>
);

/**
 * Two ways this file is reached:
 *
 *  - "/" is prerendered at build time (scripts/prerender.mjs) so crawlers that
 *    do not run JavaScript still see the landing copy. The root already holds
 *    that markup, so we hydrate it — attach React to the existing DOM instead
 *    of throwing it away and repainting.
 *  - Every other route is served from the empty shell (dist/app.html), and in
 *    `vite dev` the template's <!--app-html--> comment is left in place. Both
 *    cases have no element child, so we render from scratch.
 *
 * `firstElementChild` is the test, not `hasChildNodes()`: a leftover comment
 * node must NOT be mistaken for prerendered content.
 */
if (root.firstElementChild) {
  hydrateRoot(root, app);
} else {
  createRoot(root).render(app);
}
