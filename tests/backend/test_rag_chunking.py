"""Tests for RAG Content Chunk generation."""

from backend.extensions import db
from backend.models import Block, Category, Image, Project, Task, Text, Video, Visibility
from backend.services.rag.chunking import CHUNK_OVERLAP, CHUNK_SIZE, build_keyword_retrieval_chunks, build_rag_chunks

def test_rag_chunks_use_stable_rich_ids_and_source_metadata(app):
    """Content Chunks should identify their migrated content source directly."""

    _seed_content(app)

    with app.app_context():
        first = build_rag_chunks()
        second = build_rag_chunks()

    first_ids = [chunk.chunk_id for chunk in first]
    second_ids = [chunk.chunk_id for chunk in second]

    assert first_ids == second_ids
    assert "0888_2_7_text_3_0000" in first_ids
    assert "0888_2_7_image_caption_b_0000" in first_ids
    assert "0888_2_7_video_caption_4_0000" in first_ids

    text_chunk = next(chunk for chunk in first if chunk.content_type == "text")
    assert text_chunk.project_id == "0888"
    assert text_chunk.task_no == 2
    assert text_chunk.project_name == "Design Atlas"
    assert text_chunk.task_name == "Swarm Structures"
    assert text_chunk.source_uri == "/tasks/0888/2"

def test_rag_chunks_include_existing_captions_as_text_content(app):
    """Existing media captions should be searchable text chunks in this milestone."""

    _seed_content(app)

    with app.app_context():
        chunks = build_rag_chunks()

    by_type = {chunk.content_type: chunk.text for chunk in chunks}

    assert by_type["image_caption"] == "Image caption about deployable ribs."
    assert by_type["video_caption"] == "Video caption about assembly sequence."

def test_rag_chunks_exclude_tasks_not_enabled_for_rag(app):
    _seed_content(app, enable_rag=False)

    with app.app_context():
        assert build_rag_chunks() == []



def test_keyword_retrieval_chunks_include_tasks_not_enabled_for_azure_rag(app):
    """Keyword Retrieval intentionally searches broader Production Task content."""

    _seed_content(app, enable_rag=False)

    with app.app_context():
        chunks = build_keyword_retrieval_chunks()

    assert any(chunk.task_name == "Swarm Structures" for chunk in chunks)
    assert any(chunk.text == "Robotic swarms assemble lightweight structures." for chunk in chunks)

def test_keyword_retrieval_chunks_exclude_deleted_tasks(app):
    """Keyword Retrieval should not surface removed Production Tasks."""

    _seed_content(app, deleted=True)

    with app.app_context():
        assert build_keyword_retrieval_chunks() == []

def test_rag_chunks_use_expected_size_and_overlap(app):
    """Long content should split into 800-character chunks with 80-character overlap."""

    _seed_content(app, text_content="a" * (CHUNK_SIZE + 20))

    with app.app_context():
        text_chunks = [
            chunk for chunk in build_rag_chunks() if chunk.content_type == "text"
        ]

    assert [len(chunk.text) for chunk in text_chunks] == [CHUNK_SIZE, CHUNK_OVERLAP + 20]
    assert text_chunks[0].text[-CHUNK_OVERLAP:] == text_chunks[1].text[:CHUNK_OVERLAP]


def _seed_content(app, text_content: str = "Robotic swarms assemble lightweight structures.", enable_rag: bool = True, deleted: bool = False) -> None:
    with app.app_context():
        category = Category(category_id=1, name="Research")
        visibility = Visibility(visibility_id=1, name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=2,
            task_year=2026,
            name="Swarm Structures",
            enable_rag=enable_rag,
        )
        block = Block(task=task, block_no=7, block_type="mixed")
        text = Text(block=block, text_no=3, content=text_content)
        image = Image(
            block=block,
            image_no="b",
            filename="01b.webp",
            caption="Image caption about deployable ribs.",
        )
        video = Video(
            block=block,
            video_no=4,
            filename="04.mp4",
            caption="Video caption about assembly sequence.",
        )

        if deleted:
            from datetime import datetime, timezone

            task.deleted_at = datetime.now(timezone.utc)

        db.session.add_all([category, visibility, project, task, block, text, image, video])
        db.session.commit()


def test_task_content_preserves_sparse_source_identities_for_citation_links(app):
    from backend.services.content_blocks import serialize_task_content

    _seed_content(app)
    with app.app_context():
        task = db.session.get(Task, ("0888", 2))
        content = serialize_task_content(task)[0]

    assert content["textAnchors"] == ["rag-block-7-text-3"]
    assert content["imagesWithCaptions"][0]["sourceAnchor"] == "rag-block-7-image_caption-b"
    assert content["videosWithCaptions"][0]["sourceAnchor"] == "rag-block-7-video_caption-4"
