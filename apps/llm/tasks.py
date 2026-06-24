"""
Генерация технического задания через Ollama (Celery task).
"""
import json
import logging
import time
from pathlib import Path

import httpx
from celery import shared_task
from django.conf import settings
from django.core.cache import cache

from .models import GeneratedDocument

logger = logging.getLogger(__name__)

# Ollama на этом стенде — один CPU-инстанс с одной загруженной моделью: запросы
# друг к другу выполняются по факту последовательно, а не параллельно. Если
# Celery запускает несколько generate_tz одновременно (например, ТЗ по всему
# плану сразу), второй запрос реально ждёт первый внутри Ollama, и совместное
# время легко превышает любой разумный httpx-таймаут. Поэтому здесь —
# распределённая блокировка через Redis: генерации выстраиваются в очередь.
_OLLAMA_LOCK_KEY = 'llm:ollama_generation_lock'
_OLLAMA_LOCK_TTL = 660  # чуть больше httpx-таймаута ниже, чтобы не протухала раньше времени
_OLLAMA_LOCK_WAIT = 1800  # макс. время ожидания своей очереди (30 мин)


def _acquire_ollama_lock() -> bool:
    deadline = time.time() + _OLLAMA_LOCK_WAIT
    while time.time() < deadline:
        if cache.add(_OLLAMA_LOCK_KEY, '1', _OLLAMA_LOCK_TTL):
            return True
        time.sleep(3)
    return False


def _release_ollama_lock():
    cache.delete(_OLLAMA_LOCK_KEY)

PROMPT_TEMPLATE = """Ты — эксперт по закупкам промышленного предприятия. Составь профессиональное техническое задание на закупку МТР/ПКИ.

ИСХОДНЫЕ ДАННЫЕ:
- Наименование: {name}
- Код МТР: {code}
- Группа: {group}
- Единица измерения: {unit}
- Требуемое количество: {qty} {unit}
- Максимальный срок поставки: {lead_time} календарных дней
- Место поставки: {delivery_place}
- Технические характеристики изделия: {description}
{supplier_block}{price_block}{gost_block}{special_block}
ТРЕБОВАНИЯ К ТЕКСТУ ТЗ:
- Конкретные числовые параметры (не «соответствовать документации», а реальные значения)
- Чёткие критерии приёмки
- Конкретные сроки и условия
- Язык: русский, деловой стиль

Составь ТЗ строго по следующей структуре (каждый раздел с заголовком и подпунктами):

1. НАИМЕНОВАНИЕ И НАЗНАЧЕНИЕ
2. ТЕХНИЧЕСКИЕ ТРЕБОВАНИЯ
3. ТРЕБОВАНИЯ К КАЧЕСТВУ И СЕРТИФИКАЦИИ
4. УСЛОВИЯ И СРОКИ ПОСТАВКИ
5. ТРЕБОВАНИЯ К УПАКОВКЕ И МАРКИРОВКЕ
6. ГАРАНТИЙНЫЕ ОБЯЗАТЕЛЬСТВА
7. ТРЕБОВАНИЯ К СОПРОВОДИТЕЛЬНОЙ ДОКУМЕНТАЦИИ

Начни сразу с раздела 1, без вводных фраз."""


def _build_prompt(doc: GeneratedDocument) -> str:
    nom = doc.nomenclature

    supplier_block = f'- Предполагаемый поставщик: {doc.supplier_name}\n' if doc.supplier_name else ''
    price_block    = f'- Ориентировочная цена: {doc.price} руб. за {nom.unit}\n' if doc.price else ''
    gost_block     = f'- Применяемые ГОСТ / НТД: {doc.gost_requirements}\n' if doc.gost_requirements else ''
    special_block  = f'- Особые требования: {doc.special_requirements}\n' if doc.special_requirements else ''

    prompt = PROMPT_TEMPLATE.format(
        name=nom.name,
        code=nom.code,
        group=nom.get_group_display(),
        unit=doc.unit or nom.unit,
        qty=doc.qty,
        lead_time=doc.lead_time,
        delivery_place=doc.delivery_place,
        description=nom.description or 'Стандартные технические характеристики согласно ГОСТ',
        supplier_block=supplier_block,
        price_block=price_block,
        gost_block=gost_block,
        special_block=special_block,
    )
    return prompt


def _generate_via_ollama(prompt: str) -> str:
    url = f'{settings.OLLAMA_URL}/api/generate'
    payload = {
        'model': settings.OLLAMA_MODEL,
        'prompt': prompt,
        'stream': False,
        'options': {
            'temperature': 0.2,
            'num_predict': 2000,
            'top_p': 0.9,
        },
    }
    # Генерация ~2000 токенов на CPU (без GPU) занимает до ~4-5 минут на запрос;
    # при параллельных задачах (несколько позиций плана одновременно) — дольше.
    with httpx.Client(timeout=600.0) as client:
        response = client.post(url, json=payload)
        response.raise_for_status()
        return response.json().get('response', '').strip()


def _save_docx(doc: GeneratedDocument) -> str:
    """Формирует профессиональный DOCX с нормальным форматированием."""
    from docx import Document
    from docx.shared import Pt, Cm, RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_ALIGN_VERTICAL

    document = Document()

    # Поля страницы
    section = document.sections[0]
    section.top_margin    = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin   = Cm(3)
    section.right_margin  = Cm(1.5)

    # Стиль Normal
    normal = document.styles['Normal']
    normal.font.name = 'Times New Roman'
    normal.font.size = Pt(12)

    # Заголовок документа
    title = document.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run('ТЕХНИЧЕСКОЕ ЗАДАНИЕ')
    run.bold = True
    run.font.size = Pt(14)
    run.font.name = 'Times New Roman'

    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run2 = subtitle.add_run(f'на закупку: {doc.nomenclature.name}')
    run2.bold = True
    run2.font.size = Pt(13)
    run2.font.name = 'Times New Roman'

    document.add_paragraph()  # отступ

    # Реквизиты (таблица)
    reqs_data = [
        ('Код МТР',            doc.nomenclature.code),
        ('Количество',         f'{doc.qty} {doc.unit or doc.nomenclature.unit}'),
        ('Срок поставки',      f'не более {doc.lead_time} календарных дней'),
        ('Место поставки',     doc.delivery_place),
    ]
    if doc.supplier_name:
        reqs_data.append(('Поставщик', doc.supplier_name))
    if doc.price:
        reqs_data.append(('Ориентир. цена', f'{doc.price} руб./{doc.nomenclature.unit}'))

    tbl = document.add_table(rows=len(reqs_data), cols=2)
    tbl.style = 'Table Grid'
    for i, (label, value) in enumerate(reqs_data):
        tbl.rows[i].cells[0].text = label
        tbl.rows[i].cells[1].text = value
        tbl.rows[i].cells[0].paragraphs[0].runs[0].bold = True
        tbl.columns[0].width = Cm(5)

    document.add_paragraph()  # отступ

    # Основной текст ТЗ
    for line in doc.generated_text.split('\n'):
        line = line.strip()
        if not line:
            document.add_paragraph()
            continue

        # Определяем заголовки разделов (1. НАЗВАНИЕ, 2. НАЗВАНИЕ и т.д.)
        is_heading = (
            len(line) > 2 and
            line[0].isdigit() and
            '.' in line[:3] and
            line.split('.', 1)[1].strip().isupper()
        )
        # Также ловим подзаголовки типа "1.1 " или "- "
        is_subheading = line.startswith(('1.', '2.', '3.', '4.', '5.', '6.', '7.')) and not is_heading

        if is_heading:
            p = document.add_paragraph()
            run = p.add_run(line)
            run.bold = True
            run.font.size = Pt(12)
            run.font.name = 'Times New Roman'
            p.paragraph_format.space_before = Pt(8)
        elif is_subheading:
            p = document.add_paragraph(line)
            p.paragraph_format.left_indent = Cm(0.5)
            p.runs[0].font.name = 'Times New Roman'
        else:
            p = document.add_paragraph(line)
            p.paragraph_format.left_indent = Cm(0.5) if line.startswith(('-', '•')) else Cm(0)
            if p.runs:
                p.runs[0].font.name = 'Times New Roman'

    # Подписи
    document.add_paragraph()
    document.add_paragraph()
    sign_table = document.add_table(rows=2, cols=2)
    sign_table.rows[0].cells[0].text = 'Составил:'
    sign_table.rows[0].cells[1].text = 'Утвердил:'
    sign_table.rows[1].cells[0].text = '________________  ____________'
    sign_table.rows[1].cells[1].text = '________________  ____________'

    # Сохраняем
    media_dir = Path(settings.MEDIA_ROOT) / 'generated_docs'
    media_dir.mkdir(parents=True, exist_ok=True)
    filename = f'tz_{doc.nomenclature.code}_{doc.pk}.docx'
    document.save(str(media_dir / filename))
    return f'generated_docs/{filename}'


@shared_task(bind=True, name='llm.generate_tz')
def generate_tz(self, document_id: int):
    logger.info('LLM generate_tz start: document_id=%s', document_id)
    try:
        doc = GeneratedDocument.objects.select_related('nomenclature').get(pk=document_id)
    except GeneratedDocument.DoesNotExist:
        return {'error': 'Document not found'}

    try:
        prompt = _build_prompt(doc)
        doc.prompt_text = prompt

        if not _acquire_ollama_lock():
            raise TimeoutError('Не удалось дождаться очереди генерации (Ollama занята >30 мин)')
        try:
            generated_text = _generate_via_ollama(prompt)
        finally:
            _release_ollama_lock()

        doc.generated_text = generated_text
        doc.docx_filename  = _save_docx(doc)
        doc.status         = GeneratedDocument.STATUS_DONE
        doc.save(update_fields=['prompt_text', 'generated_text', 'docx_filename', 'status'])

        logger.info('LLM done: document_id=%s, chars=%d', document_id, len(generated_text))
        return {'document_id': document_id, 'chars': len(generated_text)}

    except httpx.HTTPError as exc:
        logger.error('Ollama HTTP error: %s', exc)
        doc.status = GeneratedDocument.STATUS_ERROR
        doc.error_message = str(exc)
        doc.save(update_fields=['status', 'error_message'])
        raise self.retry(exc=exc, countdown=30, max_retries=3)

    except Exception as exc:
        logger.exception('LLM unexpected error: document_id=%s', document_id)
        doc.status = GeneratedDocument.STATUS_ERROR
        doc.error_message = str(exc)
        doc.save(update_fields=['status', 'error_message'])
        raise
