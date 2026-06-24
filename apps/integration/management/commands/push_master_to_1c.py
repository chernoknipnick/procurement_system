"""
Выгрузка мастер-данных Django → 1С (полное зеркало справочников).

Отправляет всю номенклатуру и контрагентов в 1С. 1С создаёт/обновляет элементы
справочников (сопоставление по GUID, затем по коду/ИНН) и возвращает GUID-ы,
которые записываются обратно в external_1c_ref — так связь становится
идемпотентной в обе стороны.

Запуск:  python manage.py push_master_to_1c
"""
from django.core.management.base import BaseCommand

from apps.integration.client import OneCClient, OneCError
from apps.integration import services
from apps.integration.models import SyncLog, SyncDirection, SyncStatus


class Command(BaseCommand):
    help = 'Выгрузить номенклатуру и контрагентов из Django в 1С (зеркало мастер-данных).'

    def handle(self, *args, **opts):
        client = OneCClient()
        if not client.configured:
            self.stdout.write(self.style.ERROR('ONEC_BASE_URL не задан — обмен с 1С не настроен.'))
            return

        # --- Номенклатура ---
        nom_payload = services.build_master_nomenclature_payload()
        try:
            resp = client.push_master_nomenclature(nom_payload)
            updated = services.apply_nomenclature_refs(resp.get('items', []))
            SyncLog.objects.create(
                direction=SyncDirection.OUTBOUND, entity='nomenclature',
                status=SyncStatus.OK,
                message=f'Выгружено {len(nom_payload["items"])}, GUID записано {updated}',
            )
            self.stdout.write(self.style.SUCCESS(
                f'Номенклатура: отправлено {len(nom_payload["items"])}, GUID записано {updated}'))
        except OneCError as exc:
            SyncLog.objects.create(direction=SyncDirection.OUTBOUND, entity='nomenclature',
                                   status=SyncStatus.ERROR, message=str(exc))
            self.stdout.write(self.style.ERROR(f'Номенклатура: ошибка — {exc}'))

        # --- Контрагенты ---
        sup_payload = services.build_master_suppliers_payload()
        try:
            resp = client.push_master_suppliers(sup_payload)
            updated = services.apply_supplier_refs(resp.get('items', []))
            SyncLog.objects.create(
                direction=SyncDirection.OUTBOUND, entity='supplier',
                status=SyncStatus.OK,
                message=f'Выгружено {len(sup_payload["items"])}, GUID записано {updated}',
            )
            self.stdout.write(self.style.SUCCESS(
                f'Контрагенты: отправлено {len(sup_payload["items"])}, GUID записано {updated}'))
        except OneCError as exc:
            SyncLog.objects.create(direction=SyncDirection.OUTBOUND, entity='supplier',
                                   status=SyncStatus.ERROR, message=str(exc))
            self.stdout.write(self.style.ERROR(f'Контрагенты: ошибка — {exc}'))
