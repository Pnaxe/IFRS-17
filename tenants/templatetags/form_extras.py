from django import template
from django.forms import CheckboxInput, RadioSelect, Select, Textarea

register = template.Library()

@register.filter
def is_checkbox(field):
    return isinstance(field.field.widget, CheckboxInput)

@register.filter
def is_radioselect(field):
    return isinstance(field.field.widget, RadioSelect)

@register.filter
def is_select(field):
    return isinstance(field.field.widget, Select)

@register.filter
def is_textarea(field):
    return isinstance(field.field.widget, Textarea)
