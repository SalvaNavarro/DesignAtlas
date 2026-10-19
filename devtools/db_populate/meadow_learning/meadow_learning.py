"""Fictional Design Atlas project; images are AI generated."""
from pathlib import Path

from devtools.db_populate.db_util import (
    get_image_file_tuple, get_seed_user_id, get_seed_category_id,
)

BASE_DIR = Path(__file__).resolve().parent

data = {
    'project_select': 'new',
    'code': 'DEMO0011',
    'name': 'Meadow Learning Centre',
    'year': '2024',
    'confidential': 'false',
    'task_name': 'Meadow Learning Centre',
    'task_year': '2024',
    'visibility_id': '1',
    'category_id': str(get_seed_category_id('Education')),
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
    'blocks[2][blockType]': 'one-image-one-text-left',
    'blocks[2][images][0][index]': '0',
    'blocks[2][images][0][caption]': 'Arrival and approach.',
    'blocks[2][images][0][file]': get_image_file_tuple('02.webp', BASE_DIR),
    'blocks[2][texts][0][id]': '0',
    'blocks[2][texts][0][content]': (BASE_DIR / '02.txt').read_text(encoding="utf-8"),
    'blocks[3][blockID]': '3',
    'blocks[3][blockType]': 'two-images',
    'blocks[3][images][0][index]': '0',
    'blocks[3][images][0][caption]': 'The main shared space.',
    'blocks[3][images][0][file]': get_image_file_tuple('03.webp', BASE_DIR),
    'blocks[3][images][1][index]': '1',
    'blocks[3][images][1][caption]': 'Building and landscape from above.',
    'blocks[3][images][1][file]': get_image_file_tuple('04.webp', BASE_DIR),
    'blocks[4][blockID]': '4',
    'blocks[4][blockType]': 'one-image-one-text-portrait-right',
    'blocks[4][images][0][index]': '0',
    'blocks[4][images][0][caption]': 'Material and facade detail.',
    'blocks[4][images][0][file]': get_image_file_tuple('05.webp', BASE_DIR),
    'blocks[4][texts][0][id]': '0',
    'blocks[4][texts][0][content]': 'Light and texture give the entrance its character.',
}
