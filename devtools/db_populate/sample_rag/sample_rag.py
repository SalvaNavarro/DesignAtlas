from pathlib import Path

from devtools.db_populate.db_util import get_image_file_tuple, get_seed_user_id


BASE_DIR = Path(__file__).resolve().parent


data = {
    "project_select": "new",
    "code": "9999",
    "name": "Development",
    "year": "2026",
    "confidential": "false",
    "task_name": "RAG Tester",
    "task_year": "2026",
    "visibility_id": "1",
    "category_id": "6",
    "enable_rag": True,
    "person_ids": str(get_seed_user_id()),

    "thumbnail": get_image_file_tuple("01.webp", BASE_DIR),

        # --- BLOCKS (amended to match the attached folder contents) ---

    "blocks[0][blockID]": "0",
    "blocks[0][blockType]": "single-text",
    "blocks[0][texts][0][id]": "0",
    "blocks[0][texts][0][content]": (BASE_DIR / "00.txt").read_text(encoding="utf-8"),

    "blocks[1][blockID]": "1",
    "blocks[1][blockType]": "single-image",
    "blocks[1][images][0][index]": "0",
    "blocks[1][images][0][caption]": "The Gherkin on the cityscape.",
    "blocks[1][images][0][file]": get_image_file_tuple("01.webp", BASE_DIR),

}

