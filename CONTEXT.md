# Design Atlas

Design Atlas is a project and task publishing application for architectural projects. Its RAG prototype retrieves over the migrated content model and rolls results back up to projects for the browser experience.

## Language

**RAG Prototype**:
A retrieval augmented generation path that searches indexed Design Atlas content, returns citations, and rolls cited tasks up to ordered project IDs for the project grid.
_Avoid_: Chatbot, search box

**Migrated Content Model**:
The current SQL content model made from `Project`, `Task`, `Block`, `Text`, `Image`, and `Video` records. RAG indexing uses this model as its source of truth.
_Avoid_: Project summary model, legacy summary model

**Content Chunk**:
A stable, searchable unit derived from one item in the migrated content model, with enough metadata to reconstruct the task and project it came from.
_Avoid_: Summary chunk, document fragment

**Keyword Retrieval**:
A deterministic retrieval path that searches Production Task content without using Azure AI Search or AI-generated embeddings.
_Avoid_: Local search, local RAG, basic search

**Keyword Retrieval Fallback**:
An opt-in RAG Prototype behavior where Keyword Retrieval is used only when the primary Azure retrieval path is unavailable.
_Avoid_: Local fallback, silent fallback, server fallback

**Project Rollup**:
The response behavior where ranked content citations are deduplicated into ordered project IDs so the frontend can update project thumbnails by retrieval relevance.
_Avoid_: Project parsing, result grouping

**Production Task**:
A task that has been published into the live migrated content model and is visible through the normal project/task experience.
_Avoid_: Live draft, published draft

**Draft**:
Saved editorial work for creating a new task or editing an existing Production Task before publication. A Draft is not visible as live content until it is published.
_Avoid_: Temporary task, unpublished task, staging task

**Preview**:
A temporary rendering of Draft or loader form content used to inspect how the content will look before publication.
_Avoid_: Draft, published view

**Draft Media**:
Uploaded media attached to a Draft before publication. Draft Media is separate from production task media until the Draft is published.
_Avoid_: Production media, preview media

**Active Draft**:
A Draft that can still be edited and published. For editing an existing Production Task, there is at most one Active Draft for that Production Task.
_Avoid_: Open version, working copy

**Published Draft**:
A Draft that has already been promoted into a Production Task and is no longer editable as a Draft.
_Avoid_: Live draft, completed form

**Discarded Draft**:
A Draft that was intentionally abandoned before publication and is no longer editable.
_Avoid_: Deleted draft, cancelled task

**Draft Publication**:
The act of promoting a Draft into a Production Task. Draft Publication is expected to succeed completely or leave the existing Production Task unchanged.
_Avoid_: Submit draft, save live

**RAG Refresh Needed**:
A post-publication condition where changed Production Task content should be re-indexed before RAG results can reflect it.
_Avoid_: Auto reindex, instant RAG sync

**Loader Entry Choice**:
The user's first editorial choice in the Content loader: create a new Draft, edit an existing Production Task, or open an existing Draft.
_Avoid_: Loader mode, form type

**Home Work Grid**:
The home page's edge-to-edge-feeling editorial grid of Production Tasks, led by a text-only `Latest Work` card and followed by visual task cards.
_Avoid_: Project grid, masonry grid

**Task Page**:
A bounded, ordered slice of Production Task cards returned for incremental browsing surfaces such as the Home Work Grid. Task Pages contain real Production Tasks only; they do not repeat already loaded cards to simulate more content.
_Avoid_: Fake page, duplicated batch, repeated grid

**Home Chat**:
The home-page question-and-answer view that pairs the RAG Prototype's answers with matching Production Tasks from the Home Work Grid. Users can return to their previous browsing view without discarding the conversation.
_Avoid_: Project chat, separate chat page

**RAG Tester**:
A production-authored, RAG-enabled test task whose disposable copies in local development and the development server support testing against the same authoritative content. Refreshing a copy replaces edits made to that copy.
_Avoid_: Independent RAG sample, bidirectional task sync
