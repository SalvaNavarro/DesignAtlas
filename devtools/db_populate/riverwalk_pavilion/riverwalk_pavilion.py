"""Fictional Design Atlas project; images are AI generated."""
from pathlib import Path

from devtools.db_populate.db_util import (
    get_image_file_tuple, get_seed_user_id, get_seed_category_id,
)

BASE_DIR = Path(__file__).resolve().parent

data = {
    'project_select': 'new',
    'code': 'DEMO0009',
    'name': 'Riverwalk Pavilion',
    'year': '2026',
    'confidential': 'false',
    'task_name': 'Riverwalk Pavilion',
    'task_year': '2026',
    'visibility_id': '1',
    'category_id': str(get_seed_category_id('Landscape')),
    'enable_rag': False,
    'person_ids': str(get_seed_user_id()),
    'thumbnail': get_image_file_tuple('01.webp', BASE_DIR),
    'blocks[0][blockID]': '0',
    'blocks[0][blockType]': 'single-text',
    'blocks[0][texts][0][id]': '0',
    'blocks[0][texts][0][content]': (BASE_DIR / '00.txt').read_text(encoding="utf-8"),
    'blocks[1][blockID]': '1',
    'blocks[1][blockType]': 'single-image',
    'blocks[1][images][0][index]': '0',
    'blocks[1][images][0][caption]': 'Setting and overall form.',
    'blocks[1][images][0][file]': get_image_file_tuple('01.webp', BASE_DIR),
    'blocks[2][blockID]': '2',
    'blocks[2][blockType]': 'single-text',
    'blocks[2][texts][0][id]': '0',
    'blocks[2][texts][0][content]': (BASE_DIR / '02.txt').read_text(encoding="utf-8"),
    'blocks[3][blockID]': '3',
    'blocks[3][blockType]': 'four-images',
    'blocks[3][images][0][index]': '0',
    'blocks[3][images][0][caption]': 'Arrival and approach.',
    'blocks[3][images][0][file]': get_image_file_tuple('02.webp', BASE_DIR),
    'blocks[3][images][1][index]': '1',
    'blocks[3][images][1][caption]': 'The main shared space.',
    'blocks[3][images][1][file]': get_image_file_tuple('03.webp', BASE_DIR),
    'blocks[3][images][2][index]': '2',
    'blocks[3][images][2][caption]': 'Building and landscape from above.',
    'blocks[3][images][2][file]': get_image_file_tuple('04.webp', BASE_DIR),
    'blocks[3][images][3][index]': '3',
    'blocks[3][images][3][caption]': 'Material and facade detail.',
    'blocks[3][images][3][file]': get_image_file_tuple('05.webp', BASE_DIR),
}
