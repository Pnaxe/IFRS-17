from django import template

register = template.Library()


@register.filter
def format_duration(seconds):
    """
    Format duration in seconds to a human-readable format.
    
    Args:
        seconds: Duration in seconds (can be None, int, or float)
        
    Returns:
        Formatted duration string (e.g., "2m 30s", "1h 15m", "45s")
    """
    if seconds is None:
        return "N/A"
    
    try:
        seconds = float(seconds)
    except (ValueError, TypeError):
        return "N/A"
    
    if seconds < 0:
        return "N/A"
    
    # Calculate hours, minutes, and seconds
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    remaining_seconds = seconds % 60
    
    # Format the output
    parts = []
    
    if hours > 0:
        parts.append(f"{hours}h")
    
    if minutes > 0:
        parts.append(f"{minutes}m")
    
    if remaining_seconds > 0 or not parts:  # Show seconds if no other parts or if there are remaining seconds
        parts.append(f"{remaining_seconds}s")
    
    return " ".join(parts)


@register.filter
def duration_badge_class(seconds):
    """
    Return appropriate CSS classes for duration badge based on duration length.
    
    Args:
        seconds: Duration in seconds
        
    Returns:
        CSS classes for styling the duration badge
    """
    if seconds is None:
        return "bg-gray-100 text-gray-800"
    
    try:
        seconds = int(float(seconds))
    except (ValueError, TypeError):
        return "bg-gray-100 text-gray-800"
    
    # Color coding based on duration
    if seconds < 30:  # Very fast (< 30 seconds)
        return "bg-green-100 text-green-800"
    elif seconds < 300:  # Fast (< 5 minutes)
        return "bg-blue-100 text-blue-800"
    elif seconds < 1800:  # Medium (< 30 minutes)
        return "bg-yellow-100 text-yellow-800"
    else:  # Slow (>= 30 minutes)
        return "bg-red-100 text-red-800"