"""
Automated Kill Team rules & datacard updater.

Official source of truth for all tracked PDFs:
https://www.warhammer-community.com/en-gb/downloads/kill-team/
"""

import hashlib
import json
import os
from pathlib import Path
import fitz  # PyMuPDF
import requests
from dotenv import load_dotenv
from google import genai
from google.genai.errors import ServerError
from pydantic import BaseModel, Field

load_dotenv()

ROOT_DIR = Path(__file__).resolve().parent.parent
SOURCES_FILE = ROOT_DIR / "data" / "sources.json"
RAW_PDF_DIR = ROOT_DIR / "data" / "raw_pdfs"


# =====================================================================
# 1. TEAM SCHEMAS (data/teams/*.json)
# =====================================================================
class Stats(BaseModel):
    apl: int
    move_inches: int
    save: str
    wounds: int


class Weapon(BaseModel):
    name: str
    type: str
    attacks: int
    hit: str
    damage_normal: int
    damage_critical: int
    special_rules: list[str]


class Action(BaseModel):
    name: str
    ap_cost: int
    description: str


class Ability(BaseModel):
    name: str
    description: str


class Operative(BaseModel):
    id: str
    name: str
    keywords: list[str]
    stats: Stats
    point_value_weight: int = Field(description="1-10 tactical importance score")
    weapons: list[Weapon]
    unique_actions: list[Action]
    abilities: list[Ability]


class FactionRule(BaseModel):
    name: str
    category: str
    description: str
    tactical_notes: str = ""


class Ploy(BaseModel):
    name: str
    cp_cost: int
    timing: str
    description: str


class Equipment(BaseModel):
    name: str
    description: str


class TeamSchema(BaseModel):
    faction_name: str
    version: str
    archetypes: list[str]
    faction_rules: list[FactionRule]
    operatives: list[Operative]
    strategy_ploys: list[Ploy]
    firefight_ploys: list[Ploy]
    faction_equipment: list[Equipment]


# =====================================================================
# 2. OPS & CORE RULES SCHEMAS (data/ops/*.json)
# =====================================================================

# --- Approved Ops Schema (matches your data/ops/approved_ops.json) ---
class ScoringRules(BaseModel):
    max_vp_per_category: int
    turning_points: int
    crit_op_starts_scoring: int


class KillOpRules(BaseModel):
    description: str
    tactical_notes: str = ""


class MissionAction(BaseModel):
    name: str
    ap_cost: int
    restrictions: str


class CritOp(BaseModel):
    id: str
    name: str
    mission_action: MissionAction
    scoring_conditions: list[str]


class TacOp(BaseModel):
    id: str
    name: str
    archetype: str
    reveal_timing: str
    scoring_conditions: str
    tactical_notes: str = ""


class TacOpsByArchetype(BaseModel):
    Recon: list[TacOp] = []
    Seek_and_Destroy: list[TacOp] = Field(default=[], alias="Seek & Destroy")
    Security: list[TacOp] = []
    Infiltration: list[TacOp] = []


class ApprovedOpsSchema(BaseModel):
    pack_name: str
    version: str
    scoring_rules: ScoringRules
    kill_op_rules: KillOpRules
    crit_ops: list[CritOp]
    tac_ops: TacOpsByArchetype


# --- Lite Rules Schema (data/ops/lite_rules.json) ---
class CPGain(BaseModel):
    initiative_player: int
    non_initiative_player: int


class GamePhase(BaseModel):
    name: str
    steps: list[str]


class GameStructure(BaseModel):
    turning_points: int
    starting_cp: int
    tp1_cp_gain: int
    subsequent_cp_gain: CPGain
    phases: list[GamePhase]
    tactical_notes: str = ""


class OrderRule(BaseModel):
    allowed_actions: str
    valid_target_condition: str


class VisibilityAndCover(BaseModel):
    visible: str
    cover: str
    tactical_notes: str = ""


class OrdersAndTargeting(BaseModel):
    Engage: OrderRule
    Conceal: OrderRule
    visibility_and_cover: VisibilityAndCover


class UniversalAction(BaseModel):
    id: str
    name: str
    ap_cost: int
    restrictions: str
    description: str


class UniversalPloy(BaseModel):
    id: str
    name: str
    type: str
    cp_cost: int
    restrictions: str
    description: str


class DamageStates(BaseModel):
    wounded: str
    injured: str
    incapacitated: str


class WeaponRuleEntry(BaseModel):
    name: str
    description: str


class CoreRulesSchema(BaseModel):
    pack_name: str
    version: str
    game_structure: GameStructure
    orders_and_targeting: OrdersAndTargeting
    universal_actions: list[UniversalAction]
    universal_ploys: list[UniversalPloy]
    damage_states: DamageStates
    weapon_rules: list[WeaponRuleEntry]


# --- Universal Equipment Schema (data/ops/universal_equipment.json) ---
class UniversalEquipmentItem(BaseModel):
    name: str
    category: str
    description: str
    restrictions: str = ""
    tactical_notes: str = ""


class UniversalEquipmentSchema(BaseModel):
    document_title: str
    version: str
    items: list[UniversalEquipmentItem]


# Maps keys in sources.json["documents"] to their exact Pydantic schema
DOCUMENT_SCHEMAS = {
    "approved_ops_update_log": ApprovedOpsSchema,
    "lite_rules": CoreRulesSchema,
    "universal_equipment": UniversalEquipmentSchema,
}


# =====================================================================
# 3. CORE PIPELINE FUNCTIONS
# =====================================================================
def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_pdf_text(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    return "\n".join(page.get_text("text") for page in doc)


def parse_with_gemini(
    label: str,
    pdf_text: str,
    existing_json: str,
    schema_cls: type[BaseModel],
) -> str:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    Extract all official Kill Team rules, profiles, actions, ploys, and details
    for {label} from the Games Workshop Kill Team PDF text below.
    Preserve tactical_notes, point_value_weight, and any existing structured entries
    from the existing JSON reference where the PDF does not override them.

    EXISTING JSON REFERENCE:
    {existing_json}

    OFFICIAL PDF TEXT:
    {pdf_text}
    """
    models_to_try = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    last_error = None

    for model_name in models_to_try:
        try:
            print(f"[API] Trying {model_name} for {label}...")
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": schema_cls,
                    "temperature": 0.1,
                },
            )
            return response.text
        except ServerError as e:
            print(f"[WARN] {model_name} unavailable ({e}), falling back...")
            last_error = e

    raise last_error


def process_entry(
    key: str,
    info: dict,
    label_key: str,
    schema_cls: type[BaseModel],
) -> bool:
    url = info["pdf_url"]
    label = info[label_key]

    if "REPLACE_WITH" in url:
        print(f"[SKIP] {key}: Placeholder URL in data/sources.json")
        return False

    print(f"[CHECK] Downloading {label} PDF...")
    resp = requests.get(url, timeout=30)
    resp.raise_for_status()
    pdf_bytes = resp.content
    new_hash = compute_sha256(pdf_bytes)

    if new_hash == info.get("last_sha256"):
        print(f"[OK] {label} is already up to date.")
        return False

    print(f"[UPDATE] New version detected for {label}! Parsing...")
    pdf_path = RAW_PDF_DIR / f"{key}.pdf"
    pdf_path.write_bytes(pdf_bytes)

    output_path = ROOT_DIR / info["output_json"]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    existing_json = output_path.read_text(encoding="utf-8") if output_path.exists() else "{}"

    raw_text = extract_pdf_text(pdf_bytes)
    structured_json = parse_with_gemini(label, raw_text, existing_json, schema_cls)

    # Pretty-print and write updated JSON (by_alias preserves "Seek & Destroy")
    parsed_obj = schema_cls.model_validate_json(structured_json)
    output_path.write_text(
        parsed_obj.model_dump_json(indent=2, by_alias=True) + "\n",
        encoding="utf-8",
    )

    info["last_sha256"] = new_hash
    print(f"[SAVED] Updated {info['output_json']}")
    return True


def main() -> None:
    RAW_PDF_DIR.mkdir(parents=True, exist_ok=True)
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    updated_any = False

    # 1. Process Faction Teams
    for team_key, info in sources.get("teams", {}).items():
        if process_entry(team_key, info, "faction_name", TeamSchema):
            updated_any = True

    # 2. Process Ops & Core Rules Documents
    for doc_key, info in sources.get("documents", {}).items():
        schema_cls = DOCUMENT_SCHEMAS.get(doc_key)
        if not schema_cls:
            print(f"[SKIP] {doc_key}: No Pydantic schema mapped in DOCUMENT_SCHEMAS")
            continue
        if process_entry(doc_key, info, "title", schema_cls):
            updated_any = True

    if updated_any:
        SOURCES_FILE.write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
