from django import template

register = template.Library()

@register.filter
def get_item(dictionary, key):
    """
    Get an item from a dictionary using a variable key.
    Usage: {{ dictionary|get_item:key }}
    """
    if dictionary is None:
        return None
    
    # Convert key to the appropriate type if needed
    try:
        key = int(key)
    except (ValueError, TypeError):
        pass
        
    return dictionary.get(key)

@register.filter
def range_filter(value, end=None):
    """
    Returns a range of numbers from 1 to value (inclusive)
    If end is provided, returns a range from value to end (inclusive)
    """
    if end is not None:
        start = int(value)
        end = int(end)
    else:
        start = 1
        end = int(value)
    
    return range(start, end + 1)

@register.filter
def add(value, increment):
    """
    Add the increment to the value
    """
    return int(value) + int(increment)

@register.filter
def find_term_value(values, term):
    """
    Find a value for a specific term in a list of values
    """
    term = int(term)
    for value in values:
        if value.term == term:
            return value
    return None

@register.filter
def replace(value, arg):
    """
    Replace occurrences of a substring in a string.
    Usage: {{ value|replace:"old:new" }}
    Example: {{ "hello_world"|replace:"_: " }} -> "hello world"
    """
    if not value:
        return value
    
    if ':' not in arg:
        return value
    
    old, new = arg.split(':', 1)
    return str(value).replace(old, new)