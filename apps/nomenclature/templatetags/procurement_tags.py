from django import template

register = template.Library()

# Единицы измерения для которых нужно целое число
INTEGER_UNITS = {'шт', 'шт.', 'штук', 'ед', 'ед.', 'компл', 'компл.'}


@register.filter
def get_item(d, key):
    """Доступ к значению словаря по ключу в шаблоне: {{ mydict|get_item:key }}."""
    try:
        return d.get(key)
    except AttributeError:
        return None


def _space_thousands(text: str) -> str:
    """Заменяет запятую-разделитель тысяч из питоновского форматирования на пробел
    (неразрывный), как принято в русской типографике: 1 234 567."""
    return text.replace(',', ' ')


@register.filter
def smart_qty(value, unit=''):
    """
    Форматирует количество с учётом единицы измерения и разбивкой по тысячам:
    - шт/ед/компл → целое число (1 234, не 1234.0)
    - кг/м/л/пог.м → до 2 знаков
    """
    try:
        val = float(value)
    except (TypeError, ValueError):
        return value

    unit_clean = str(unit).strip().lower()
    if unit_clean in {u.lower() for u in INTEGER_UNITS}:
        return _space_thousands(f'{int(round(val)):,d}')
    else:
        # Дробные единицы (кг/м/л) — всегда ровно 2 знака для единообразия таблиц.
        return _space_thousands(f'{val:,.2f}')


@register.filter
def spaced(value, decimals=0):
    """Число с разбивкой по тысячам пробелом: {{ 323682407|spaced }} → 323 682 407.
    Второй аргумент — число знаков после запятой ({{ x|spaced:2 }})."""
    try:
        val = float(value)
    except (TypeError, ValueError):
        return value
    try:
        d = int(decimals)
    except (TypeError, ValueError):
        d = 0
    return _space_thousands(f'{val:,.{d}f}')
