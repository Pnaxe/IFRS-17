import random

from django import template
from django.urls import reverse

register = template.Library()
colors = [
    'bg-red-500 focus:ring-bg-red-500',
    'bg-orange-500 focus:ring-orange-500',
    'bg-yellow-500 focus:ring-yellow-500',
    'bg-green-500 focus:ring-green-500',
    'bg-teal-500 focus:ring-teal-500',
    'bg-blue-500 focus:ring-blue-500',
    'bg-indigo-500 focus:ring-indigo-500',
    'bg-pink-500 focus:ring-pink-500',
]


@register.simple_tag
def random_avatar_color(request):
    if request.session.get("avatar_color"):
        return request.session.get("avatar_color")
    avatar_color = random.choice(colors)
    request.session["avatar_color"] = avatar_color
    return avatar_color


@register.simple_tag
def avatar_color():
    return random.choice(colors)


# filter to get url from route name
@register.filter(name='get_reverse')
def get_reverse(route_name):
    return reverse(route_name)


@register.filter(name='format_key')
def format_key(value):
    """Replace underscores with spaces and apply title case to the result."""
    if value is None:
        return ''
    return value.replace('_', ' ').title()
