---
status: accepted
---

# Use JSON Draft Snapshots With Staged Media

Design Atlas will model editorial work as Drafts that are distinct from Production Tasks and Previews. A Draft stores a JSON snapshot of the loader form state plus references to staged Draft Media; Draft Publication atomically promotes that snapshot into the migrated content model. This keeps the first editing workflow close to the loader form, avoids duplicating the production `Project` / `Task` / `Block` / `Text` / `Image` / `Video` tables for drafts, and leaves room for WordPress-style autosave and revisions later.

**Considered Options**

- Mirror the production content tables with normalized draft tables: rejected for the first version because it duplicates a large model before the edit workflow has proven itself.
- Store edit Drafts as patches: rejected because previewing and publishing patches is harder to reason about than promoting a full snapshot.
- Write draft media directly into production task folders: rejected because unfinished uploads should not appear as production media before publication.

**Consequences**

Preview should save the Draft first, then render from saved Draft state. Draft validation can allow incomplete editorial work, while Draft Publication enforces production validation. Physical cleanup of production media removed by edit Drafts is deferred to a later maintenance path.