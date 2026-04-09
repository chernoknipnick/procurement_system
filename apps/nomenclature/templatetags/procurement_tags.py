from django import template

register = template.Library()

# Единицы измерения для которых нужно целое число
INTEGER_UNITS = {'шт', 'шт.', 'штук', 'ед', 'ед.', 'компл', 'компл.'}


@register.filter
def smart_qty(value, unit=''):
    """
    Форматирует количество с учётом единицы измерения:
    - шт/ед/компл → целое число (76, не 76.76)
    - кг/м/л/пог.м → до 2 знаков без лишних нулей
    """
    try:
        val = float(value)
    except (TypeError, ValueError):
        return value

    unit_clean = str(unit).strip().lower()
    if unit_clean in {u.lower() for u in INTEGER_UNITS}:
        return str(int(round(val)))
    else:
        # Убираем лишние нули: 15.00 → 15, 15.50 → 15.5
        formatted = f'{val:.2f}'.rstrip('0').rstrip('.')
        return formatted
