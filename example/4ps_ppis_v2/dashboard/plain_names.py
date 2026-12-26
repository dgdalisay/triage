"""Plain-language names for Triage feature columns (shared by the dashboard builders)."""
SOURCE = {'payroll': 'Payroll', 'claims': 'Payroll claims', 'cvs': 'Compliance (CVS)', 'noncomp': 'Compliance (CVS)',
          'fm': 'Compliance (CVS)', 'f1kd': 'F1KD services (CVS)', 'swdi': 'SWDI', 'status': 'Client status history',
          'cms': 'Case management', 'grs': 'Grievances', 'members': 'Household roster', 'hh': 'Household',
          'tenure': 'Household'}
WINDOW = {'3month': 'last 3 months', '6month': 'last 6 months', '1year': 'last year', '2year': 'last 2 years',
          'all': 'all history'}
PLAIN = {
    'days_to_claim_max': 'Longest wait to claim a grant', 'days_to_claim_avg': 'Average days to claim a grant',
    'months_paid_count': 'Months with a grant', 'noncompliant_avg': 'Share of conditions missed',
    'noncompliant_sum': 'Conditions missed', 'new_cs_19_sum': 'Times grants were put on hold',
    'new_cs_25_sum': 'Times suspended', 'new_cs_30_sum': 'Flagged as Level 3 for validation',
    'new_cs_1_sum': 'Times (re)activated', 'compliance_type_education_sum': 'Missed school attendance',
    'compliance_type_health_sum': 'Missed health check-ups', 'compliance_type_fds_sum': 'Missed family development sessions',
    'swdi_score_max': 'Highest SWDI score', 'swdi_score_avg': 'Average SWDI score', 'swdi_score_min': 'Lowest SWDI score',
    'lowb_max': 'Highest wellbeing level', 'lowb_min': 'Lowest wellbeing level', 'econ_suff_avg': 'Economic sufficiency score',
    'soc_adeq_avg': 'Social adequacy score', 'per_capita_income_avg': 'Income per person',
    'unclaimed_sum': 'Grants left unclaimed', 'unclaimed_avg': 'Share of grants left unclaimed',
    'on_hold_sum': 'Months on hold in payroll', 'deducted_sum': 'Months with a deduction', 'deduction_sum': 'Total deducted',
    'net_amount_avg': 'Average grant received', 'f1kd_eligible_max': 'Has an F1KD grant', 'services_count': 'F1KD services received',
    'monitored_count': 'Member-periods monitored', 'domain_education_sum': 'Education checks', 'domain_health_sum': 'Health checks',
    'months_since_registration_max': 'Months since registration', 'household_size_max': 'Household size',
    'cases_count': 'Case management cases', 'grievances_count': 'Grievances filed', 'age_17_sum': 'Children aged 17',
    'under_6_sum': 'Children under 6', 'age_6_to_17_sum': 'Children 6 to 17', 'attending_school_sum': 'Children in school',
}
def plain(f):
    prefix, rest = f.split('_entity_id_')
    win, stat = rest.split('_', 1)
    return f"{PLAIN.get(stat, stat.replace('_', ' '))}, {WINDOW.get(win, win)}", SOURCE.get(prefix, prefix)
