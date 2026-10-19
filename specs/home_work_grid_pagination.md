# Home Work Grid Pagination

## Problem Statement

The Home Work Grid now gives the home page the desired edge-to-edge-feeling editorial browsing experience, but its current infinite-grid behavior creates the illusion of more work by repeating the same loaded Production Task cards. This makes the page feel continuous at first, but it also shows duplicated content, which is confusing once a visitor notices the repetition.

The user wants the Home Work Grid to keep its continuous browsing feel while loading real additional Production Tasks. Pagination should remove duplicated cards, preserve the current visual design, avoid breaking existing consumers of `/api/tasks`, and leave room for stronger archive browsing later.

## Solution

Add real Task Page support to the Production Task listing API and update the Home Work Grid to request additional Task Pages as the visitor nears the bottom of the page. The visible Home Work Grid should append real Production Task cards only, never repeated copies of already loaded cards.

The existing unpaginated `/api/tasks` response remains backward-compatible for the RAG Prototype and any other current consumers. Paginated clients opt in with `limit` and `offset` query parameters and receive pagination metadata alongside the `tasks` array. The Home Work Grid uses a 24-item page size, keeps a 120-card client render cap, and stops quietly when all available work has been loaded. If browser IntersectionObserver support is unavailable, the grid exposes a visible load-more fallback.

## User Stories

1. As a visitor, I want the Home Work Grid to keep loading real work as I scroll, so that the page feels continuous without showing duplicates.
2. As a visitor, I want each appended card to represent a distinct Production Task, so that I can trust that scrolling is revealing more content.
3. As a visitor, I want the first Home Work Grid load to remain visually strong, so that the page still feels editorial when I first arrive.
4. As a visitor, I want the Home Work Grid to stop at the end of available work, so that I do not see repeated content.
5. As a visitor, I do not want a visible end-of-list card, so that the visual grid remains clean when all work is loaded.
6. As a screen-reader user, I want a polite announcement when all work has loaded, so that the invisible end of the list is still understandable.
7. As a visitor using a browser without IntersectionObserver support, I want a visible load-more control, so that I can still reach later Production Tasks.
8. As a visitor, I want loading additional work to feel subtle, so that the existing grid does not jump or disappear while more cards are loading.
9. As a visitor, I want a small skeleton batch while more work loads, so that the loading state matches the Home Work Grid visual language.
10. As a visitor, I want the existing cards to remain visible if a later Task Page fails, so that a partial network failure does not wipe the grid.
11. As a visitor, I want a retry affordance when a later Task Page fails, so that I can continue loading work without refreshing the whole page.
12. As a visitor, I want the initial load error state to remain clear, so that I know when no work could be loaded at all.
13. As a keyboard user, I want the load-more fallback and retry controls to be reachable, so that pagination is usable without a pointer.
14. As a maintainer, I want unpaginated `/api/tasks` to keep its existing response shape, so that existing consumers are not broken.
15. As a maintainer, I want paginated `/api/tasks` calls to return explicit pagination metadata, so that frontend state can be simple and testable.
16. As a maintainer, I want invalid pagination parameters to return clear validation errors, so that API misuse does not produce surprising results.
17. As a maintainer, I want extremely large page sizes to be clamped, so that one request cannot accidentally overfetch too many Production Tasks.
18. As a maintainer, I want offsets past the end to return an empty Task Page, so that clients can treat the end of the list as normal state rather than failure.
19. As a maintainer, I want a stable default ordering for Task Pages, so that offset pagination does not skip or repeat tasks under normal browsing.
20. As a maintainer, I want the RAG Prototype to keep using the full task list for now, so that pagination work does not change citation matching behavior.
21. As a maintainer, I want the Home Work Grid to keep a rendered-card cap, so that infinite scrolling remains bounded until virtualization or archive browsing exists.
22. As a maintainer, I want the old duplicate-batch tests replaced, so that tests protect the new real-pagination behavior instead of the temporary repetition behavior.
23. As a maintainer, I want API-level pagination tests, so that the backend contract is locked at the HTTP boundary.
24. As a maintainer, I want Home page component tests for append, retry, end, and cap behavior, so that the frontend pagination state is covered without brittle implementation assertions.
25. As a maintainer, I want browser coverage for the main paginated scroll path, so that the Home Work Grid is verified in the environment where IntersectionObserver and layout matter.

## Implementation Decisions

- The paginated unit is named **Task Page** in the domain glossary.
- Pagination extends the existing Production Task listing API rather than adding a Home-only endpoint.
- `/api/tasks` without pagination query parameters remains exactly backward-compatible and returns only the existing `tasks` array wrapper.
- `/api/tasks` with `limit` or `offset` query parameters returns `tasks`, `total`, `limit`, `offset`, and `hasMore`.
- The `tasks` key remains the card array key in both paginated and unpaginated responses.
- The default Home Work Grid page size is 24 Production Tasks.
- The server maximum page size is 48. Larger requested limits are clamped to 48.
- Non-numeric, negative, or otherwise invalid pagination values return a validation error with HTTP 400.
- Offsets beyond the end of the result set return an empty `tasks` array and `hasMore: false`, not an error.
- Paginated Production Tasks are ordered by task year descending, then project id ascending, then task number ascending.
- The Home Work Grid fetches Task Pages explicitly; it no longer repeats the already-loaded task list locally.
- The existing all-task frontend helper remains available for the RAG Prototype and compatibility consumers.
- A separate frontend helper loads paginated Task Pages for the Home Work Grid.
- The Home Work Grid keeps its 120-card client render cap for this slice.
- When `hasMore` is false, the visible grid simply stops appending cards.
- When the end of available work is reached after at least one Task Page, the page exposes a polite accessibility status such as `All work loaded.`
- The initial Home Work Grid load keeps the existing grid-level loading and error states.
- Later-page loading appends a small skeleton batch beneath the existing cards.
- Later-page failure keeps existing cards visible and appends an inline retry card or control at the bottom.
- If IntersectionObserver is unavailable, the Home Work Grid exposes a visible load-more fallback.
- URL state for scroll position or offsets is not part of this slice.
- Offset pagination is chosen for now because it is simple, reversible, and sufficient for the current Production Task browsing volume.
- Cursor pagination, virtualization, explicit archive navigation, and editorial/manual ordering can be introduced later if the content scale or browsing behavior demands it.
- No ADR is needed for this slice because the offset-pagination decision is reversible and unsurprising.

## Testing Decisions

- Tests should assert external behavior and stable contracts, not private state names or implementation details.
- The backend pagination behavior should be tested at the API seam because the important behavior is the HTTP contract: response shape, validation, ordering, and end-of-list behavior.
- Backend tests should cover unpaginated backward compatibility, a normal paginated response, invalid pagination params, limit clamping, and offset-past-end behavior.
- Frontend API tests should cover the paginated helper URL construction, response parsing, and invalid response handling.
- Home page component tests should replace duplicate-batch assertions with real Task Page assertions.
- Home page component tests should verify that scrolling near the sentinel fetches the next Task Page and appends distinct cards.
- Home page component tests should verify that duplicate sentinel callbacks do not issue overlapping page requests.
- Home page component tests should verify that the grid stops when `hasMore` is false.
- Home page component tests should verify that the 120-card cap prevents further fetching/rendering even if the backend has more pages.
- Home page component tests should verify that initial load errors use the existing grid-level error card.
- Home page component tests should verify that later-page errors keep existing cards visible and offer retry.
- Home page component tests should verify that the no-IntersectionObserver fallback exposes a visible load-more path.
- Browser tests should cover the happy path where scrolling or loading more reveals unique additional cards and eventually stops.
- Existing Home Work Grid visual polish tests remain relevant and should continue to pass.
- Exact pixel assertions should be avoided except where Playwright is already checking broad layout containment and browser-visible behavior.

## Out of Scope

- Cursor pagination.
- Database schema changes.
- Manual or editorial task ordering fields.
- Virtualized rendering.
- A separate archive page.
- URL restoration for infinite-scroll position.
- Changes to Production Task detail pages.
- Changes to Drafts, Draft Publication, or loader publishing behavior.
- Changes to RAG retrieval, Project Rollup, or citation matching.
- Further visual redesign of the Home Work Grid beyond pagination-specific loading, retry, fallback states, and the separately approved `Latest Work` headline refinement captured in `specs/home_work_grid.md`.
- Showing duplicated cards as a fallback.

## Further Notes

This spec follows the first Home Work Grid delivery. The earlier Home Work Grid spec intentionally deferred backend pagination and temporarily simulated infinite browsing by repeating loaded Production Tasks. This spec replaces that temporary behavior with real Task Pages while preserving the Home Work Grid visual design, including the later approved `Latest Work` editorial headline treatment recorded in `specs/home_work_grid.md`, and keeping the existing unpaginated `/api/tasks` contract safe for current consumers.

Triage label: `ready-for-agent`