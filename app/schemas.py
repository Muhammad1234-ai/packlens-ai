from datetime import date, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class WeightUnit(str, Enum):
    G = "g"
    KG = "kg"
    ML = "ml"
    L = "l"
    PCS = "pcs"


class LanguageCode(str, Enum):
    UZ = "uz"
    RU = "ru"
    EN = "en"
    TR = "tr"
    KK = "kk"
    OTHER = "other"


class PackSide(str, Enum):
    FRONT = "front"
    BACK = "back"
    LEFT_SIDE = "left_side"
    RIGHT_SIDE = "right_side"
    TOP = "top"
    BOTTOM = "bottom"
    UNKNOWN = "unknown"


class QualityStatus(str, Enum):
    GOOD = "good"
    ACCEPTABLE = "acceptable"
    UNUSABLE = "unusable"


class QualityIssue(str, Enum):
    BLURRY = "blurry"
    CROPPED = "cropped"
    GLARE = "glare"
    LOW_LIGHT = "low_light"
    OBSTRUCTED = "obstructed"
    WRONG_ANGLE = "wrong_angle"
    MISSING_BACK_SIDE = "missing_back_side"


class AllergenCode(str, Enum):
    MILK = "milk"
    EGGS = "eggs"
    PEANUTS = "peanuts"
    TREE_NUTS = "tree_nuts"
    SOY = "soy"
    GLUTEN = "gluten"
    FISH = "fish"
    SHELLFISH = "shellfish"
    SESAME = "sesame"
    SULFITES = "sulfites"
    OTHER = "other"


class JobStatus(str, Enum):
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class NetWeight(BaseModel):
    raw: str = Field(
        description="Exact weight or volume printed on the package, e.g. '500 g' or '2 x 250 ml'."
    )
    value: float | None = Field(
        default=None,
        description="Total numeric quantity if unambiguous (e.g. 500.0 for '2 x 250 ml'), else null.",
    )
    unit: WeightUnit | None = Field(
        default=None,
        description="Normalized unit matching value, else null.",
    )


class LabelExtraction(BaseModel):
    """Schema strictly representing what the multimodal LLM can observe from media."""

    product_name: str | None = Field(
        default=None,
        description="Primary product name as printed on the package (may keep dual UZ/RU text). Null if unreadable or not visible.",
    )
    product_name_en: str | None = Field(
        default=None,
        description="Concise English name for catalog search if product_name is visible, else null.",
    )
    brand: str | None = Field(
        default=None,
        description="Brand or manufacturer name if clearly visible, else null.",
    )
    category: str | None = Field(
        default=None,
        description="Short lowercase retail category (e.g. 'dairy', 'beverage', 'snack'), else null.",
    )
    net_weight: NetWeight | None = Field(
        default=None,
        description="Net weight or volume if visible, else null.",
    )
    expiry_date_raw: str | None = Field(
        default=None,
        description="Exact printed expiration / best-before text (e.g. '12.05.2027', '05/27'). Null if missing or unreadable.",
    )
    expiry_date_iso: str | None = Field(
        default=None,
        description="Expiration date formatted as YYYY-MM-DD ONLY if day, month, and year are unambiguous. Otherwise null.",
    )
    production_date_raw: str | None = Field(
        default=None,
        description="Exact printed manufacture/production date text if visible, else null.",
    )
    production_date_iso: str | None = Field(
        default=None,
        description="Production date formatted as YYYY-MM-DD ONLY if unambiguous. Otherwise null.",
    )
    shelf_life_text: str | None = Field(
        default=None,
        description="Relative shelf life text if printed (e.g. '6 months from production date'), else null.",
    )
    ingredients_raw: str | None = Field(
        default=None,
        description="Full ingredients text copied from the most complete readable language on the label. Null if not visible or cut off.",
    )
    allergens: list[AllergenCode] | None = Field(
        default=None,
        description=(
            "Canonical allergen codes found in ingredients or allergen warnings. "
            "Use [] ONLY if ingredients/allergen info is clearly visible and contains none. "
            "Use null if the ingredients panel is missing, cropped, or unreadable."
        ),
    )
    barcode: str | None = Field(
        default=None,
        description="Numeric barcode (e.g. EAN-13 / EAN-8) only if all digits are clearly readable, else null.",
    )
    detected_languages: list[LanguageCode] = Field(
        default_factory=list,
        description="Languages visibly printed on the package label.",
    )
    visible_sides: list[PackSide] = Field(
        default_factory=list,
        description="Which package sides are visible across the uploaded image or video frames.",
    )
    quality_status: QualityStatus = Field(
        description="Overall readability rating of the provided media for catalog QA.",
    )
    quality_issues: list[QualityIssue] = Field(
        default_factory=list,
        description="Observed visual or completeness issues. Empty list if none.",
    )
    retake_instruction: str | None = Field(
        default=None,
        description="One short actionable instruction for the user if retake or another angle is needed, else null.",
    )


class ProductLabelAnalysis(BaseModel):
    """Enriched result combining LLM perception with deterministic Python QA checks."""

    extraction: LabelExtraction
    parsed_expiry_date: date | None = None
    parsed_production_date: date | None = None
    is_expired: bool | None = None
    days_until_expiry: int | None = None
    missing_fields: list[str] = Field(default_factory=list)
    needs_retake: bool = False


class ScanMetadata(BaseModel):
    scan_id: UUID
    media_type: Literal["image", "video"]
    file_hash: str
    cache_hit: bool
    model_name: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    frames_analyzed: int = 1
    created_at: datetime


class ScanResponse(BaseModel):
    status: Literal["completed"] = "completed"
    metadata: ScanMetadata
    result: ProductLabelAnalysis


class VideoJobResponse(BaseModel):
    job_id: UUID
    status: JobStatus
    cache_hit: bool = False
    scan_id: UUID | None = None


class JobStatusResponse(BaseModel):
    job_id: UUID
    status: JobStatus
    error_code: str | None = None
    error_message: str | None = None
    result: ScanResponse | None = None


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    model_name: str
    database_connected: bool