"""
Унификация кодов номенклатуры к единому человекочитаемому формату МТР-NNN.

Все позиции приводятся к виду «МТР-001», «МТР-002», … — единый сквозной код
для обеих систем (Django и 1С). Позиции, уже имеющие код в формате МТР-NNN,
НЕ трогаются; остальным присваивается следующий свободный номер по порядку.

Только переименование поля code (не удаление данных). Идемпотентно.

После запуска выгрузите коды в 1С:  python manage.py push_master_to_1c

Запуск:  python manage.py unify_codes
"""
import re

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.nomenclature.models import Nomenclature

_PATTERN = re.compile(r'^МТР-(\d+)$')


class Command(BaseCommand):
    help = 'Привести коды номенклатуры к единому формату МТР-NNN.'

    @transaction.atomic
    def handle(self, *args, **opts):
        all_noms = list(Nomenclature.objects.all())

        # Максимальный уже занятый номер в формате МТР-NNN.
        used_numbers = []
        to_rename = []
        for n in all_noms:
            m = _PATTERN.match(n.code)
            if m:
                used_numbers.append(int(m.group(1)))
            else:
                to_rename.append(n)

        next_num = (max(used_numbers) + 1) if used_numbers else 1
        # Детерминированный порядок присвоения — по текущему коду.
        to_rename.sort(key=lambda n: n.code)

        renamed = 0
        for n in to_rename:
            new_code = f'МТР-{next_num:03d}'
            # На случай коллизии (вдруг код уже занят) — ищем следующий свободный.
            while Nomenclature.objects.filter(code=new_code).exclude(pk=n.pk).exists():
                next_num += 1
                new_code = f'МТР-{next_num:03d}'
            old = n.code
            n.code = new_code
            n.save(update_fields=['code'])
            self.stdout.write(f'  {old}  →  {new_code}  ({n.name[:40]})')
            renamed += 1
            next_num += 1

        if renamed:
            self.stdout.write(self.style.SUCCESS(
                f'Готово: унифицировано {renamed} кодов. Теперь выгрузите в 1С: '
                f'python manage.py push_master_to_1c'))
        else:
            self.stdout.write(self.style.SUCCESS('Все коды уже в формате МТР-NNN — менять нечего.'))
