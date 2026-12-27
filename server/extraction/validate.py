import json
import statistics
from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from ..models import ReportRecord
from .models import ValidationIssue, ValidatorInputs, ValueProvenance

KEY_AUDIT_FIELDS = (
    'total_assets',
    'total_equity',
    'total_liabilities',
    'revenue',
    'profit_for_period',
    'profit_attributable_owners',
    'eps_basic',
    'operating_cash_flow',
)


def _close(a: float, b: float, unit_multiplier: int, rel: float = 0.005) -> bool:
    limit = max(2.5 * float(unit_multiplier), rel * max(abs(a), abs(b), 1.0))
    return abs(a - b) <= limit


def run_validation_suite(
    *,
    group_current: Dict[str, Optional[float]],
    group_comparative: Dict[str, Optional[float]],
    company_current: Dict[str, Optional[float]],
    missing_required: List[str],
    missing_statements: List[str],
    unit_multiplier: Optional[int],
    unit_mismatch: bool,
    shares_outstanding: Optional[float],
    shares_breakdown: Optional[Dict[str, float]] = None,
    fiscal_year: Optional[int],
    period: Optional[str],
    level: str,
    months_covered: Optional[int] = None,
    period_column_ambiguous: bool = False,
    provenance: Optional[Dict[str, ValueProvenance]] = None,
    stored_reports: Optional[List[ReportRecord]] = None,
    comparative_fp_month: Optional[int] = None,
    fye_month: Optional[int] = None,
    is_financial: bool = False,
    currency: Optional[str] = None,
    latest_price: Optional[float] = None,
) -> Tuple[List[ValidationIssue], ValidatorInputs]:
    issues: List[ValidationIssue] = []
    mult = int(unit_multiplier or 1)

    if missing_statements:
        issues.append(
            ValidationIssue(
                code='statement_not_found',
                message=f"Could not locate statements: {', '.join(missing_statements)}",
            )
        )

    if missing_required:
        issues.append(
            ValidationIssue(
                code='alias_not_found',
                message=f"Required fields unmatched: {', '.join(missing_required)}",
            )
        )

    if period_column_ambiguous:
        issues.append(
            ValidationIssue(
                code='period_column_ambiguous',
                message=f'Could not identify standalone 3-month column for {period or "interim"} (months_covered={months_covered})',
            )
        )

    if unit_mismatch or unit_multiplier is None:
        issues.append(
            ValidationIssue(
                code='unit_mismatch',
                message='Statement unit header missing or disagrees with market-cap and EPS check',
            )
        )

    primary = group_current if level == 'Group' else company_current

    per_field_levels: Dict[str, str] = {}
    if provenance:
        expected_prefix = f'{level.lower()}_current'
        mismatched_fields: List[str] = []
        for f in KEY_AUDIT_FIELDS:
            if primary.get(f) is None:
                continue
            pv = provenance.get(f'{level.lower()}.current.{f}')
            if pv is None:
                continue
            lvl_tok = 'Group' if pv.period_role.startswith('group') else ('Company' if pv.period_role.startswith('company') else 'Unknown')
            per_field_levels[f] = lvl_tok
            if pv.period_role != expected_prefix:
                mismatched_fields.append(f'{f}({pv.period_role})')
        if mismatched_fields:
            issues.append(
                ValidationIssue(
                    code='level_mismatch',
                    message=f"Mixed statement levels for {level} report: {', '.join(mismatched_fields)}",
                )
            )
    else:
        for f in KEY_AUDIT_FIELDS:
            if primary.get(f) is not None:
                per_field_levels[f] = level

    ta = primary.get('total_assets')
    te = primary.get('total_equity')
    tl = primary.get('total_liabilities')
    teal = primary.get('total_equity_and_liabilities')

    if currency is not None and currency.strip().upper() not in ('', 'LKR', 'RS', 'RS.'):
        cur_code = currency.strip().upper()
        issues.append(
            ValidationIssue(
                code='foreign_currency_usd' if cur_code == 'USD' else 'foreign_currency',
                message=f'Report currency is {cur_code}, not LKR; requires manual review/FX conversion before scoring',
            )
        )

    if ta is not None and ta <= 0:
        issues.append(
            ValidationIssue(code='sign_and_range_sanity', message='Total assets must be positive')
        )
    elif (
        ta is not None
        and 0 < ta < 1_000_000
        and (shares_outstanding is None or shares_outstanding >= 10_000)
    ):
        issues.append(
            ValidationIssue(
                code='sign_and_range_sanity',
                message=f'Total assets ({ta:,.0f}) is implausibly small (< 1,000,000); possible note-number extraction or missed unit multiplier',
            )
        )

    rev = primary.get('revenue')
    if rev is not None and rev < 0:
        if is_financial:
            issues.append(
                ValidationIssue(
                    code='sign_and_range_sanity',
                    severity='warning',
                    message=f'Negative top-line revenue/net trading income ({rev:,.0f}) on financial/primary-dealer statement',
                )
            )
        else:
            issues.append(
                ValidationIssue(code='sign_and_range_sanity', message='Revenue cannot be negative')
            )

    gp = primary.get('gross_profit')
    if not is_financial and gp is not None and rev is not None and rev > 0 and gp > rev * 1.01:
        issues.append(
            ValidationIssue(
                code='gross_profit_exceeds_revenue',
                message=f'Gross profit ({gp:,.0f}) exceeds revenue ({rev:,.0f}) by >1%; possible column or period mismatch',
            )
        )

    p_period_check = primary.get('profit_for_period')
    if ta is not None and ta > 0 and p_period_check is not None and abs(p_period_check) > ta * 2.0:
        issues.append(
            ValidationIssue(
                code='mixed_scale_detected',
                message=f'Profit for period ({p_period_check:,.0f}) exceeds 2x total assets ({ta:,.0f}); possible mixed IS/BS unit scale',
            )
        )

    if ta is not None and ta > 0 and te is not None and tl is not None:
        if not _close(ta, te + tl, mult, rel=0.005):
            issues.append(
                ValidationIssue(
                    code='balance_sheet_imbalance',
                    message=f'Assets ({ta:,.0f}) != Equity + Liabilities ({te + tl:,.0f})',
                )
            )
    if ta is not None and ta > 0 and teal is not None:
        if not _close(ta, teal, mult, rel=0.005):
            issues.append(
                ValidationIssue(
                    code='balance_sheet_imbalance',
                    message=f'Total assets ({ta:,.0f}) != Total equity and liabilities ({teal:,.0f})',
                )
            )

    c_ta = company_current.get('total_assets')
    c_te = company_current.get('total_equity')
    c_tl = company_current.get('total_liabilities')
    if level == 'Group' and c_ta is not None and c_ta > 0 and c_te is not None and c_tl is not None:
        if not _close(c_ta, c_te + c_tl, mult, rel=0.005):
            issues.append(
                ValidationIssue(
                    code='company_balance_sheet_imbalance',
                    message=f'Company Assets ({c_ta:,.0f}) != Equity + Liabilities ({c_te + c_tl:,.0f})',
                )
            )

    nca = primary.get('non_current_assets')
    ca = primary.get('current_assets')
    if nca is not None and ca is not None and ta is not None:
        if not _close(nca + ca, ta, mult):
            sev = 'warning' if _close(nca + ca, ta, mult, rel=0.025) else 'error'
            issues.append(
                ValidationIssue(
                    code='component_sum_mismatch',
                    severity=sev,
                    message=f'Non-current + current assets ({nca + ca:,.0f}) != total assets ({ta:,.0f})',
                )
            )

    ncl = primary.get('non_current_liabilities')
    cl = primary.get('current_liabilities')
    bs_balances_exact = (
        ta is not None
        and ta > 0
        and te is not None
        and tl is not None
        and _close(ta, te + tl, mult, rel=0.005)
    )
    if ncl is not None and cl is not None and tl is not None:
        if not _close(ncl + cl, tl, mult):
            diff_liab = tl - (ncl + cl)
            if bs_balances_exact and (ncl + cl) > 0 and diff_liab > 0:
                issues.append(
                    ValidationIssue(
                        code='component_sum_mismatch',
                        severity='warning',
                        message=(
                            f'Non-current + current liabilities ({ncl + cl:,.0f}) is {diff_liab:,.0f} below '
                            f'total liabilities ({tl:,.0f}); balance sheet balances — likely 3rd liability '
                            f'section (held-for-sale, discontinued ops, deferred grants, or insurance liabilities)'
                        ),
                    )
                )
            else:
                sev = 'warning' if _close(ncl + cl, tl, mult, rel=0.025) else 'error'
                issues.append(
                    ValidationIssue(
                        code='component_sum_mismatch',
                        severity=sev,
                        message=f'Non-current + current liabilities ({ncl + cl:,.0f}) != total liabilities ({tl:,.0f})',
                    )
                )

    sc = primary.get('stated_capital')
    res = primary.get('reserves')
    ret = primary.get('retained_earnings')
    nci_eq = primary.get('non_controlling_interest') or 0.0
    if sc is not None and res is not None and te is not None:
        comp_eq = sc + res + (ret or 0.0) + nci_eq
        if not _close(comp_eq, te, mult):
            issues.append(
                ValidationIssue(
                    code='component_sum_mismatch',
                    severity='warning',
                    message=f'Equity components ({comp_eq:,.0f}) != total equity ({te:,.0f})',
                )
            )

    p_period = primary.get('profit_for_period')
    p_owners = primary.get('profit_attributable_owners')
    p_nci = primary.get('profit_attributable_nci') or 0.0
    if p_period is not None and p_owners is not None:
        if not _close(p_owners + p_nci, p_period, mult):
            issues.append(
                ValidationIssue(
                    code='profit_attribution_mismatch',
                    message=f'Attributable owners + NCI ({p_owners + p_nci:,.0f}) != profit for period ({p_period:,.0f})',
                )
            )

    eps_b = primary.get('eps_basic')
    attr_profit = p_owners if p_owners is not None else p_period
    implied_eps: Optional[float] = None
    eps_diff_pct: Optional[float] = None

    # DPS scale / plausibility guard (blocks dividends_paid leaks & >40% implied yield typos like TJL 202.0)
    dps_val = primary.get('dividends_per_share')
    div_paid_val = primary.get('dividends_paid')
    if dps_val is not None and dps_val > 0:
        dps_yield_implausible = latest_price is not None and latest_price > 0 and dps_val > float(latest_price) * 0.40
        dps_abs_implausible = dps_val > 100.0 and (latest_price is None or float(latest_price) < 500.0)
        dps_paid_leak = (
            div_paid_val is not None
            and abs(float(div_paid_val)) >= 1000.0
            and abs(float(dps_val) - abs(float(div_paid_val)) / 1000.0) / max(float(dps_val), 1.0) <= 0.01
        )
        if dps_yield_implausible or dps_abs_implausible or dps_paid_leak:
            if dps_paid_leak:
                reason = f'matches abs(dividends_paid)/1000 ({abs(float(div_paid_val)) / 1000.0:,.2f})'
            elif dps_yield_implausible:
                reason = f'exceeds 40% of latest price ({float(latest_price):,.2f}, implied yield {dps_val / float(latest_price) * 100.0:.1f}%)'
            else:
                reason = f'exceeds 100.00/share with price < 500'
            issues.append(
                ValidationIssue(
                    code='dps_scale_implausible',
                    message=f'Dividends per share ({dps_val:,.2f}) looks mis-scaled: {reason}',
                )
            )

    if eps_b is not None and attr_profit is not None:
        if abs(eps_b) > 0.05 and abs(attr_profit) > 0 and ((eps_b > 0) != (attr_profit > 0)):
            issues.append(
                ValidationIssue(
                    code='sign_and_range_sanity',
                    message=f'EPS ({eps_b}) sign conflicts with attributable profit ({attr_profit:,.0f})',
                )
            )
        rep_shares_raw = primary.get('shares_outstanding') or primary.get('weighted_avg_shares')
        using_current_co_shares = not (rep_shares_raw is not None and rep_shares_raw > 0)
        eff_shares = (
            float(rep_shares_raw)
            if (rep_shares_raw is not None and rep_shares_raw > 0)
            else shares_outstanding
        )
        current_year = datetime.now(timezone.utc).year
        is_historical_fy = fiscal_year is not None and fiscal_year <= current_year - 1
        if eff_shares is not None and eff_shares > 0:
            p_ratio: Optional[float] = None
            if eps_b > 0 and attr_profit > 0:
                implied_p = abs(eps_b * eff_shares)
                p_ratio = max(implied_p / abs(attr_profit), abs(attr_profit) / implied_p)
                if p_ratio > 2.5:
                    is_scale_error = p_ratio >= 100.0
                    is_hist_pre_split = (
                        not is_scale_error
                        and using_current_co_shares
                        and is_historical_fy
                        and (1.5 < p_ratio < 50.0)
                        and (0.001 <= abs(eps_b) <= 5000.0)
                    )
                    if is_hist_pre_split:
                        issues.append(
                            ValidationIssue(
                                code='historical_pre_split_eps_note',
                                severity='warning',
                                message=(
                                    f'eps*current_shares ({implied_p:,.0f}) diverges {p_ratio:.2f}x from FY{fiscal_year} profit '
                                    f'({attr_profit:,.0f}); likely historical pre-split EPS vs post-split company share count'
                                ),
                            )
                        )
                    else:
                        issues.append(
                            ValidationIssue(
                                code='pre_split_eps_mismatch',
                                message=(
                                    f'eps*shares ({implied_p:,.0f}) diverges {p_ratio:.2f}x from profit '
                                    f'({attr_profit:,.0f}); likely pre-split EPS or share-count mismatch'
                                ),
                            )
                        )
            implied_eps = attr_profit / eff_shares
            denom = max(abs(eps_b), 0.05)
            eps_diff_pct = round(abs(implied_eps - eps_b) / denom * 100.0, 2)
            if abs(implied_eps - eps_b) > max(0.02, 0.05 * denom):
                same_sign = (eps_b == 0) or ((eps_b > 0) == (attr_profit > 0))
                bs_balances = (
                    ta is not None
                    and ta > 0
                    and te is not None
                    and tl is not None
                    and _close(ta, te + tl, mult, rel=0.005)
                )
                share_ratio = (abs(attr_profit) / abs(eps_b)) / eff_shares if abs(eps_b) > 0 else 0.0
                not_scale_jump = (p_ratio is None) or (p_ratio < 50.0)
                plausible_split_or_rights = (
                    same_sign
                    and abs(eps_b) > 0.0
                    and bs_balances
                    and not_scale_jump
                    and (
                        (0.02 <= share_ratio <= 20.0)
                        if (using_current_co_shares and is_historical_fy)
                        else (0.05 <= share_ratio <= 20.0)
                    )
                )
                plausible_hist = (
                    same_sign
                    and abs(eps_b) > 0.0
                    and not_scale_jump
                    and (
                        (is_historical_fy and 0.02 <= share_ratio <= 6.0 and using_current_co_shares)
                        or (fiscal_year is not None and fiscal_year <= 2025 and 0.15 <= share_ratio <= 6.0)
                        or (0.70 <= share_ratio <= 1.45)
                    )
                )
                severity = (
                    'warning'
                    if ((same_sign and eps_diff_pct <= 25.0) or plausible_hist or plausible_split_or_rights)
                    else 'error'
                )
                if severity == 'warning' and eps_diff_pct <= 25.0:
                    msg = f'Implied EPS {implied_eps:.4f} differs {eps_diff_pct:.2f}% (5-25% WANOS drift) from reported {eps_b:.2f}'
                elif severity == 'warning' and plausible_split_or_rights:
                    msg = f'Implied EPS {implied_eps:.4f} differs {eps_diff_pct:.2f}% (likely share split/rights/WANOS change, ratio={share_ratio:.2f}x; BS balances) from reported {eps_b:.2f}'
                elif severity == 'warning':
                    msg = f'Implied EPS {implied_eps:.4f} differs {eps_diff_pct:.2f}% (historical share-count drift, ratio={share_ratio:.2f}x) from reported {eps_b:.2f}'
                else:
                    msg = f'Implied EPS {implied_eps:.4f} differs {eps_diff_pct:.2f}% (>25%) from reported {eps_b:.2f}'
                issues.append(
                    ValidationIssue(
                        code='eps_consistency_mismatch',
                        severity=severity,
                        message=msg,
                    )
                )

    open_cash = primary.get('opening_cash')
    net_inc = primary.get('net_increase_in_cash')
    fx_cash = primary.get('fx_effect_on_cash') or 0.0
    cf_end = primary.get('cash_at_end_per_cash_flow_statement')
    if open_cash is not None and net_inc is not None and cf_end is not None:
        if not _close(open_cash + net_inc + fx_cash, cf_end, mult):
            issues.append(
                ValidationIssue(
                    code='cash_flow_reconciliation_mismatch',
                    message=(
                        f'Opening ({open_cash:,.0f}) + change ({net_inc:,.0f}) + '
                        f'FX ({fx_cash:,.0f}) != closing cash ({cf_end:,.0f})'
                    ),
                )
            )

    bs_cash = primary.get('balance_sheet_cash')
    overdrafts = primary.get('bank_overdrafts')
    if bs_cash is not None and cf_end is not None and overdrafts is not None:
        if not _close(bs_cash - abs(overdrafts), cf_end, mult):
            issues.append(
                ValidationIssue(
                    code='cash_flow_reconciliation_mismatch',
                    message=(
                        f'Balance sheet cash ({bs_cash:,.0f}) minus overdrafts ({abs(overdrafts):,.0f}) '
                        f'!= cash flow closing ({cf_end:,.0f})'
                    ),
                )
            )

    if stored_reports and fiscal_year is not None and period:
        same_level = [r for r in stored_reports if r.level == level and r.status == 'valid']

        # Historical 100x / 0.01x scale jump guard (excludes current fiscal_year+period)
        other_valid = [
            r for r in same_level
            if not (r.fiscal_year == fiscal_year and r.period == period)
        ]
        if len(other_valid) >= 2:
            hist_ta = [float(r.total_assets) for r in other_valid if r.total_assets is not None and float(r.total_assets) > 0]
            if ta is not None and ta > 0 and len(hist_ta) >= 2:
                med_ta = statistics.median(hist_ta)
                ratio_ta = ta / med_ta
                if ratio_ta >= 100.0 or ratio_ta <= 0.01:
                    issues.append(
                        ValidationIssue(
                            code='historical_scale_jump',
                            message=f'Total assets ({ta:,.0f}) jumped {ratio_ta:.4g}x vs median ({med_ta:,.0f}); possible unit/scale error',
                        )
                    )
            hist_rev = [float(r.revenue) for r in other_valid if r.revenue is not None and float(r.revenue) > 0]
            if rev is not None and rev > 0 and len(hist_rev) >= 2:
                med_rev = statistics.median(hist_rev)
                ratio_rev = rev / med_rev
                if ratio_rev >= 100.0 or ratio_rev <= 0.01:
                    issues.append(
                        ValidationIssue(
                            code='historical_scale_jump',
                            message=f'Revenue ({rev:,.0f}) jumped {ratio_rev:.4g}x vs median ({med_rev:,.0f}); possible unit/scale error',
                        )
                    )

        # Q2/Q3 cumulative 6M/9M YTD leak guard
        if period in ('Q2', 'Q3') and rev is not None and rev > 0:
            q1_rec = next(
                (r for r in same_level if r.fiscal_year == fiscal_year and r.period == 'Q1'),
                None,
            )
            if q1_rec is not None and q1_rec.revenue is not None and float(q1_rec.revenue) > 0:
                q1_rev = float(q1_rec.revenue)
                if rev >= 1.85 * q1_rev:
                    issues.append(
                        ValidationIssue(
                            code='cumulative_ytd_leak',
                            message=(
                                f'{period} revenue ({rev:,.0f}) is {rev / q1_rev:.2f}x FY{fiscal_year} Q1 '
                                f'({q1_rev:,.0f}); likely 6M/9M cumulative YTD column leaked into standalone {period}'
                            ),
                        )
                    )
            ann_for_ytd = next(
                (r for r in same_level if r.fiscal_year == fiscal_year and r.period == 'Annual'),
                None,
            )
            if (
                q1_rec is not None
                and ann_for_ytd is not None
                and p_period is not None and p_period > 0
                and q1_rec.net_profit is not None and float(q1_rec.net_profit) > 0
                and ann_for_ytd.net_profit is not None and float(ann_for_ytd.net_profit) > 0
                and p_period > float(ann_for_ytd.net_profit)
                and p_period > 1.85 * float(q1_rec.net_profit)
            ):
                issues.append(
                    ValidationIssue(
                        code='cumulative_ytd_leak',
                        message=(
                            f'{period} net profit ({p_period:,.0f}) exceeds FY{fiscal_year} Annual '
                            f'({float(ann_for_ytd.net_profit):,.0f}) and is >1.85x Q1; likely cumulative YTD leak'
                        ),
                    )
                )

        # Comparative consecutive Annual leak guard
        if period == 'Annual':
            prev_ann = next(
                (r for r in same_level if r.fiscal_year == fiscal_year - 1 and r.period == 'Annual'),
                None,
            )
            if (
                prev_ann is not None
                and rev is not None and rev > 0 and prev_ann.revenue is not None and float(prev_ann.revenue) > 0
                and ta is not None and ta > 0 and prev_ann.total_assets is not None and float(prev_ann.total_assets) > 0
                and _close(rev, float(prev_ann.revenue), mult, rel=0.0005)
                and _close(ta, float(prev_ann.total_assets), mult, rel=0.0005)
            ):
                issues.append(
                    ValidationIssue(
                        code='comparative_annual_leak',
                        message=f'FY{fiscal_year} Annual revenue and total assets match FY{fiscal_year - 1} Annual; likely comparative column leaked',
                    )
                )
        if comparative_fp_month is not None and fye_month is not None:
            if comparative_fp_month == fye_month:
                bs_prev = next(
                    (r for r in same_level if r.fiscal_year == fiscal_year - 1 and r.period == 'Annual'),
                    None,
                )
            else:
                bs_prev = next(
                    (r for r in same_level if r.fiscal_year == fiscal_year - 1 and r.period == period),
                    None,
                )
        elif period == 'Q1':
            bs_prev = next(
                (r for r in same_level if r.fiscal_year == fiscal_year - 1 and r.period == 'Annual'),
                None,
            )
        else:
            bs_prev = next(
                (r for r in same_level if r.fiscal_year == fiscal_year - 1 and r.period in (period, 'Annual')),
                None,
            )

        if bs_prev is not None:
            for ext_key, rep_attr in (
                ('total_assets', 'total_assets'),
                ('total_equity', 'total_equity'),
                ('total_liabilities', 'total_liabilities'),
            ):
                ext_val = group_comparative.get(ext_key) if level == 'Group' else None
                prev_val = getattr(bs_prev, rep_attr, None)
                if ext_val is not None and prev_val is not None and not _close(ext_val, prev_val, mult, rel=0.01):
                    same_sign = (ext_val == 0 and prev_val == 0) or ((ext_val >= 0) == (prev_val >= 0))
                    prev_verified = getattr(bs_prev, 'extraction_status', None) == 'auto_verified'
                    sev = 'warning' if ((not prev_verified) or (same_sign and _close(ext_val, prev_val, mult, rel=0.15))) else 'error'
                    issues.append(
                        ValidationIssue(
                            code='comparative_mismatch',
                            severity=sev,
                            message=f'Comparative {ext_key} ({ext_val:,.0f}) != stored {bs_prev.fiscal_year} {bs_prev.period} ({prev_val:,.0f})',
                        )
                    )

        flow_prev = next(
            (r for r in same_level if r.fiscal_year == fiscal_year - 1 and r.period == period),
            None,
        )
        if flow_prev is not None:
            flow_checks = [('revenue', 'revenue'), ('profit_for_period', 'net_profit')]
            if period in ('Annual', 'Q1'):
                flow_checks.append(('operating_cash_flow', 'operating_cash_flow'))
            for ext_key, rep_attr in flow_checks:
                ext_val = group_comparative.get(ext_key) if level == 'Group' else None
                prev_val = getattr(flow_prev, rep_attr, None)
                if ext_val is not None and prev_val is not None and not _close(ext_val, prev_val, mult, rel=0.01):
                    same_sign = (ext_val == 0 and prev_val == 0) or ((ext_val >= 0) == (prev_val >= 0))
                    prev_verified = getattr(flow_prev, 'extraction_status', None) == 'auto_verified'
                    cum_match = False
                    raw_cum = getattr(flow_prev, 'cumulative_values_json', None)
                    if raw_cum:
                        try:
                            cum_vals = json.loads(raw_cum).get('values') or {}
                            cv = cum_vals.get(ext_key)
                            if cv is not None and _close(ext_val, float(cv), mult, rel=0.02):
                                cum_match = True
                        except Exception:
                            cum_match = False
                    sev = 'warning' if ((not prev_verified) or cum_match or (same_sign and _close(ext_val, prev_val, mult, rel=0.15))) else 'error'
                    issues.append(
                        ValidationIssue(
                            code='comparative_mismatch',
                            severity=sev,
                            message=f'Comparative {ext_key} ({ext_val:,.0f}) != stored {flow_prev.fiscal_year} {flow_prev.period} ({prev_val:,.0f})',
                        )
                    )

        by_yr_period: Dict[str, ReportRecord] = {
            r.period: r for r in same_level if r.fiscal_year == fiscal_year
        }
        annual_rec = by_yr_period.get('Annual')
        if annual_rec is not None:
            # Q4 12-month Annual leak guard
            if (
                period == 'Q4'
                and rev is not None and rev > 0 and annual_rec.revenue is not None and float(annual_rec.revenue) > 0
                and p_period is not None and annual_rec.net_profit is not None
                and _close(rev, float(annual_rec.revenue), mult, rel=0.005)
                and _close(p_period, float(annual_rec.net_profit), mult, rel=0.005)
            ):
                issues.append(
                    ValidationIssue(
                        code='q4_annual_leak',
                        message=f'Q4 revenue ({rev:,.0f}) and net profit ({p_period:,.0f}) match FY{fiscal_year} Annual within 0.5%; likely 12-month column leaked into Q4',
                    )
                )
            q_recs: Dict[str, Dict[str, Optional[float]]] = {}
            for qk in ('Q1', 'Q2', 'Q3', 'Q4'):
                if qk in by_yr_period:
                    qr = by_yr_period[qk]
                    q_recs[qk] = {
                        'revenue': qr.revenue,
                        'net_profit': qr.net_profit,
                    }
            if period in ('Q1', 'Q2', 'Q3', 'Q4'):
                q_recs[period] = {
                    'revenue': primary.get('revenue'),
                    'net_profit': primary.get('profit_for_period'),
                }
            if len(q_recs) == 4:
                for field_name, ann_val in (
                    ('revenue', annual_rec.revenue),
                    ('net_profit', annual_rec.net_profit),
                ):
                    q_vals = [q_recs[qk][field_name] for qk in ('Q1', 'Q2', 'Q3', 'Q4')]
                    if ann_val is not None and all(v is not None for v in q_vals):
                        qv = [float(v) for v in q_vals if v is not None]
                        q_sum = sum(qv)
                        if not _close(q_sum, ann_val, mult, rel=0.02):
                            # Check if quarterly figures appear to be cumulative YTD instead of standalone 3M
                            ytd_explanation = False
                            if _close(qv[3], ann_val, mult, rel=0.03):
                                ytd_explanation = True
                            else:
                                # Check if subtracting prior quarter(s) for Q2/Q3/Q4 reconciles to Annual
                                for idx in (1, 2, 3):
                                    prior_sum = sum(qv[:idx])
                                    adj = q_sum - prior_sum
                                    if _close(adj, ann_val, mult, rel=0.03):
                                        ytd_explanation = True
                                        break
                            # Check if a DIFFERENT sibling quarter is a clear outlier poisoning the current quarter
                            sibling_outlier_lbl: Optional[str] = None
                            if period in ('Q1', 'Q2', 'Q3', 'Q4'):
                                q_keys = ('Q1', 'Q2', 'Q3', 'Q4')
                                cur_idx = q_keys.index(period)
                                abs_vals = [abs(v) for v in qv]
                                ann_q = abs(ann_val) / 4.0 if ann_val else 0.0
                                if ann_q > 0 and 0.45 * ann_q <= abs_vals[cur_idx] <= 1.85 * ann_q:
                                    # Look for a sibling quarter wildly off Annual/4 or marked needs_review
                                    for si, sqk in enumerate(q_keys):
                                        if si == cur_idx:
                                            continue
                                        s_rec = by_yr_period.get(sqk)
                                        s_status = getattr(s_rec, 'extraction_status', None) if s_rec is not None else None
                                        is_wild = abs_vals[si] > 1.85 * ann_q or abs_vals[si] < 0.40 * ann_q
                                        if is_wild or (s_status == 'needs_review' and abs(q_sum - ann_val) > 0.05 * abs(ann_val)):
                                            sibling_outlier_lbl = f'{sqk} ({qv[si]:,.0f})'
                                            break
                            rel_diff = abs(q_sum - ann_val) / max(abs(ann_val), 1.0)
                            if ytd_explanation:
                                issues.append(
                                    ValidationIssue(
                                        code='q_sum_vs_annual_mismatch',
                                        severity='warning',
                                        message=f'Sum of Q1..Q4 {field_name} ({q_sum:,.0f}) != Annual ({ann_val:,.0f}); likely cumulative YTD vs standalone 3M reporting',
                                    )
                                )
                            elif sibling_outlier_lbl is not None:
                                issues.append(
                                    ValidationIssue(
                                        code='q_sum_vs_annual_mismatch',
                                        severity='warning',
                                        message=(
                                            f'Sum of Q1..Q4 {field_name} ({q_sum:,.0f}) != Annual ({ann_val:,.0f}); '
                                            f'sibling {sibling_outlier_lbl} appears to be the outlier vs current {period} ({qv[cur_idx]:,.0f})'
                                        ),
                                    )
                                )
                            elif rel_diff <= 0.05:
                                issues.append(
                                    ValidationIssue(
                                        code='q_sum_vs_annual_mismatch',
                                        severity='warning',
                                        message=(
                                            f'Sum of Q1..Q4 {field_name} ({q_sum:,.0f}) != Annual ({ann_val:,.0f}) '
                                            f'({(q_sum - ann_val) / abs(ann_val) * 100:+.1f}% minor audited-vs-unaudited variance)'
                                        ),
                                    )
                                )
                            else:
                                issues.append(
                                    ValidationIssue(
                                        code='q_sum_vs_annual_mismatch',
                                        message=f'Sum of Q1..Q4 {field_name} ({q_sum:,.0f}) != Annual ({ann_val:,.0f})',
                                    )
                                )

    val_inputs = ValidatorInputs(
        level_used=level if level in ('Group', 'Company') else 'Group',
        per_field_levels=per_field_levels,
        profit_attributable_owners=p_owners,
        profit_for_period=p_period,
        shares_used=shares_outstanding,
        shares_breakdown=shares_breakdown or {},
        implied_eps=round(implied_eps, 4) if implied_eps is not None else None,
        reported_eps=eps_b,
        eps_diff_pct=eps_diff_pct,
    )
    # Sanity check: flag extracted share-count leading-digit truncation or >5x mismatch vs company quantity_issued
    ext_sh = primary.get('shares_outstanding')
    if ext_sh is not None and shares_outstanding is not None and ext_sh > 0 and shares_outstanding > 0:
        sh_ratio = max(ext_sh / shares_outstanding, shares_outstanding / ext_sh)
        ext_s = str(int(round(ext_sh)))
        ref_s = str(int(round(shares_outstanding)))
        is_leading_trunc = len(ext_s) < len(ref_s) and ref_s.endswith(ext_s)
        if is_leading_trunc or sh_ratio > 5.0:
            issues.append(
                ValidationIssue(
                    code='share_count_mismatch',
                    severity='warning',
                    message=f'Extracted shares_outstanding ({ext_sh:,.0f}) disagrees with reference quantity_issued ({shares_outstanding:,.0f})',
                )
            )
    return issues, val_inputs
