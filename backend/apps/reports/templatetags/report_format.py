from django import template

register = template.Library()


@register.filter
def rate(value) -> str:
    return "–" if value is None else f"{value}%"


@register.filter
def duration(seconds) -> str:
    if not seconds:
        return "–"
    hours, minutes = divmod(round(seconds / 60), 60)
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"
