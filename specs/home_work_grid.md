# Home Work Grid

## Problem Statement

The current home page presents Production Tasks in a conventional centered card grid with a page heading above the content. It does not create the desired immersive, editorial browsing experience for architectural projects. The user wants the home page to feel modern and visually striking while still preserving the existing task navigation behavior.

The page should become an edge-to-edge-feeling Home Work Grid beneath the existing header, with a deliberate 8px viewport gutter so the card radius has breathing room. The phrase `Latest Work` should become part of the grid itself as the first text-only editorial card, rather than a heading above the grid. Production Tasks should appear as regular 4:3 visual cards with title overlays and a lightweight infinite-grid feel until real pagination is implemented later.

## Solution

Redesign the home page into the Home Work Grid: an editorial grid of Production Tasks led by a text-only `Latest Work` card. The grid keeps the existing header, starts just beneath it with a small 8px breathing gap, and fills the viewport width with a consistent 8px outer gutter.

Cards use a regular 4:3 aspect ratio, 8px rounded corners, small gaps, image thumbnails, always-visible title overlays, and subtle project metadata. The grid should use a responsive regular column rhythm: 4 columns on large desktop, 3 on medium screens, and 2 on mobile, with the `Latest Work` card spanning both mobile columns.

The first implementation should simulate an infinite grid client-side by appending repeated batches of the loaded Production Tasks as the user nears the bottom of the page, capped at around 120 visual task cards. Real backend pagination is explicitly deferred.

## User Stories

1. As a visitor, I want the home page to show architectural projects in an edge-to-edge-feeling visual grid with a deliberate 8px viewport gutter, so that the page feels immersive and editorial without clipping the rounded cards.
2. As a visitor, I want the existing site header to remain available, so that navigation remains familiar.
3. As a visitor, I want the grid to begin beneath the header with a small gap, so that the page feels edge-to-edge without feeling cramped.
4. As a visitor, I want `Latest Work` to appear as the first grid card, so that the page title is integrated into the visual experience.
5. As a visitor, I want the `Latest Work` card to be text-only, so that it acts as a quiet editorial anchor rather than another task.
6. As a visitor, I want Production Task cards to use their thumbnails prominently, so that I can visually browse work.
7. As a visitor, I want every visual card to use a consistent 4:3 ratio, so that the grid feels deliberate and regular.
8. As a visitor, I want small gaps between cards, so that the grid feels dense and visually striking.
9. As a visitor, I want all cards to have 8px rounded corners, so that the grid feels polished without becoming overly soft.
10. As a visitor, I want task titles overlaid on images, so that I can identify work without scanning separate text blocks.
11. As a visitor, I want titles to be always visible, so that the grid works on touch devices and without hover.
12. As a visitor, I want overlay text to remain readable over varied imagery, so that task titles are accessible and legible.
13. As a visitor, I want subtle project metadata under the title, so that I can understand context without the grid becoming administrative.
14. As a visitor, I do not want task numbers shown on the home grid, so that the presentation stays editorial rather than operational.
15. As a desktop visitor, I want four columns on large screens, so that the grid feels generous while showing enough work at once.
16. As a medium-screen visitor, I want three columns, so that cards remain readable as the viewport narrows.
17. As a mobile visitor, I want a two-column mosaic, so that the page still feels visual and modern on smaller devices.
18. As a mobile visitor, I want the `Latest Work` card to span both columns, so that the title card remains clear and prominent.
19. As a visitor, I want cards to have a subtle image hover treatment, so that the page feels responsive without distracting motion.
20. As a keyboard user, I want focus states to remain visible, so that I can navigate the grid accessibly.
21. As a visitor, I want local-content tasks to keep opening their task detail pages, so that existing navigation still works.
22. As a visitor, I want external-link tasks to keep opening externally, so that linked content remains reachable.
23. As a visitor, I want unavailable tasks to remain disabled, so that I do not click into broken or missing content.
24. As a visitor, I want the grid to keep appending visual cards while I scroll, so that the home page feels continuous.
25. As a browser user, I want the infinite-grid effect to have a safe rendered-card cap, so that the page does not become slow or memory-heavy.
26. As a visitor, I want the loading state to use the same grid language, so that the page does not jump between unrelated layouts.
27. As a visitor, I want to see the `Latest Work` card while tasks are loading, so that the page identity appears immediately.
28. As a visitor, I want loading skeletons to match the 4:3 card shape, so that the loaded page feels stable.
29. As a visitor, I want an empty state to appear as a grid card, so that the page language remains consistent even when there is no content.
30. As a visitor, I want an error state to appear as a grid card with retry, so that failure recovery is clear without reverting to the old centered page state.
31. As a maintainer, I want this redesign to avoid backend pagination for now, so that the first slice stays focused on the Home Work Grid experience.
32. As a maintainer, I want the implementation to preserve the existing `/api/tasks` contract, so that other pages depending on task data are not disturbed.
33. As a maintainer, I want the Home Work Grid behavior tested at the page/component seam, so that tests validate user-visible behavior rather than implementation details.
34. As a maintainer, I want the infinite-grid cap tested, so that future changes do not accidentally create an unbounded DOM.
35. As a maintainer, I want responsive behavior to be expressed through stable semantic classes, so that the layout can be refined visually without brittle tests.

## Implementation Decisions

- The feature is named the **Home Work Grid** in the domain glossary.
- The home page keeps the existing header.
- The old page-level `Work` heading is removed from above the grid and replaced by a first grid item.
- The first grid item is a text-only `Latest Work` card.
- `Latest Work` is stacked on two lines with `Latest` set light and visually scaled to align with `Work`; `Work` uses a deliberately bold 700 weight as an approved project-specific exception to the default Semibold emphasis rule.
- The `Latest Work` headline element is sized to 67% of the first card width so the lettering reads as an editorial block rather than a small label.
- Home content fills the viewport beneath the header with a deliberate 8px outer gutter.
- The gap between the header and the grid is approximately 8px, matching the grid outer gutter and inter-card gap.
- Grid cards use a regular 4:3 aspect ratio.
- Grid cards use 8px rounded corners.
- The layout uses a regular responsive grid, not masonry.
- Desktop uses 4 columns; medium screens use 3 columns; mobile uses 2 columns.
- The `Latest Work` card spans both columns on mobile.
- Production Task cards show thumbnail imagery when available and a fallback when missing.
- Task titles are overlaid on images and are always visible.
- Overlay readability is handled with a bottom gradient scrim.
- Metadata is limited to task title plus a subtle project line. Years are not shown on Home Work Grid cards.
- Task numbers are not shown on Home Work Grid cards.
- Hover behavior is limited to subtle image zoom/brightness, with no dramatic card lift.
- Existing click behavior is preserved: local tasks navigate to task detail pages, external-link tasks open externally, and unavailable tasks remain disabled.
- Infinite behavior is simulated client-side by appending repeated batches of the already-loaded Production Tasks near the bottom of the page.
- The first implementation caps rendered visual task cards at around 120 to avoid runaway DOM growth.
- Real backend pagination and API pagination are deferred.
- Loading, empty, and error states use Home Work Grid cards rather than the old centered state panel.
- Loading shows the `Latest Work` card plus 4:3 skeleton cards.
- Error state includes a retry action inside a grid card.

## Testing Decisions

- Tests should assert user-visible behavior and stable semantics, not precise pixel measurements.
- The primary test seam is the home page component with the task API mocked.
- Tests should verify that the `Latest Work` card appears as the first grid item.
- Tests should verify that loaded Production Tasks render as Home Work Grid visual cards with title and project metadata, and without year metadata.
- Tests should verify that loading, empty, and error states appear as grid cards rather than the old centered state panel.
- Infinite-grid behavior should be tested at the page/grid component seam with a mocked `IntersectionObserver`.
- Tests should verify that reaching the bottom sentinel appends more repeated visual cards.
- Tests should verify that the rendered visual task cards respect the maximum cap of around 120.
- Navigation behavior should be preserved and only lightly covered because it already exists in the current task card behavior.
- CSS/layout tests should prefer stable class and DOM-structure assertions for the edge-to-edge-feeling grid, `Latest Work` card, overlay content, and state cards.
- Exact visual quality should be verified manually or with a screenshot pass during implementation rather than brittle unit assertions.
- No backend/API tests are needed for this spec because backend pagination is out of scope and the existing `/api/tasks` contract already supplies the needed data.

## Out of Scope

- Backend pagination.
- API contract changes for `/api/tasks`.
- Server-side infinite scrolling.
- RAG-driven ordering or Project Rollup behavior changes.
- Changes to Production Task publishing, Drafts, loader behavior, or task detail pages.
- Changing the existing header design.
- Changing task navigation rules.
- True masonry layout.
- Showing task numbers on home cards.
- New database schema or migrations.

## Further Notes

This spec intentionally changes the visual language of the home page while keeping the data contract and navigation behavior stable. The first delivery should be a focused visual and interaction slice. Pagination can be specified separately once the Home Work Grid design is validated.

The existing shared task-card components are also used outside the home page, including the RAG Prototype page. Implementation should avoid unintentionally forcing the Home Work Grid presentation onto non-home contexts unless explicitly intended.

Triage label: `ready-for-agent`
