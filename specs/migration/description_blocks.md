# Blocks layout & style specification

This document describes the markup, layout, styling, responsive behaviour, and recommended React component API for the block templates used in the project. Use this as the reference when rewriting server-side Jinja templates as React components.

Overview
-
The site uses a small library of block templates (Jinja includes under `app/templates/blocks/`) to assemble project pages. Each block type produces a predictable HTML structure using Tailwind utility classes and a shared wrapper class `reveal-block` which is animated on-scroll via GSAP (`app/static/js/project.js`). Images are served from the server asset route and are rendered with `object-cover` and rounded corners.

Files inspected
-
- `app/templates/blocks/single-image.html` — hero single image + caption
- `app/templates/blocks/single-video.html` — hero single video + caption
- `app/templates/blocks/single-text.html` — centered paragraph block
- `app/templates/blocks/two-images.html` — responsive 1|2 column image grid
- `app/templates/blocks/three-images.html` — flexible 3-column-like row
- `app/templates/blocks/four-images.html` — 2x2 grid
- `app/templates/blocks/one-image-one-text-*.html` — several image+text combinations (left/right, portrait variants)
- `app/templates/blocks/default.html` — legacy fallback (text left / images right)

Shared behaviours and utilities
-
- `reveal-block`:
  - Present on every block's root element.
  - Animated via GSAP scroll batch in `app/static/js/project.js`.
  - Initial state set to `autoAlpha: 0, y: 40` and animated to visible on scroll.
  - React migration: replace with either GSAP + useEffect or an `IntersectionObserver`-based `useReveal` hook. Keep the `reveal-block` class for a straightforward migration, or pass a `reveal` prop to components.

- Image treatment:
  - Visual: `rounded-xl`, `drop-shadow-lg`, `overflow-hidden` wrapper, and the `img` uses `object-cover` or `object-cover object-center`.
  - Aspect control: some blocks use `aspect-video` wrapper for consistent aspect ratio; portrait variants use explicit height `h-[600px]` on the `img` element.
  - Captions: small, muted text under each image: `text-sm text-gray-500 text-center`.
  - Accessibility: `alt` attribute currently set to the filename. In React components pass an explicit `alt` prop (fallback to empty string if missing) and render captions inside a `<figcaption>`.

- Text treatment:
  - Body copy uses `text-md leading-relaxed text-gray-600 italic` or `text-lg leading-relaxed` in default blocks.
  - Text blocks are often vertically centered (`flex flex-col justify-center`) when paired with portrait images.

Block-by-block breakdown
-
1) single-image (hero)
  - Root: `<div class="reveal-block w-full flex flex-col gap-2">`
  - For each `(image, caption)`:
    - Wrapper: `overflow-hidden rounded-xl drop-shadow-lg items-center space-y-2`
    - Image: `w-full object-cover` (fills container)
    - Caption: `<p class="text-sm text-gray-500 text-center">`
  - Behaviour: full-width hero; multiple images will stack vertically.

2) single-video
  - Same structure as `single-image` but uses `<video class="w-full object-cover" controls preload="metadata">`.
  - Source element uses `type="video/webm"` (the backend converts uploads to web-friendly MP4 in repositories; maintain the `controls`/`preload` attributes).

3) single-text
  - Root: `reveal-block mx-auto w-full space-y-4 max-w-2xl` - centered column with max width.
  - Paragraph: `text-md leading-relaxed text-gray-600 italic`.
  - Use for quotes, summaries, or intros.

4) two-images
  - Root: `reveal-block grid grid-cols-1 sm:grid-cols-2 gap-4` — stacks on small screens, two columns on `sm` and up.
  - Each item:
    - `aspect-video w-full overflow-hidden rounded-xl drop-shadow-lg` wrapper
    - Image uses `h-full w-full object-cover`
    - Caption beneath: `text-sm text-gray-500 text-center mt-2`

5) three-images
  - Root: `reveal-block w-full flex gap-2`
  - Each child: `flex-1 flex flex-col gap-2` so images divide available width evenly.
  - Image: `w-full h-full object-cover overflow-hidden rounded-xl drop-shadow-lg`.
  - Captions: `text-sm text-gray-500 text-center`.
  - Behaviour: natural equal-width columns — when fewer than 3 images are provided, flex will adapt.

6) four-images
  - Root: `reveal-block grid grid-cols-2 sm:grid-cols-2 gap-4` — two columns (2x2), `sm` repeated but it keeps consistent two columns.
  - Each tile: `w-full flex flex-col gap-2` with an `aspect-video` wrapper like the two-images block.

7) one-image-one-text-left / right
  - Root: `reveal-block flex gap-8` — two-column layout using fixed fractions.
  - Image column: `w-3/4 flex flex-col gap-2`; image wrapper same as single-image.
  - Text column: `w-1/4 space-y-4` with `text-md leading-relaxed text-gray-600 italic`.
  - Left vs right swaps the column order.

8) one-image-one-text-portrait-left / -right
  - Root: `reveal-block flex gap-8` with a 50/50 split (`w-1/2`).
  - Portrait image column: `w-1/2 h-full rounded-xl drop-shadow-lg overflow-hidden`.
    - Inner `img` has a fixed height `h-[600px] object-cover object-center`.
  - Text column: `flex flex-col justify-center w-1/2 space-y-4` to vertically center.
  - Caption is printed after the `img` (but code loops may need minor correction to ensure caption variable scope).

9) default
  - Root `reveal-block flex gap-8` — left text `w-1/4`; right images `w-3/4`.
  - Image inside right column uses `w-full rounded-xl object-cover`.

Responsive behaviour
-
- Breakpoints used:
  - `sm` breakpoint is present for `two-images` and `four-images`. The templates often rely on `flex` to naturally collapse on small screens.
  - Portrait blocks use explicit height `h-[600px]` which is not responsive; when porting to React, consider capping height with responsive utilities (e.g., `md:h-[600px]`, `h-64` fallback) or using CSS `max-height` plus `object-fit: cover`.

Accessibility & semantics
-
- Use semantic elements: wrap images + captions in `<figure>` / `<figcaption>`.
- Alt text should be required (or at least passed as a prop); defaulting to filename is not ideal.
- Video should include `aria-label` or an associated visible caption.
- Captions currently use `<p>` — switching to `<figcaption>` improves semantics.

React component API recommendations
-
- Create minimal, focused components with predictable props. Use Tailwind classes directly or via `clsx`/`classnames`.

Component: `ImageTile` (primitive)
Props:
```
{
  src: string,
  alt?: string,
  caption?: string,
  aspect?: 'video' | 'square' | number, // optional
  className?: string,
}
```
Structure:
```
<figure className={`overflow-hidden rounded-xl drop-shadow-lg ${className}`}>
  <img src={src} alt={alt ?? ''} className="w-full h-full object-cover" />
  {caption && <figcaption className="text-sm text-gray-500 text-center mt-2">{caption}</figcaption>}
</figure>
```

Component: `BlockWrapper` (handles reveal animation & spacing)
Props:
```
{
  children: React.ReactNode,
  className?: string,
  reveal?: boolean, // default true -- apply reveal on mount
}
```
- Add `data-reveal` attribute or the `reveal-block` class for compatibility with GSAP. Prefer a `useReveal` hook which toggles a CSS class or runs GSAP.

High-level components for each block type
-
- `SingleImageBlock` — props: `images: Array<{src, caption, alt}>`
  - Renders `BlockWrapper` > maps `ImageTile` vertically.

- `TwoImagesBlock` — props: same images array, renders grid with `grid grid-cols-1 sm:grid-cols-2 gap-4`.

- `ThreeImagesBlock` — `flex` + `flex-1` children.

- `FourImagesBlock` — `grid grid-cols-2 gap-4`, tile = `ImageTile` with `aspect-video` wrapper.

- `ImageTextBlock` — props: `image`, `texts`, `variant: 'left'|'right'|'portrait-left'|'portrait-right'`
  - Use `flex` with width fractions `w-3/4` / `w-1/4` or `w-1/2` for portrait.

- `TextBlock` — centered text with `max-w-2xl`.

Styling map (Tailwind translation)
-
Keep these class strings when migrating, so the visual output closely matches the current site.

Common wrappers and classes to apply in React:
- Block root: `reveal-block` + spacing utilities (e.g., `w-full`, `flex`, `grid`, `gap-2`/`gap-4`).
- Image wrapper: `aspect-video w-full overflow-hidden rounded-xl drop-shadow-lg`.
- Image: `w-full h-full object-cover object-center` or `object-cover`.
- Caption: `text-sm text-gray-500 text-center mt-2` (or no `mt-2` if stacked in hero)
- Text paragraph: `text-md leading-relaxed text-gray-600 italic` or `text-lg leading-relaxed`.

Implementation notes & edge cases
-
- Portrait images currently use a fixed `h-[600px]`—make this responsive when migrating.
- `four-images` template contains `grid-cols-2 sm:grid-cols-2` which is redundant; use `grid grid-cols-2 gap-4` and add responsive variants only if needed.
- Some templates iterate `images` vs `images_with_captions` inconsistently; standardize the data shape passed to components: `Array<{src, alt, caption}>`.
- Ensure `uploaded_assets` route in the server maps to a public base URL; in React, simply use the `src` returned by the backend (absolute or relative path). If you plan to fetch JSON for a page, ensure `src` values match the client path.
- Videos: the backend may transcode to `.mp4`. The templates use `video/webm` in the source type — keep the `<video>` element flexible and include fallback sources or let the server provide correct `mime`.

Examples (JSX)
-
Single image (hero):

```jsx
function SingleImageBlock({ images }) {
  return (
    <BlockWrapper className="w-full flex flex-col gap-2">
      {images.map(({src, alt, caption}) => (
        <div key={src} className="overflow-hidden rounded-xl drop-shadow-lg">
          <img src={src} alt={alt ?? ''} className="w-full object-cover" />
          {caption && <figcaption className="text-sm text-gray-500 text-center">{caption}</figcaption>}
        </div>
      ))}
    </BlockWrapper>
  )
}
```

Two-image grid:

```jsx
function TwoImagesBlock({ images }) {
  return (
    <BlockWrapper className="grid grid-cols-1 sm:grid-cols-2 gap-4">
      {images.map(i => (
        <figure key={i.src} className="aspect-video w-full overflow-hidden rounded-xl drop-shadow-lg">
          <img src={i.src} alt={i.alt ?? ''} className="h-full w-full object-cover" />
          {i.caption && <figcaption className="text-sm text-gray-500 text-center mt-2">{i.caption}</figcaption>}
        </figure>
      ))}
    </BlockWrapper>
  )
}
```

On animation / reveal in React
-
- Option A: Keep using GSAP. Add `reveal-block` to root nodes and initialize GSAP in a top-level `useEffect` (similar to current `project.js`). Be careful to register `ScrollTrigger` and clean up on unmount.
- Option B: Implement a reusable `useReveal` hook that uses `IntersectionObserver` to toggle a `data-visible` class. CSS transitions can animate opacity/translate.

Data shape
-
Recommend a normalized data shape for all blocks so server-to-client conversion is trivial:
```
{
  type: 'two-images' | 'single-image' | 'text' | ...,
  images?: [{ src, alt?, caption? }],
  videos?: [{ src, caption? }],
  texts?: [string],
}
```

Migration checklist
-
- Standardize image/video arrays to `[{src, alt, caption}]`.
- Implement primitive components: `ImageTile`, `VideoTile`, `TextBlock`, `BlockWrapper`.
- Implement the high-level block components (SingleImageBlock, TwoImagesBlock, etc.) mapping to the classes above.
- Replace server-side reveal animation with a client-side hook or keep GSAP and initialize it in React.
- Ensure captions use `<figcaption>` and images have `alt` text.
- Make portrait block heights responsive; remove hard-coded `h-[600px]` or make it `md:h-[600px]` with smaller breakpoints.

Appendix: quick class reference
-
- image wrapper: `overflow-hidden rounded-xl drop-shadow-lg`
- image: `w-full h-full object-cover object-center`
- caption: `text-sm text-gray-500 text-center` (+`mt-2`)
- text body: `text-md leading-relaxed text-gray-600 italic` or `text-lg leading-relaxed`
- common block root: `reveal-block` plus either `flex`, `grid`, `w-full`, `gap-#` classes.

References in repo
-
- reveal animation: `app/static/js/project.js`
- block templates: `app/templates/blocks/` (various files)
- Tailwind config: `tailwind.config.js`


End of specification.
