"""
Custom widgets for import-export functionality
"""
from decimal import Decimal, InvalidOperation
from import_export.widgets import DecimalWidget


class SafeDecimalWidget(DecimalWidget):
    """
    A decimal widget that safely handles empty strings and invalid values
    during import operations, preventing ConversionSyntax errors.
    
    For fields that don't allow null values, returns Decimal('0') instead of None.
    """
    
    def __init__(self, allow_null=True, default_value=None):
        """
        Initialize the widget.
        
        Args:
            allow_null (bool): Whether the field allows null values
            default_value (Decimal): Default value to use when field doesn't allow null
        """
        super().__init__()
        self.allow_null = allow_null
        self.default_value = default_value or Decimal('0')
    
    def clean(self, value, row=None, **kwargs):
        """
        Clean the value before converting to Decimal.
        Handles empty strings, None values, and invalid decimal strings.
        Also handles Excel formatting like commas, currency symbols, etc.
        """
        if value is None or value == '':
            return None if self.allow_null else self.default_value
        
        # Handle numeric types directly
        if isinstance(value, (int, float)):
            try:
                return Decimal(str(value))
            except (InvalidOperation, ValueError, TypeError):
                return None if self.allow_null else self.default_value
            
        # Convert to string and strip whitespace
        value = str(value).strip()
        
        # Handle empty string after stripping
        if not value:
            return None if self.allow_null else self.default_value
            
        # Handle common invalid values
        if value.lower() in ['null', 'none', 'n/a', 'na', '-']:
            return None if self.allow_null else self.default_value
        
        # Clean the value: remove currency symbols, commas, and other formatting
        # Remove common currency symbols (at start or end, or standalone)
        currency_symbols = ['$', '€', '£', '¥', 'USD', 'EUR', 'GBP', 'JPY']
        for symbol in currency_symbols:
            # Remove at start
            if value.startswith(symbol):
                value = value[len(symbol):].strip()
            # Remove at end
            if value.endswith(symbol):
                value = value[:-len(symbol)].strip()
        # Remove 'R' only if it's at the start (South African Rand)
        if value.startswith('R') and len(value) > 1 and value[1].isspace():
            value = value[1:].strip()
        # Remove thousand separators (commas)
        value = value.replace(',', '')
        # Remove any remaining whitespace
        value = value.strip()
        
        # Handle empty string after cleaning
        if not value:
            return None if self.allow_null else self.default_value
            
        try:
            # Try to convert to Decimal
            return Decimal(value)
        except (InvalidOperation, ValueError, TypeError):
            # If conversion fails, return None or default value
            return None if self.allow_null else self.default_value
    
    def render(self, value, obj=None, **kwargs):
        """
        Render the value for export.
        
        Args:
            value: The value to render
            obj: The object instance (optional)
            **kwargs: Additional keyword arguments (e.g., export_fields for newer django-import-export versions)
        """
        if value is None:
            return ''
        # Call parent render method, passing through any additional kwargs
        return super().render(value, obj)