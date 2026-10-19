"""Tests for offline RAG ingestion document shaping."""

from backend.extensions import db
from backend.models import Block, Category, Image, Project, Task, Text, Visibility
from backend.services.rag.ingestion import build_index_documents


def test_rag_index_documents_include_project_task_and_search_metadata(app):
    """Azure documents should carry the metadata needed for citations and rollup."""

    _seed_content(app)

    with app.app_context():
        documents = build_index_documents()

    text_document = next(document for document in documents if document["content_type"] == "text")

    assert text_document == {
        "id": "0888_5_2_text_1_0000",
        "project_id": "0888",
        "task_no": 5,
        "project_name": "Design Atlas",
        "task_name": "Deployable Habitat",
        "category_id": 7,
        "content_type": "text",
        "chunk_text": "Regolith structures can be assembled by autonomous systems.",
        "source_uri": "/tasks/0888/5",
        "asset_uri": None,
        "updated_at": None,
    }


def test_rag_index_documents_represent_existing_captions_as_text_content(app):
    """Caption documents should stay text-searchable without direct image retrieval."""

    _seed_content(app)

    with app.app_context():
        documents = build_index_documents()

    caption_document = next(
        document for document in documents if document["content_type"] == "image_caption"
    )

    assert caption_document["id"] == "0888_5_2_image_caption_a_0000"
    assert caption_document["chunk_text"] == "A deployable rib structure on site."
    assert caption_document["asset_uri"] == (
        "/assets/0888_Design_Atlas/005_Deployable_Habitat/rib.webp"
    )


def _seed_content(app) -> None:
    with app.app_context():
        category = Category(category_id=7, name="Research")
        visibility = Visibility(visibility_id=1, name="Internal")
        project = Project(project_id="0888", name="Design Atlas", year=2026)
        task = Task(
            project=project,
            category=category,
            visibility=visibility,
            task_no=5,
            task_year=2026,
            name="Deployable Habitat",
            enable_rag=True,
        )
        block = Block(task=task, block_no=2, block_type="mixed")
        text = Text(
            block=block,
            text_no=1,
            content="Regolith structures can be assembled by autonomous systems.",
        )
        image = Image(
            block=block,
            image_no="a",
            filename="rib.webp",
            caption="A deployable rib structure on site.",
        )

        db.session.add_all([category, visibility, project, task, block, text, image])
        db.session.commit()
