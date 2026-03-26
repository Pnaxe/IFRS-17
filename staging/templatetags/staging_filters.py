"""
Custom template filters for staging app
"""
from django import template

register = template.Library()


@register.filter(name='abs')
def absolute_value(value):
    """
    Returns the absolute value of a number.
    Usage: {{ value|abs }}
    """
    try:
        return abs(float(value))
    except (ValueError, TypeError):
        return value
