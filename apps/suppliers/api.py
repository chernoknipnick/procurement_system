from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from django.shortcuts import get_object_or_404

from apps.suppliers.models import Supplier, SupplierScore
from apps.suppliers.services import SupplierParserService
from apps.suppliers.tasks import parse_supplier_by_inn, parse_supplier_by_name
from .serializers import SupplierSerializer, SupplierScoreSerializer


class SupplierViewSet(viewsets.ModelViewSet):
    queryset = Supplier.objects.select_related('score')
    serializer_class = SupplierSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=False, methods=['post'], url_path='parse-by-inn')
    def parse_by_inn(self, request):
        """Парсить поставщика по ИНН (асинхронно через Celery)."""
        inn = request.data.get('inn', '').strip()

        if not inn or len(inn) not in (10, 12) or not inn.isdigit():
            return Response(
                {'error': 'ИНН должен быть 10 или 12 цифр'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Запустить асинхронную задачу
        task = parse_supplier_by_inn.delay(inn)

        return Response(
            {
                'status': 'queued',
                'message': f'Парсинг ИНН {inn} поставлен в очередь',
                'task_id': task.id,
            },
            status=status.HTTP_202_ACCEPTED
        )

    @action(detail=False, methods=['post'], url_path='parse-by-name')
    def parse_by_name(self, request):
        """Поиск поставщиков по названию (асинхронно через Celery)."""
        name = request.data.get('name', '').strip()

        if not name or len(name) < 3:
            return Response(
                {'error': 'Название должно быть не менее 3 символов'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Запустить асинхронную задачу поиска
        task = parse_supplier_by_name.delay(name)

        return Response(
            {
                'status': 'queued',
                'message': f'Поиск по названию "{name}" поставлен в очередь',
                'task_id': task.id,
            },
            status=status.HTTP_202_ACCEPTED
        )

    @action(detail=True, methods=['post'], url_path='refresh-score')
    def refresh_score(self, request, pk=None):
        """Пересчитать скоринг для поставщика."""
        supplier = self.get_object()

        try:
            from apps.suppliers.scoring import update_supplier_score
            score = update_supplier_score(supplier)

            serializer = SupplierScoreSerializer(score)
            return Response(
                {
                    'status': 'success',
                    'message': f'Скоринг поставщика {supplier.name} пересчитан',
                    'score': serializer.data,
                },
                status=status.HTTP_200_OK
            )
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )

    @action(detail=False, methods=['post'], url_path='parse-sync')
    def parse_sync(self, request):
        """Парсить поставщика синхронно (не рекомендуется, используйте async)."""
        inn = request.data.get('inn', '').strip()

        if not inn or len(inn) not in (10, 12) or not inn.isdigit():
            return Response(
                {'error': 'ИНН должен быть 10 или 12 цифр'},
                status=status.HTTP_400_BAD_REQUEST
            )

        try:
            service = SupplierParserService()
            result = service.parse_by_inn(inn)

            if result['status'] == 'success':
                supplier = Supplier.objects.get(id=result['supplier_id'])
                serializer = SupplierSerializer(supplier)
                return Response(
                    {
                        'status': 'success',
                        'supplier': serializer.data,
                        'score': result.get('score'),
                    },
                    status=status.HTTP_200_OK
                )
            elif result['status'] == 'exists':
                return Response(result, status=status.HTTP_200_OK)
            else:
                return Response(
                    result,
                    status=status.HTTP_400_BAD_REQUEST
                )

        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR
            )
