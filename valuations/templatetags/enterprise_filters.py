from django import template
from django.template.defaultfilters import floatformat
from decimal import Decimal

register = template.Library()

@register.filter
def enterprise_duration_format(seconds):
    """
    Format duration in seconds to human readable format for enterprise valuations
    Usage: {{ duration_seconds|enterprise_duration_format }}
    """
    try:
        if not seconds:
            return "0s"
        
        seconds = int(seconds)
        minutes = seconds // 60
        hours = minutes // 60
        days = hours // 24
        
        if days > 0:
            return f"{days}d {hours % 24}h {minutes % 60}m"
        elif hours > 0:
            return f"{hours}h {minutes % 60}m {seconds % 60}s"
        elif minutes > 0:
            return f"{minutes}m {seconds % 60}s"
        else:
            return f"{seconds}s"
    except (ValueError, TypeError):
        return "0s"

@register.filter
def enterprise_percentage(value, total):
    """
    Calculate percentage for enterprise valuations with better error handling
    Usage: {{ value|enterprise_percentage:total }}
    """
    try:
        if not total or float(total) == 0:
            return 0
        result = (float(value or 0) / float(total)) * 100
        return round(result, 2)
    except (ValueError, TypeError, ZeroDivisionError):
        return 0

@register.filter
def format_currency(value, currency_code="USD"):
    """
    Format currency values for enterprise valuations
    Usage: {{ amount|format_currency:"EUR" }}
    """
    try:
        if value is None:
            return "-"
        
        # Convert to float for formatting
        amount = float(value)
        
        # Format with appropriate decimal places
        if abs(amount) >= 1000000:
            return f"{currency_code} {amount/1000000:.2f}M"
        elif abs(amount) >= 1000:
            return f"{currency_code} {amount/1000:.2f}K"
        else:
            return f"{currency_code} {amount:.2f}"
    except (ValueError, TypeError):
        return f"{currency_code} 0.00"

@register.filter
def status_badge_class(status):
    """
    Return appropriate CSS classes for status badges
    Usage: {{ status|status_badge_class }}
    """
    status_classes = {
        'PENDING': 'bg-yellow-100 text-yellow-800',
        'RUNNING': 'bg-blue-100 text-blue-800',
        'COMPLETED': 'bg-green-100 text-green-800',
        'FAILED': 'bg-red-100 text-red-800',
        'CANCELLED': 'bg-gray-100 text-gray-800',
        'DRAFT': 'bg-purple-100 text-purple-800',
    }
    return status_classes.get(status, 'bg-gray-100 text-gray-800')

@register.inclusion_tag('enterprise_valuations/tags/progress_bar.html')
def enterprise_progress_bar(percentage, status='RUNNING'):
    """
    Render a progress bar for enterprise valuations
    Usage: {% enterprise_progress_bar valuation_run.progress_percentage valuation_run.status %}
    """
    return {
        'percentage': percentage or 0,
        'status': status,
        'bar_class': 'bg-blue-600' if status == 'RUNNING' else 'bg-green-600' if status == 'COMPLETED' else 'bg-red-600'
    }