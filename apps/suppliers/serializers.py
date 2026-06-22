from rest_framework import serializers
from .models import Supplier, SupplierScore, SupplierNomenclature


class SupplierScoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierScore
        fields = [
            'q_score', 'r_index', 'f_score',
            'v1', 'v2', 'v3', 'v4',
            'r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'r7', 'r8', 'r9',
            'calculated_at',
        ]
        read_only_fields = fields


class SupplierNomenclatureSerializer(serializers.ModelSerializer):
    nomenclature_name = serializers.CharField(source='nomenclature.name', read_only=True)

    class Meta:
        model = SupplierNomenclature
        fields = [
            'nomenclature', 'nomenclature_name',
            'price', 'min_batch', 'lead_time_days', 'max_qty',
        ]


class SupplierSerializer(serializers.ModelSerializer):
    score = SupplierScoreSerializer(read_only=True)
    nomenclatures = SupplierNomenclatureSerializer(many=True, read_only=True)
    is_blocked = serializers.SerializerMethodField()

    class Meta:
        model = Supplier
        fields = [
            'id', 'name', 'inn', 'ogrn', 'address', 'contacts', 'status',
            'rnp_flag', 'arbitrage_count', 'fssp_flag', 'tax_debt_flag',
            'employee_count', 'company_age_years', 'annual_revenue',
            'external_1c_ref', 'synced_at', 'risk_updated_at',
            'score', 'nomenclatures', 'is_blocked',
            'created_at', 'updated_at',
        ]
        read_only_fields = [
            'id', 'external_1c_ref', 'synced_at', 'risk_updated_at',
            'score', 'nomenclatures', 'is_blocked',
            'created_at', 'updated_at',
        ]

    def get_is_blocked(self, obj):
        return obj.is_blocked()
