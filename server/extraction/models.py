from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field


class StrictBase(BaseModel):
    model_config = ConfigDict(extra='ignore')


class PdfClassification(StrictBase):
    pdf_path: str
    page_count: int
    has_text_layer: bool
    text_pages: int
    scanned_pages: int
    char_counts: List[int] = Field(default_factory=list)


class LocatedStatements(StrictBase):
    financial_position: List[int] = Field(default_factory=list)
    comprehensive_income: List[int] = Field(default_factory=list)
    cumulative_income: List[int] = Field(default_factory=list)
    cash_flows: List[int] = Field(default_factory=list)
    eps_pages: List[int] = Field(default_factory=list)
    printed_labels: Dict[int, str] = Field(default_factory=dict)
    income_period_modes: Dict[int, str] = Field(default_factory=dict)
    company_name_hint: Optional[str] = None
    shares_outstanding_hint: Optional[float] = None


class TableCell(StrictBase):
    col_index: int
    text: str
    value: Optional[float] = None
    is_note: bool = False
    is_dash: bool = False
    bbox: List[float] = Field(default_factory=list)


class TableRow(StrictBase):
    page_index: int
    printed_page_label: Optional[str] = None
    line_number: Optional[int] = None
    y0: float
    y1: float
    label: str
    label_bbox: List[float] = Field(default_factory=list)
    source_line_text: str
    section: Optional[str] = None
    cells: List[TableCell] = Field(default_factory=list)


class ColumnSpec(StrictBase):
    col_index: int
    x_center: float
    x_right: float
    x0: float
    x1: float
    entity_level: Literal['Group', 'Company', 'Unknown'] = 'Unknown'
    period_role: Literal['current', 'comparative', 'cumulative_current', 'cumulative_comparative', 'unknown'] = 'unknown'
    year: Optional[int] = None
    month: Optional[int] = None
    months_covered: Optional[int] = None
    header_text: str = ''


class ParsedStatementTable(StrictBase):
    statement_type: str
    page_indices: List[int] = Field(default_factory=list)
    columns: List[ColumnSpec] = Field(default_factory=list)
    rows: List[TableRow] = Field(default_factory=list)
    unit_label: Optional[str] = None
    unit_multiplier: Optional[int] = None
    period_duration: Optional[str] = None


class ValueProvenance(StrictBase):
    field_name: str
    value: Optional[float] = None
    raw_text: str
    pdf_path: str
    page_index: int
    printed_page_label: Optional[str] = None
    source_line_text: str
    bbox: List[float] = Field(default_factory=list)
    method: Literal['rule', 'learned_alias', 'layout_memory', 'manual', 'derived', 'ai_verified'] = 'rule'
    confidence: float = 1.0
    statement_type: str
    section_name: Optional[str] = None
    period_role: str = 'current'


class ValidationIssue(StrictBase):
    code: str
    message: str
    severity: Literal['error', 'warning'] = 'error'
    details: Optional[Dict[str, Any]] = None


class ValidatorInputs(StrictBase):
    level_used: Literal['Group', 'Company'] = 'Group'
    per_field_levels: Dict[str, str] = Field(default_factory=dict)
    profit_attributable_owners: Optional[float] = None
    profit_for_period: Optional[float] = None
    shares_used: Optional[float] = None
    shares_breakdown: Dict[str, float] = Field(default_factory=dict)
    implied_eps: Optional[float] = None
    reported_eps: Optional[float] = None
    eps_diff_pct: Optional[float] = None


class ExtractionResult(StrictBase):
    pdf_path: str
    symbol: Optional[str] = None
    classification: PdfClassification
    located: LocatedStatements
    profile_used: str = 'general'
    unit_label: Optional[str] = None
    unit_multiplier: Optional[int] = None
    unit_source: str = 'unconfirmed'
    fiscal_year: Optional[int] = None
    period: Optional[str] = None
    period_end_date: Optional[str] = None
    months_covered: Optional[int] = None
    fiscal_year_end_month: Optional[int] = None
    level: Literal['Group', 'Company'] = 'Group'
    group_current: Dict[str, Optional[float]] = Field(default_factory=dict)
    group_comparative: Dict[str, Optional[float]] = Field(default_factory=dict)
    group_cumulative: Dict[str, Optional[float]] = Field(default_factory=dict)
    cumulative_months_covered: Optional[int] = None
    company_current: Dict[str, Optional[float]] = Field(default_factory=dict)
    company_comparative: Dict[str, Optional[float]] = Field(default_factory=dict)
    group_current_raw: Dict[str, Optional[float]] = Field(default_factory=dict)
    group_comparative_raw: Dict[str, Optional[float]] = Field(default_factory=dict)
    company_current_raw: Dict[str, Optional[float]] = Field(default_factory=dict)
    validator_inputs: Optional[ValidatorInputs] = None
    provenance: Dict[str, ValueProvenance] = Field(default_factory=dict)
    validation_issues: List[ValidationIssue] = Field(default_factory=list)
    extraction_status: Literal['auto_verified', 'needs_review'] = 'needs_review'
    report_payload: Optional[Dict[str, Any]] = None
    reused_layout_ids: List[str] = Field(default_factory=list)
    layout_snapshot: Dict[str, Dict[str, Any]] = Field(default_factory=dict)
