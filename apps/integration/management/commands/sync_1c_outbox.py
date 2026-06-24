from django.core.management.base import BaseCommand
from apps.integration.tasks import process_outbox


class Command(BaseCommand):
    help = 'Отправить ожидающие сообщения из очереди обмена в 1С (синхронно)'

    def add_arguments(self, parser):
        parser.add_argument('--batch', type=int, default=50)

    def handle(self, *args, **opts):
        result = process_outbox(batch_size=opts['batch'])
        self.stdout.write(self.style.SUCCESS(f'Готово: {result}'))
