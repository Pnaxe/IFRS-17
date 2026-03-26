import logging
from decimal import Decimal

from insurance_contracts.models import IFRS17ValidationSession, ProductType, IFRS17ValidationError, Portfolio, \
    CohortGroup, Claim, PremiumPayment


class IFRS17ValidationService:
    """
    Service class to orchestrate IFRS 17 validation sessions and error tracking.
    Provides centralized validation management across all entities.
    """
    
    def __init__(self, user=None):
        self.user = user
        self.logger = logging.getLogger('ifrs17_multitenant')
    
    def create_validation_session(self, session_name, validation_type='FULL_COMPLIANCE', 
                                validation_scope='ALL_DATA', **kwargs):
        """
        Create a new validation session with specified parameters.
        
        Args:
            session_name (str): Descriptive name for the session
            validation_type (str): Type of validation to perform
            validation_scope (str): Scope of validation
            **kwargs: Additional parameters for targeted validation
        
        Returns:
            IFRS17ValidationSession: Created validation session
        """
        session = IFRS17ValidationSession.objects.create(
            session_name=session_name,
            validation_type=validation_type,
            validation_scope=validation_scope,
            target_portfolio=kwargs.get('target_portfolio'),
            target_product_type=kwargs.get('target_product_type'),
            target_cohort_group=kwargs.get('target_cohort_group'),
            target_business_unit=kwargs.get('target_business_unit'),
            contract_number_from=kwargs.get('contract_number_from', ''),
            contract_number_to=kwargs.get('contract_number_to', ''),
            inception_date_from=kwargs.get('inception_date_from'),
            inception_date_to=kwargs.get('inception_date_to'),
            validation_parameters=kwargs.get('validation_parameters', {}),
            created_by=self.user
        )
        
        self.logger.info(f"Created validation session: {session.session_id}")
        return session
    
    def run_full_validation(self, session):
        """
        Run comprehensive validation across all entities.
        
        Args:
            session (IFRS17ValidationSession): Validation session to use
        
        Returns:
            dict: Validation results summary
        """
        session.start_validation()
        
        try:
            results = {
                'portfolios': self._validate_portfolios(session),
                'product_types': self._validate_product_types(session),
                'cohort_groups': self._validate_cohort_groups(session),
                'contracts': self._validate_contracts(session),
                'claims': self._validate_claims(session),
                'premium_payments': self._validate_premium_payments(session)
            }
            
            # Calculate overall compliance
            total_items = sum(r['total_checked'] for r in results.values())
            total_errors = sum(r['errors'] for r in results.values())
            total_warnings = sum(r['warnings'] for r in results.values())
            total_passed = total_items - total_errors
            
            compliance_percentage = (total_passed / total_items * 100) if total_items > 0 else 0
            is_compliant = total_errors == 0
            
            # Update session with results
            session.total_items_checked = total_items
            session.total_errors_found = total_errors
            session.total_warnings_found = total_warnings
            session.total_passed = total_passed
            session.compliance_percentage = Decimal(str(round(compliance_percentage, 2)))
            session.is_compliant = is_compliant
            
            session.complete_validation(is_compliant)
            
            self.logger.info(f"Validation session {session.session_id} completed: "
                           f"{compliance_percentage:.2f}% compliant")
            
            return {
                'session_id': session.session_id,
                'is_compliant': is_compliant,
                'compliance_percentage': compliance_percentage,
                'total_items': total_items,
                'total_errors': total_errors,
                'total_warnings': total_warnings,
                'results_by_entity': results
            }
            
        except Exception as e:
            session.fail_validation(str(e))
            self.logger.error(f"Validation session {session.session_id} failed: {str(e)}")
            raise
    
    def run_measurement_model_validation(self, session, measurement_model):
        """
        Run validation specific to a measurement model (PAA, GMM, VFA).
        
        Args:
            session (IFRS17ValidationSession): Validation session to use
            measurement_model (str): Measurement model to validate ('PAA', 'GMM', 'VFA')
        
        Returns:
            dict: Validation results for the specific measurement model
        """
        session.start_validation()
        
        try:
            if measurement_model == 'PAA':
                results = self._validate_paa_specific(session)
            elif measurement_model == 'GMM':
                results = self._validate_gmm_specific(session)
            elif measurement_model == 'VFA':
                results = self._validate_vfa_specific(session)
            else:
                raise ValueError(f"Invalid measurement model: {measurement_model}")
            
            # Update session with results
            total_items = results['total_checked']
            total_errors = results['errors']
            total_warnings = results['warnings']
            total_passed = total_items - total_errors
            
            compliance_percentage = (total_passed / total_items * 100) if total_items > 0 else 0
            is_compliant = total_errors == 0
            
            session.total_items_checked = total_items
            session.total_errors_found = total_errors
            session.total_warnings_found = total_warnings
            session.total_passed = total_passed
            session.compliance_percentage = Decimal(str(round(compliance_percentage, 2)))
            session.is_compliant = is_compliant
            
            session.complete_validation(is_compliant)
            
            return results
            
        except Exception as e:
            session.fail_validation(str(e))
            raise
    
    def _validate_portfolios(self, session):
        """Validate all portfolios based on session scope."""
        portfolios = self._get_portfolios_for_validation(session)
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        for portfolio in portfolios:
            try:
                # Run portfolio structure validation
                structure_result = portfolio.validate_portfolio_structure()
                self._process_validation_result(session, portfolio, 'PORTFOLIO', 
                                              structure_result, 'PORTFOLIO_STRUCTURE')
                
                # Run IFRS 17 compliance validation
                compliance_result = portfolio.validate_ifrs17_compliance()
                self._process_validation_result(session, portfolio, 'PORTFOLIO', 
                                              compliance_result, 'IFRS17_COMPLIANCE')
                
                results['total_checked'] += 2
                if structure_result['is_valid'] and compliance_result['is_valid']:
                    results['passed'] += 2
                else:
                    if not structure_result['is_valid']:
                        results['errors'] += len([e for e in structure_result['errors'] if e['severity'] == 'ERROR'])
                        results['warnings'] += len([e for e in structure_result['errors'] if e['severity'] == 'WARNING'])
                    if not compliance_result['is_valid']:
                        results['errors'] += len([e for e in compliance_result['errors'] if e['severity'] == 'ERROR'])
                        results['warnings'] += len([e for e in compliance_result['errors'] if e['severity'] == 'WARNING'])
                        
            except Exception as e:
                self._create_validation_error(session, portfolio, 'PORTFOLIO', 
                                            'SYSTEM_ERROR', str(e), 'CRITICAL')
                results['errors'] += 1
        
        return results
    
    def _validate_product_types(self, session):
        """Validate all product types based on session scope."""
        product_types = self._get_product_types_for_validation(session)
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        for product_type in product_types:
            try:
                # Run measurement model eligibility validation
                eligibility_result = product_type.validate_measurement_model_eligibility()
                self._process_validation_result(session, product_type, 'PRODUCT_TYPE', 
                                              eligibility_result, 'MEASUREMENT_MODEL_ELIGIBILITY')
                
                # Run product configuration validation
                config_result = product_type.validate_product_configuration()
                self._process_validation_result(session, product_type, 'PRODUCT_TYPE', 
                                              config_result, 'PRODUCT_CONFIGURATION')
                
                # Run IFRS 17 compliance validation
                compliance_result = product_type.validate_ifrs17_compliance()
                self._process_validation_result(session, product_type, 'PRODUCT_TYPE', 
                                              compliance_result, 'IFRS17_COMPLIANCE')
                
                results['total_checked'] += 3
                if (eligibility_result['is_valid'] and config_result['is_valid'] 
                    and compliance_result['is_valid']):
                    results['passed'] += 3
                else:
                    for result in [eligibility_result, config_result, compliance_result]:
                        if not result['is_valid']:
                            results['errors'] += len([e for e in result['errors'] if e['severity'] == 'ERROR'])
                            results['warnings'] += len([e for e in result['errors'] if e['severity'] == 'WARNING'])
                        
            except Exception as e:
                self._create_validation_error(session, product_type, 'PRODUCT_TYPE', 
                                            'SYSTEM_ERROR', str(e), 'CRITICAL')
                results['errors'] += 1
        
        return results
    
    def _validate_cohort_groups(self, session):
        """Validate all cohort groups based on session scope."""
        cohort_groups = self._get_cohort_groups_for_validation(session)
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        for cohort in cohort_groups:
            try:
                # Run annual cohort validation
                annual_result = cohort.validate_ifrs17_annual_cohort()
                self._process_validation_result(session, cohort, 'COHORT_GROUP', 
                                              annual_result, 'ANNUAL_COHORT')
                
                # Run reinsurance cohort validation if applicable
                if cohort.is_reinsurance_cohort:
                    reinsurance_result = cohort.validate_ifrs17_reinsurance_cohort()
                    self._process_validation_result(session, cohort, 'COHORT_GROUP', 
                                                  reinsurance_result, 'REINSURANCE_COHORT')
                    results['total_checked'] += 2
                    if annual_result['is_valid'] and reinsurance_result['is_valid']:
                        results['passed'] += 2
                    else:
                        for result in [annual_result, reinsurance_result]:
                            if not result['is_valid']:
                                results['errors'] += len([e for e in result['errors'] if e['severity'] == 'ERROR'])
                                results['warnings'] += len([e for e in result['errors'] if e['severity'] == 'WARNING'])
                else:
                    results['total_checked'] += 1
                    if annual_result['is_valid']:
                        results['passed'] += 1
                    else:
                        results['errors'] += len([e for e in annual_result['errors'] if e['severity'] == 'ERROR'])
                        results['warnings'] += len([e for e in annual_result['errors'] if e['severity'] == 'WARNING'])
                        
            except Exception as e:
                self._create_validation_error(session, cohort, 'COHORT_GROUP', 
                                            'SYSTEM_ERROR', str(e), 'CRITICAL')
                results['errors'] += 1
        
        return results
    
    def _validate_contracts(self, session):
        """Validate insurance contracts based on session scope."""
        # Import here to avoid circular imports
        from .models import InsuranceContract
        
        contracts = self._get_contracts_for_validation(session)
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        for contract in contracts:
            try:
                # Run contract-specific validations
                # Note: Contract validation methods would need to be implemented
                # This is a placeholder for the validation logic
                results['total_checked'] += 1
                results['passed'] += 1  # Placeholder - implement actual validation
                        
            except Exception as e:
                self._create_validation_error(session, contract, 'CONTRACT', 
                                            'SYSTEM_ERROR', str(e), 'CRITICAL')
                results['errors'] += 1
        
        return results
    
    def _validate_claims(self, session):
        """Validate claims based on session scope."""
        claims = self._get_claims_for_validation(session)
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        for claim in claims:
            try:
                # Run claim data consistency validation
                consistency_result = claim.validate_claim_data_consistency()
                self._process_validation_result(session, claim, 'CLAIM', 
                                              consistency_result, 'DATA_CONSISTENCY')
                
                # Run IFRS 17 compliance validation
                compliance_result = claim.validate_ifrs17_compliance()
                self._process_validation_result(session, claim, 'CLAIM', 
                                              compliance_result, 'IFRS17_COMPLIANCE')
                
                results['total_checked'] += 2
                if consistency_result['is_valid'] and compliance_result['is_valid']:
                    results['passed'] += 2
                else:
                    for result in [consistency_result, compliance_result]:
                        if not result['is_valid']:
                            results['errors'] += len([e for e in result['errors'] if e['severity'] == 'ERROR'])
                            results['warnings'] += len([e for e in result['errors'] if e['severity'] == 'WARNING'])
                        
            except Exception as e:
                self._create_validation_error(session, claim, 'CLAIM', 
                                            'SYSTEM_ERROR', str(e), 'CRITICAL')
                results['errors'] += 1
        
        return results
    
    def _validate_premium_payments(self, session):
        """Validate premium payments based on session scope."""
        payments = self._get_premium_payments_for_validation(session)
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        for payment in payments:
            try:
                # Run payment data consistency validation
                consistency_result = payment.validate_payment_data_consistency()
                self._process_validation_result(session, payment, 'PREMIUM_PAYMENT', 
                                              consistency_result, 'DATA_CONSISTENCY')
                
                # Run IFRS 17 compliance validation
                compliance_result = payment.validate_ifrs17_compliance()
                self._process_validation_result(session, payment, 'PREMIUM_PAYMENT', 
                                              compliance_result, 'IFRS17_COMPLIANCE')
                
                results['total_checked'] += 2
                if consistency_result['is_valid'] and compliance_result['is_valid']:
                    results['passed'] += 2
                else:
                    for result in [consistency_result, compliance_result]:
                        if not result['is_valid']:
                            results['errors'] += len([e for e in result['errors'] if e['severity'] == 'ERROR'])
                            results['warnings'] += len([e for e in result['errors'] if e['severity'] == 'WARNING'])
                        
            except Exception as e:
                self._create_validation_error(session, payment, 'PREMIUM_PAYMENT', 
                                            'SYSTEM_ERROR', str(e), 'CRITICAL')
                results['errors'] += 1
        
        return results
    
    def _validate_paa_specific(self, session):
        """Run PAA-specific validations."""
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        # Validate PAA eligibility for product types
        product_types = ProductType.objects.filter(measurement_model='PAA')
        for product_type in product_types:
            eligibility_result = product_type.validate_measurement_model_eligibility()
            self._process_validation_result(session, product_type, 'PRODUCT_TYPE', 
                                          eligibility_result, 'PAA_ELIGIBILITY')
            results['total_checked'] += 1
            if eligibility_result['is_valid']:
                results['passed'] += 1
            else:
                results['errors'] += len([e for e in eligibility_result['errors'] if e['severity'] == 'ERROR'])
                results['warnings'] += len([e for e in eligibility_result['errors'] if e['severity'] == 'WARNING'])
        
        return results
    
    def _validate_gmm_specific(self, session):
        """Run GMM-specific validations."""
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        # Validate GMM requirements for product types
        product_types = ProductType.objects.filter(measurement_model='GMM')
        for product_type in product_types:
            eligibility_result = product_type.validate_measurement_model_eligibility()
            self._process_validation_result(session, product_type, 'PRODUCT_TYPE', 
                                          eligibility_result, 'GMM_ELIGIBILITY')
            results['total_checked'] += 1
            if eligibility_result['is_valid']:
                results['passed'] += 1
            else:
                results['errors'] += len([e for e in eligibility_result['errors'] if e['severity'] == 'ERROR'])
                results['warnings'] += len([e for e in eligibility_result['errors'] if e['severity'] == 'WARNING'])
        
        return results
    
    def _validate_vfa_specific(self, session):
        """Run VFA-specific validations."""
        results = {'total_checked': 0, 'errors': 0, 'warnings': 0, 'passed': 0}
        
        # Validate VFA eligibility for product types
        product_types = ProductType.objects.filter(measurement_model='VFA')
        for product_type in product_types:
            eligibility_result = product_type.validate_measurement_model_eligibility()
            self._process_validation_result(session, product_type, 'PRODUCT_TYPE', 
                                          eligibility_result, 'VFA_ELIGIBILITY')
            results['total_checked'] += 1
            if eligibility_result['is_valid']:
                results['passed'] += 1
            else:
                results['errors'] += len([e for e in eligibility_result['errors'] if e['severity'] == 'ERROR'])
                results['warnings'] += len([e for e in eligibility_result['errors'] if e['severity'] == 'WARNING'])
        
        return results
    
    def _process_validation_result(self, session, entity, entity_type, result, validation_type):
        """Process validation result and create error records."""
        if not result['is_valid']:
            for error in result['errors']:
                self._create_validation_error(
                    session=session,
                    entity=entity,
                    entity_type=entity_type,
                    error_type=validation_type,
                    error_message=error['message'],
                    severity=error['severity'],
                    field_name=error.get('field'),
                    current_value=error.get('current_value'),
                    expected_value=error.get('expected_value'),
                    suggested_action=error.get('suggested_action', '')
                )
    
    def _create_validation_error(self, session, entity, entity_type, error_type, 
                               error_message, severity, field_name='', current_value='', 
                               expected_value='', suggested_action=''):
        """Create a validation error record."""
        IFRS17ValidationError.objects.create(
            validation_session=session,
            error_type=error_type,
            severity=severity,
            error_code=f"{error_type}_{entity_type}",
            error_message=error_message,
            suggested_action=suggested_action,
            entity_type=entity_type,
            entity_id=entity.id,
            entity_identifier=str(entity),
            field_name=field_name,
            current_value=str(current_value),
            expected_value=str(expected_value),
            created_by=self.user
        )
    
    def _get_portfolios_for_validation(self, session):
        """Get portfolios based on validation scope."""
        if session.validation_scope == 'PORTFOLIO' and session.target_portfolio:
            return [session.target_portfolio]
        elif session.validation_scope == 'BUSINESS_UNIT' and session.target_business_unit:
            return Portfolio.objects.filter(business_unit=session.target_business_unit)
        else:
            return Portfolio.objects.all()
    
    def _get_product_types_for_validation(self, session):
        """Get product types based on validation scope."""
        if session.validation_scope == 'PRODUCT_TYPE' and session.target_product_type:
            return [session.target_product_type]
        elif session.validation_scope == 'PORTFOLIO' and session.target_portfolio:
            return ProductType.objects.filter(portfolio=session.target_portfolio)
        elif session.validation_scope == 'BUSINESS_UNIT' and session.target_business_unit:
            return ProductType.objects.filter(portfolio__business_unit=session.target_business_unit)
        else:
            return ProductType.objects.all()
    
    def _get_cohort_groups_for_validation(self, session):
        """Get cohort groups based on validation scope."""
        if session.validation_scope == 'COHORT_GROUP' and session.target_cohort_group:
            return [session.target_cohort_group]
        elif session.validation_scope == 'PORTFOLIO' and session.target_portfolio:
            return CohortGroup.objects.filter(portfolio=session.target_portfolio)
        elif session.validation_scope == 'BUSINESS_UNIT' and session.target_business_unit:
            return CohortGroup.objects.filter(portfolio__business_unit=session.target_business_unit)
        else:
            return CohortGroup.objects.all()
    
    def _get_contracts_for_validation(self, session):
        """Get contracts based on validation scope."""
        # Import here to avoid circular imports
        from .models import InsuranceContract
        
        queryset = InsuranceContract.objects.all()
        
        if session.validation_scope == 'PORTFOLIO' and session.target_portfolio:
            queryset = queryset.filter(product_type__portfolio=session.target_portfolio)
        elif session.validation_scope == 'COHORT_GROUP' and session.target_cohort_group:
            queryset = queryset.filter(cohort_group=session.target_cohort_group)
        elif session.validation_scope == 'BUSINESS_UNIT' and session.target_business_unit:
            queryset = queryset.filter(product_type__portfolio__business_unit=session.target_business_unit)
        
        # Apply date range filters
        if session.inception_date_from:
            queryset = queryset.filter(inception_date__gte=session.inception_date_from)
        if session.inception_date_to:
            queryset = queryset.filter(inception_date__lte=session.inception_date_to)
        
        # Apply contract number range filters
        if session.contract_number_from:
            queryset = queryset.filter(contract_number__gte=session.contract_number_from)
        if session.contract_number_to:
            queryset = queryset.filter(contract_number__lte=session.contract_number_to)
        
        return queryset
    
    def _get_claims_for_validation(self, session):
        """Get claims based on validation scope."""
        queryset = Claim.objects.all()
        
        if session.validation_scope == 'PORTFOLIO' and session.target_portfolio:
            queryset = queryset.filter(contract__product_type__portfolio=session.target_portfolio)
        elif session.validation_scope == 'COHORT_GROUP' and session.target_cohort_group:
            queryset = queryset.filter(contract__cohort_group=session.target_cohort_group)
        elif session.validation_scope == 'BUSINESS_UNIT' and session.target_business_unit:
            queryset = queryset.filter(contract__product_type__portfolio__business_unit=session.target_business_unit)
        
        return queryset
    
    def _get_premium_payments_for_validation(self, session):
        """Get premium payments based on validation scope."""
        queryset = PremiumPayment.objects.all()
        
        if session.validation_scope == 'PORTFOLIO' and session.target_portfolio:
            queryset = queryset.filter(contract__product_type__portfolio=session.target_portfolio)
        elif session.validation_scope == 'COHORT_GROUP' and session.target_cohort_group:
            queryset = queryset.filter(contract__cohort_group=session.target_cohort_group)
        elif session.validation_scope == 'BUSINESS_UNIT' and session.target_business_unit:
            queryset = queryset.filter(contract__product_type__portfolio__business_unit=session.target_business_unit)
        
        return queryset
    
    def get_validation_summary(self, session):
        """
        Generate a comprehensive validation summary for a session.
        
        Args:
            session (IFRS17ValidationSession): Validation session
        
        Returns:
            dict: Detailed validation summary
        """
        errors = IFRS17ValidationError.objects.filter(validation_session=session)
        
        summary = {
            'session_info': {
                'session_id': session.session_id,
                'session_name': session.session_name,
                'validation_type': session.validation_type,
                'validation_scope': session.validation_scope,
                'started_at': session.started_at,
                'completed_at': session.completed_at,
                'duration': session.duration_formatted,
                'status': session.validation_status
            },
            'compliance_metrics': {
                'is_compliant': session.is_compliant,
                'compliance_percentage': float(session.compliance_percentage),
                'total_items_checked': session.total_items_checked,
                'total_errors': session.total_errors_found,
                'total_warnings': session.total_warnings_found,
                'total_passed': session.total_passed
            },
            'errors_by_type': {},
            'errors_by_entity': {},
            'errors_by_severity': {},
            'top_error_codes': []
        }
        
        # Group errors by type
        for error in errors:
            error_type = error.error_type
            if error_type not in summary['errors_by_type']:
                summary['errors_by_type'][error_type] = 0
            summary['errors_by_type'][error_type] += 1
        
        # Group errors by entity type
        for error in errors:
            entity_type = error.entity_type
            if entity_type not in summary['errors_by_entity']:
                summary['errors_by_entity'][entity_type] = 0
            summary['errors_by_entity'][entity_type] += 1
        
        # Group errors by severity
        for error in errors:
            severity = error.severity
            if severity not in summary['errors_by_severity']:
                summary['errors_by_severity'][severity] = 0
            summary['errors_by_severity'][severity] += 1
        
        # Get top error codes
        from django.db.models import Count
        top_errors = (errors.values('error_code', 'error_message')
                           .annotate(count=Count('id'))
                           .order_by('-count')[:10])
        summary['top_error_codes'] = list(top_errors)
        
        return summary

