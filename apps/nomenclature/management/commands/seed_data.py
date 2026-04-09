"""
python manage.py seed_data
"""
import random
from decimal import Decimal
from datetime import date, timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone


class Command(BaseCommand):
    help = 'Заполнить БД синтетическими тестовыми данными'

    def handle(self, *args, **options):
        self.stdout.write('Создаём тестовые данные...')
        self._create_roles_and_users()
        self._create_nomenclature()
        self._create_suppliers()
        self._create_plans()
        self._create_forecasts()
        self.stdout.write(self.style.SUCCESS('\n✓ Тестовые данные созданы!'))
        self.stdout.write('Логины: admin/admin123  purchaser/test123  financier/test123  head/test123')

    def _create_roles_and_users(self):
        from apps.users.models import User, Role, UserRole
        self.stdout.write('  [1/5] Роли и пользователи...')
        roles = {}
        for name in ('purchaser', 'financier', 'head', 'admin'):
            r, _ = Role.objects.get_or_create(name=name, defaults={'permissions': {'name': name}})
            roles[name] = r

        users_data = [
            ('admin',     'admin@test.ru',     'admin123', 'Иван',    'Петров',    True,  True,  None),
            ('purchaser', 'purchaser@test.ru', 'test123',  'Алексей', 'Снабженцев',False, False, 'purchaser'),
            ('financier', 'financier@test.ru', 'test123',  'Мария',   'Финансова', False, False, 'financier'),
            ('head',      'head@test.ru',      'test123',  'Сергей',  'Руководов', False, False, 'head'),
            ('purchaser2','purchaser2@test.ru','test123',  'Дмитрий', 'Закупкин',  False, False, 'purchaser'),
        ]
        self.users = {}
        for uname, email, pwd, first, last, staff, superuser, role_name in users_data:
            u, created = User.objects.get_or_create(username=uname, defaults=dict(
                email=email, first_name=first, last_name=last,
                is_staff=staff, is_superuser=superuser))
            if created:
                u.set_password(pwd)
                u.save()
            self.users[uname] = u
            if role_name and not UserRole.objects.filter(user=u, role=roles[role_name]).exists():
                UserRole.objects.create(user=u, role=roles[role_name])

    def _create_nomenclature(self):
        from apps.nomenclature.models import Nomenclature
        self.stdout.write('  [2/5] Номенклатура (30 позиций)...')
        items = [
            # code, name, unit, group, norm, min_stock, storage_days, description
            ('МТР-001','Подшипник шариковый 6205','шт','component',2.0,50,730,'ГОСТ 8338-75, d=25мм, D=52мм, B=15мм'),
            ('МТР-002','Подшипник роликовый 7208','шт','component',1.5,30,730,'ГОСТ 333-79, конический'),
            ('МТР-003','Подшипник игольчатый HK2516','шт','component',1.0,20,730,'d=25мм, игольчатый'),
            ('МТР-004','Сталь листовая 09Г2С 8мм','кг','raw',15.0,500,365,'ГОСТ 19281-2014, хладостойкая'),
            ('МТР-005','Сталь листовая 09Г2С 12мм','кг','raw',10.0,300,365,'ГОСТ 19281-2014'),
            ('МТР-006','Сталь круглая 40Х ⌀50','м','raw',3.0,100,365,'ГОСТ 4543-2016'),
            ('МТР-007','Сталь круглая Ст45 ⌀30','м','raw',2.5,80,365,'ГОСТ 1050-2013'),
            ('МТР-008','Масло индустриальное И-20А','л','consumable',10.0,200,180,'ГОСТ 20799-88'),
            ('МТР-009','Масло трансмиссионное ТМ-5','л','consumable',5.0,100,180,'SAE 85W-90'),
            ('МТР-010','Уплотнение резиновое 50×3','шт','component',8.0,100,365,'NBR, температура до +120°С'),
            ('МТР-011','Уплотнение резиновое 80×4','шт','component',4.0,60,365,'NBR'),
            ('МТР-012','Болт М12×50 ГОСТ 7798','шт','consumable',50.0,500,1095,'кл.пр. 8.8, оцинк.'),
            ('МТР-013','Болт М16×60 ГОСТ 7798','шт','consumable',30.0,300,1095,'кл.пр. 8.8'),
            ('МТР-014','Гайка М12 ГОСТ 5915','шт','consumable',50.0,500,1095,'кл.пр. 8, оцинк.'),
            ('МТР-015','Гайка М16 ГОСТ 5915','шт','consumable',30.0,300,1095,'кл.пр. 8'),
            ('МТР-016','Электродвигатель АИР 90L4','шт','equipment',0.5,5,1825,'1,5 кВт, 1500 об/мин, IP54'),
            ('МТР-017','Электродвигатель АИР 112М4','шт','equipment',0.3,3,1825,'5,5 кВт, 1500 об/мин'),
            ('МТР-018','Редуктор червячный РЧУ-80','шт','equipment',0.3,3,1825,'передат. число i=20'),
            ('МТР-019','Редуктор цилиндрический Ц2-250','шт','equipment',0.2,2,1825,'i=12.5'),
            ('МТР-020','Муфта упругая МУВП 40','шт','component',1.0,10,730,'d=40мм, резиновые вкладыши'),
            ('МТР-021','Муфта зубчатая МЗ-3','шт','component',0.5,5,730,'крутящий момент 1000 Нм'),
            ('МТР-022','Фильтр масляный МФ-10','шт','consumable',4.0,20,365,'тонкость фильтрации 25 мкм'),
            ('МТР-023','Манометр МТП-100 (0-10 бар)','шт','component',2.0,15,730,'кл.точности 1.5'),
            ('МТР-024','Датчик давления МИДА-ДА','шт','component',1.0,8,730,'4-20мА, 0-16 бар'),
            ('МТР-025','Кабель ВВГ 3×2.5','м','consumable',20.0,100,365,'ГОСТ 16442-80'),
            ('МТР-026','Кабель КВВГнг 7×1.5','м','consumable',15.0,80,365,'контрольный'),
            ('МТР-027','Насос центробежный НЦ-25/30','шт','equipment',0.2,2,1825,'Q=25 м³/ч, H=30 м'),
            ('МТР-028','Насос шестерённый НШ-10','шт','equipment',0.3,3,1825,'рабочий объём 10 см³/об'),
            ('МТР-029','Клапан обратный 15кч9нж Ду50','шт','component',1.0,8,730,'PN16, нержавеющая сталь'),
            ('МТР-030','Клапан предохранительный 17нж14нж','шт','component',0.8,6,730,'Ду25, PN40'),
        ]
        self.nomenclature = {}
        for code, name, unit, group, norm, min_stock, storage, desc in items:
            obj, _ = Nomenclature.objects.get_or_create(code=code, defaults=dict(
                name=name, unit=unit, group=group,
                norm_per_unit=Decimal(str(norm)),
                min_stock=Decimal(str(min_stock)),
                storage_days=storage, description=desc, is_active=True))
            self.nomenclature[code] = obj

    def _create_suppliers(self):
        from apps.suppliers.models import Supplier, SupplierNomenclature
        from apps.suppliers.scoring import update_supplier_score
        self.stdout.write('  [3/5] Поставщики (8 компаний)...')

        suppliers_raw = [
            ('ООО «МеталлТрейд»','7701234567','1027700001234',
             'г. Москва, ул. Промышленная, 15','Тел.: +7-495-123-45-67',
             False,False,False,2, 12.5,85000, 850),
            ('ЗАО «ПодшипникСервис»','7809876543','1027800009876',
             'г. Санкт-Петербург, пр. Металлистов, 82','Тел.: +7-812-987-65-43',
             False,False,False,0, 8.3, 28000, 320),
            ('ООО «ТехКомплект»','6312345678','1026301234567',
             'г. Самара, ул. Победы, 44','Тел.: +7-846-234-56-78',
             False,False,False,1, 6.7, 15000, 210),
            ('ООО «ЭлектроМаш»','5008765432','1025000876543',
             'г. Подольск, ул. Машиностроителей, 9','Тел.: +7-496-876-54-32',
             False,False,False,0, 15.2,120000,1200),
            ('ООО «ГидравликПром»','7404321098','1027404321098',
             'г. Челябинск, пр. Ленина, 77','Тел.: +7-351-432-10-98',
             False,False,True, 3, 4.1, 9500,  95),
            ('ИП Сидоров А.В.','5001111222','304500111000022',
             'г. Подольск, ул. Заводская, 3','Тел.: +7-499-111-22-33',
             False,True, False,5, 1.2, 3500,  45),
            ('ООО «КабельСтрой»','7733456789','1027733456789',
             'г. Москва, Варшавское ш., 120','Тел.: +7-495-345-67-89',
             False,False,False,0, 9.8, 42000, 380),
            ('ООО «РисковыйПартнёр»','7700000001','1027700000001',
             'г. Москва, ул. Тестовая, 1','Тел.: +7-495-000-00-01',
             True, True, True, 15,0.5, 500,   10),
        ]
        self.suppliers = []
        for name,inn,ogrn,addr,contacts,rnp,fssp,tax,arb,age,revenue,emp in suppliers_raw:
            s, _ = Supplier.objects.get_or_create(inn=inn, defaults=dict(
                name=name, ogrn=ogrn, address=addr, contacts=contacts,
                rnp_flag=rnp, fssp_flag=fssp, tax_debt_flag=tax,
                arbitrage_count=arb, company_age_years=Decimal(str(age)),
                annual_revenue=Decimal(str(revenue)), employee_count=emp,
                risk_updated_at=timezone.now()))
            self.suppliers.append(s)

        # s_idx, code, price, min_batch, lead_days
        bindings = [
            (0,'МТР-004',85.50,100,14),(0,'МТР-005',78.00,100,14),(0,'МТР-006',320.00,10,21),
            (0,'МТР-007',280.00,10,21),(0,'МТР-012',4.20,200,7),(0,'МТР-013',6.80,200,7),
            (0,'МТР-014',3.80,200,7),(0,'МТР-015',5.90,200,7),(0,'МТР-025',45.00,50,10),
            (1,'МТР-001',380.00,10,10),(1,'МТР-002',520.00,5,14),(1,'МТР-003',290.00,10,10),
            (1,'МТР-010',18.50,50,7),(1,'МТР-011',25.00,30,7),(1,'МТР-020',1250.00,2,21),
            (1,'МТР-021',3800.00,1,30),(1,'МТР-029',4200.00,2,14),(1,'МТР-030',6500.00,2,21),
            (2,'МТР-008',92.00,20,3),(2,'МТР-009',110.00,20,3),(2,'МТР-022',450.00,5,5),
            (2,'МТР-023',2800.00,2,14),(2,'МТР-024',8500.00,1,21),(2,'МТР-012',4.80,100,5),
            (3,'МТР-016',18500.00,1,30),(3,'МТР-017',32000.00,1,45),(3,'МТР-018',24000.00,1,45),
            (3,'МТР-019',68000.00,1,60),(3,'МТР-020',1350.00,2,21),(3,'МТР-021',4100.00,1,30),
            (4,'МТР-027',42000.00,1,60),(4,'МТР-028',18000.00,1,30),(4,'МТР-029',4500.00,2,21),
            (4,'МТР-030',7200.00,2,21),(4,'МТР-023',3100.00,2,14),(4,'МТР-024',9200.00,1,21),
            (5,'МТР-008',98.00,10,3),(5,'МТР-009',115.00,10,3),(5,'МТР-012',5.10,50,5),
            (6,'МТР-025',42.00,100,7),(6,'МТР-026',38.00,100,7),
            (7,'МТР-001',320.00,5,7),(7,'МТР-004',72.00,50,7),
        ]
        for s_idx, code, price, min_batch, lead in bindings:
            SupplierNomenclature.objects.get_or_create(
                supplier=self.suppliers[s_idx], nomenclature=self.nomenclature[code],
                defaults=dict(price=Decimal(str(price)),
                              min_batch=Decimal(str(min_batch)),
                              lead_time_days=lead))

        all_s = list(Supplier.objects.prefetch_related('nomenclatures').all())
        for s in all_s:
            update_supplier_score(s, all_suppliers=all_s)

    def _create_plans(self):
        from apps.planning.models import PurchasePlan, PurchasePlanItem
        from apps.requests.models import PurchaseRequest, PurchaseRequestItem, RequestStatusLog
        from apps.suppliers.models import SupplierNomenclature

        self.stdout.write('  [4/5] Планы закупок, MRP и заявки...')
        purchaser  = self.users['purchaser']
        purchaser2 = self.users['purchaser2']
        financier  = self.users['financier']
        head       = self.users['head']

        # ── ПЛАН 1: апрель 2026, рассчитан ──────────────────────────────
        plan1, _ = PurchasePlan.objects.get_or_create(
            period_start=date(2026,4,1), period_end=date(2026,4,30),
            defaults=dict(status='calculated', created_by=purchaser))
        plan1_data = [
            ('МТР-001',120,30,0),('МТР-002',60,10,0),('МТР-004',800,150,50),
            ('МТР-005',500,80,0),('МТР-008',60,10,0),('МТР-012',500,80,100),
            ('МТР-016',2,0,0),('МТР-020',5,1,0),('МТР-025',150,20,0),
            ('МТР-029',4,0,0),
        ]
        for code,D,S,O in plan1_data:
            nom = self.nomenclature[code]
            N   = Decimal(str(D-S-O))
            SS  = Decimal(str(round(D*0.1,2)))
            ROP = N*Decimal('0.5')+SS
            qty = max(N+SS, Decimal('0'))
            best = SupplierNomenclature.objects.filter(
                nomenclature=nom, supplier__status='active'
            ).select_related('supplier__score').order_by('-supplier__score__f_score').first()
            PurchasePlanItem.objects.get_or_create(plan=plan1, nomenclature=nom, defaults=dict(
                D_i=D,S_i=S,O_i=O,N_i=N,SS_i=SS,ROP_i=ROP,qty_to_order=qty,
                order_date=date(2026,3,18),
                recommended_supplier=best.supplier if best else None))

        # ── ПЛАН 2: март 2026, утверждён ────────────────────────────────
        plan2, _ = PurchasePlan.objects.get_or_create(
            period_start=date(2026,3,1), period_end=date(2026,3,31),
            defaults=dict(status='approved', created_by=purchaser))
        plan2_data = [
            ('МТР-003',80,15,0),('МТР-006',90,20,0),('МТР-010',200,40,0),
            ('МТР-013',300,50,0),('МТР-017',1,0,0),('МТР-022',30,5,0),
            ('МТР-026',120,10,0),
        ]
        for code,D,S,O in plan2_data:
            nom = self.nomenclature[code]
            N   = Decimal(str(D-S-O))
            SS  = Decimal(str(round(D*0.1,2)))
            ROP = N*Decimal('0.5')+SS
            qty = max(N+SS, Decimal('0'))
            best = SupplierNomenclature.objects.filter(
                nomenclature=nom, supplier__status='active'
            ).select_related('supplier__score').order_by('-supplier__score__f_score').first()
            PurchasePlanItem.objects.get_or_create(plan=plan2, nomenclature=nom, defaults=dict(
                D_i=D,S_i=S,O_i=O,N_i=N,SS_i=SS,ROP_i=ROP,qty_to_order=qty,
                order_date=date(2026,2,10),
                recommended_supplier=best.supplier if best else None))

        # ── ПЛАН 3: май 2026, черновик ───────────────────────────────────
        PurchasePlan.objects.get_or_create(
            period_start=date(2026,5,1), period_end=date(2026,5,31),
            defaults=dict(status='draft', created_by=purchaser2))

        # ── ЗАЯВКА 1: утверждена ─────────────────────────────────────────
        req1, created = PurchaseRequest.objects.get_or_create(
            plan=plan1, initiator=purchaser,
            defaults=dict(status='approved', approver=head))
        if created:
            for code,qty,s_idx,price,lead in [
                ('МТР-001',90,1,380.00,10),('МТР-004',600,0,85.50,14),
                ('МТР-012',320,0,4.20,7),('МТР-025',130,6,42.00,7)]:
                PurchaseRequestItem.objects.create(
                    request=req1, nomenclature=self.nomenclature[code],
                    qty=Decimal(str(qty)), supplier=self.suppliers[s_idx],
                    price=Decimal(str(price)), lead_time_days=lead)
            for old,new,user,comment,days_ago in [
                ('','draft',purchaser,'Создана из MRP-плана',8),
                ('draft','pending_finance',purchaser,'На согласование',6),
                ('pending_finance','pending_head',financier,'Бюджет ОК',4),
                ('pending_head','approved',head,'Утверждаю',2)]:
                RequestStatusLog.objects.create(
                    request=req1,user=user,old_status=old,new_status=new,comment=comment,
                    created_at=timezone.now()-timedelta(days=days_ago))

        # ── ЗАЯВКА 2: на согласовании у финансиста ───────────────────────
        req2, created = PurchaseRequest.objects.get_or_create(
            plan=None, initiator=purchaser2, status='pending_finance',
            defaults=dict(approver=None))
        if created:
            for code,qty,s_idx,price,lead in [
                ('МТР-016',2,3,18500.00,30),('МТР-017',1,3,32000.00,45)]:
                PurchaseRequestItem.objects.create(
                    request=req2, nomenclature=self.nomenclature[code],
                    qty=Decimal(str(qty)), supplier=self.suppliers[s_idx],
                    price=Decimal(str(price)), lead_time_days=lead)
            for old,new,user,comment in [
                ('','draft',purchaser2,'Создана вручную'),
                ('draft','pending_finance',purchaser2,'Отправлена')]:
                RequestStatusLog.objects.create(
                    request=req2,user=user,old_status=old,new_status=new,comment=comment)

        # ── ЗАЯВКА 3: на утверждении у руководителя ──────────────────────
        req3, created = PurchaseRequest.objects.get_or_create(
            plan=plan2, initiator=purchaser, status='pending_head',
            defaults=dict(approver=None))
        if created:
            for code,qty,s_idx,price,lead in [
                ('МТР-003',65,1,290.00,10),('МТР-010',160,1,18.50,7),
                ('МТР-022',25,2,450.00,5)]:
                PurchaseRequestItem.objects.create(
                    request=req3, nomenclature=self.nomenclature[code],
                    qty=Decimal(str(qty)), supplier=self.suppliers[s_idx],
                    price=Decimal(str(price)), lead_time_days=lead)
            for old,new,user,comment,days_ago in [
                ('','draft',purchaser,'Из плана марта',10),
                ('draft','pending_finance',purchaser,'На согласование',8),
                ('pending_finance','pending_head',financier,'Бюджет утверждён',5)]:
                RequestStatusLog.objects.create(
                    request=req3,user=user,old_status=old,new_status=new,comment=comment,
                    created_at=timezone.now()-timedelta(days=days_ago))

        # ── ЗАЯВКА 4: отклонена ───────────────────────────────────────────
        req4, created = PurchaseRequest.objects.get_or_create(
            plan=None, initiator=purchaser2, status='rejected',
            defaults=dict(reject_reason='Превышен бюджет квартала. Перенести на Q3 2026.'))
        if created:
            PurchaseRequestItem.objects.create(
                request=req4, nomenclature=self.nomenclature['МТР-019'],
                qty=Decimal('1'), supplier=self.suppliers[3],
                price=Decimal('68000.00'), lead_time_days=60)
            for old,new,user,comment,days_ago in [
                ('','draft',purchaser2,'Создана',15),
                ('draft','pending_finance',purchaser2,'На согласование',12),
                ('pending_finance','rejected',financier,
                 'Превышен бюджет квартала. Перенести на Q3 2026.',10)]:
                RequestStatusLog.objects.create(
                    request=req4,user=user,old_status=old,new_status=new,comment=comment,
                    created_at=timezone.now()-timedelta(days=days_ago))

        # ── ЗАЯВКА 5: черновик ────────────────────────────────────────────
        req5, created = PurchaseRequest.objects.get_or_create(
            plan=None, initiator=purchaser, status='draft',
            defaults=dict(approver=None))
        if created:
            for code,qty,s_idx,price,lead in [
                ('МТР-027',1,4,42000.00,60),('МТР-028',2,4,18000.00,30)]:
                PurchaseRequestItem.objects.create(
                    request=req5, nomenclature=self.nomenclature[code],
                    qty=Decimal(str(qty)), supplier=self.suppliers[s_idx],
                    price=Decimal(str(price)), lead_time_days=lead)
            RequestStatusLog.objects.create(
                request=req5, user=purchaser,
                old_status='', new_status='draft', comment='Черновик')

    def _create_forecasts(self):
        from apps.forecasting.models import ForecastResult
        self.stdout.write('  [5/5] Прогнозы (6 позиций)...')
        base = date(2026, 5, 1)
        forecasts = [
            ('МТР-001', Decimal('8.3'),
             [118,122,119,125,130,128,132,127,135,140,138,142]),
            ('МТР-004', Decimal('12.7'),
             [780,810,795,830,850,820,865,840,870,890,855,900]),
            ('МТР-008', Decimal('6.1'),
             [58,61,63,65,62,67,64,68,70,66,72,69]),
            ('МТР-012', Decimal('9.4'),
             [480,495,510,490,520,505,515,530,498,525,540,510]),
            ('МТР-016', Decimal('15.2'),
             [2,3,2,2,3,2,3,2,3,3,2,3]),
            ('МТР-025', Decimal('7.8'),
             [145,152,148,155,160,157,163,158,165,170,162,168]),
        ]
        for code, mape, trend in forecasts:
            nom = self.nomenclature[code]
            for horizon in (6, 12):
                vals = trend[:horizon]
                forecast = [{'ds': str(base + timedelta(days=30*i)), 'value': float(v)}
                            for i, v in enumerate(vals)]
                ci_lower = [{'ds': p['ds'], 'value': round(p['value']*0.85, 1)} for p in forecast]
                ci_upper = [{'ds': p['ds'], 'value': round(p['value']*1.15, 1)} for p in forecast]
                ForecastResult.objects.get_or_create(
                    nomenclature=nom, horizon_months=horizon,
                    defaults=dict(forecast_json=forecast,
                                  ci_lower_json=ci_lower,
                                  ci_upper_json=ci_upper,
                                  mape=mape))
