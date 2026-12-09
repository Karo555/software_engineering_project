# Layout review evidence

Screenshots captured after the keyboard and route metadata fixes:

- [Desktop at 1280 px](layout-1280.png)
- [Tablet at 768 px](layout-768.png)
- [Mobile at 390 px](layout-390.png)

## Validation

All 17 Vitest tests, ESLint, TypeScript checks and the Vite production build passed.
The browser checks covered Notes, Graph and Chat at each of the three widths,
without horizontal overflow or JavaScript errors.

## How to test

From `frontend`, run `npm ci` and `npm run dev`, then open http://localhost:5173.

1. Open `/` in a fresh tab. Press Tab: the skip link should receive focus first.
2. Continue tabbing through the brand, New note and all three navigation links.
3. Activate Knowledge graph with Enter. The main region should receive visible
   focus, the title should update, and the graph navigation link should be selected.
4. Go back in browser history and verify Notes is displayed again.
5. Open `/notes/new`: Notes remains selected and the breadcrumb says New note.
6. Open `/notes/abc`, `/notes/new/extra`, `/graph/abc` and `/chat/abc`. Each should
   display Page not found in the heading, document title and breadcrumb, with no
   sidebar item selected.
7. Check the named Breadcrumb and Main navigation landmarks with a screen reader.
8. Check the three workspace routes at widths of 1280, 768 and 390 px. On mobile,
   navigation is displayed at the bottom but keeps its original keyboard order.

Automated checks: `npm test`, `npm run lint`, `npm run format:check`,
`npm run build`, and `npm run api:check`.
