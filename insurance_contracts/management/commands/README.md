# Save Tenant Contracts Management Command

This Django management command allows you to save all insurance contracts for a given tenant to trigger save events, which can be used for cohort assignment and contract status updates based on dates and other parameters.

## Usage

### Basic Usage

```bash
python manage.py save_tenant_contracts "Tenant Name"
```

### Command Options

- `tenant_name` (required): Name of the tenant whose contracts should be saved
- `--batch-size`: Number of contracts to process in each batch (default: 100)
- `--dry-run`: Show what would be done without actually saving contracts
- `--status-filter`: Only process contracts with specific status (ACTIVE, LAPSED, etc.)
- `--verbose`: Show detailed progress information

### Examples

#### 1. Process all contracts for a tenant
```bash
python manage.py save_tenant_contracts "Champions Motor Insurance"
```

#### 2. Dry run to see what would be processed
```bash
python manage.py save_tenant_contracts "Champions Motor Insurance" --dry-run
```

#### 3. Process only active contracts with verbose output
```bash
python manage.py save_tenant_contracts "Champions Motor Insurance" --status-filter ACTIVE --verbose
```

#### 4. Process contracts in smaller batches
```bash
python manage.py save_tenant_contracts "Champions Motor Insurance" --batch-size 50
```

#### 5. Combine multiple options
```bash
python manage.py save_tenant_contracts "Champions Motor Insurance" --status-filter ACTIVE --batch-size 200 --verbose
```

## What This Command Does

1. **Finds the tenant** by name in the database
2. **Switches to tenant context** using django-tenants
3. **Retrieves all contracts** (or filtered contracts based on status)
4. **Processes contracts in batches** to avoid memory issues
5. **Calls save()** on each contract to trigger:
   - Model save() method logic
   - Django signals (pre_save, post_save)
   - Any custom save logic for cohort assignment
   - Contract status updates based on dates

## Use Cases

### Cohort Assignment
When contracts are saved, any logic in the `save()` method or signals can:
- Automatically assign contracts to appropriate cohort groups
- Update cohort assignments based on current business rules
- Recalculate cohort-related fields

### Contract Status Updates
The save process can trigger updates to:
- Contract status based on maturity dates
- Lapse status based on premium payment dates
- Expiration status based on policy terms
- Any other date-based status changes

### Data Migration and Cleanup
- Apply new business rules to existing contracts
- Trigger recalculation of derived fields
- Update contracts after model changes
- Bulk processing for data consistency

## Output Information

The command provides detailed output including:
- Tenant information (name and schema)
- Total number of contracts found
- Processing progress (batch by batch)
- Success and error counts
- Processing duration
- Individual contract changes (in verbose mode)

## Error Handling

- **Tenant not found**: Command will exit with error message
- **Multiple tenants with same name**: Command will exit with error message
- **Individual contract errors**: Logged but don't stop processing
- **Database transactions**: Each batch is processed in a transaction

## Performance Considerations

- **Batch processing**: Prevents memory issues with large datasets
- **Transaction management**: Each batch is atomic
- **Progress reporting**: Shows real-time progress
- **Configurable batch size**: Adjust based on system resources

## Safety Features

- **Dry run mode**: Test without making changes
- **Status filtering**: Process only specific contract types
- **Detailed logging**: Track all changes and errors
- **Transaction rollback**: Batch-level error recovery

## Example Output

```
Found tenant: Champions Motor Insurance (Schema: champions)
Found 1500 contracts to process
Starting contract processing...
Progress: 100/1500 (6.7%) - Processed: 100, Errors: 0
Progress: 200/1500 (13.3%) - Processed: 200, Errors: 0
...
Progress: 1500/1500 (100.0%) - Processed: 1498, Errors: 2

==================================================
PROCESSING COMPLETE
==================================================
Tenant: Champions Motor Insurance
Total contracts found: 1500
Successfully processed: 1498
Errors encountered: 2
Processing time: 0:02:15.123456
Processing completed with 2 errors. 1498 contracts were successfully processed.
```

## Integration with Model Logic

This command works best when your `InsuranceContract` model has custom save logic. For example:

```python
class InsuranceContract(models.Model):
    # ... fields ...
    
    def save(self, *args, **kwargs):
        # Auto-assign cohort based on current business rules
        if not self.cohort_group and self.product_type:
            self.cohort_group = self.get_or_create_cohort()
        
        # Update status based on dates
        self.update_status_based_on_dates()
        
        # Call parent save
        super().save(*args, **kwargs)
    
    def update_status_based_on_dates(self):
        from django.utils import timezone
        today = timezone.now().date()
        
        if self.maturity_date <= today and self.contract_status == 'ACTIVE':
            self.contract_status = 'MATURED'
        # ... other status logic ...
```

## Troubleshooting

### Common Issues

1. **Tenant not found**: Check exact tenant name spelling
2. **Permission errors**: Ensure proper database permissions
3. **Memory issues**: Reduce batch size
4. **Timeout issues**: Process in smaller batches or add delays

### Debug Mode

Use `--verbose --dry-run` to see exactly what would be processed without making changes.