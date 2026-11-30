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


# --- Pydantic Schema (Enforces exact JSON structure) ---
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


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def extract_pdf_text(pdf_bytes: bytes) -> str:
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    return "\n".join(page.get_text("text") for page in doc)


def parse_team_with_gemini(faction_name: str, pdf_text: str, existing_json: str) -> str:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    prompt = f"""
    Extract all rules, operatives, weapon profiles, unique actions, abilities,
    strategy ploys, firefight ploys, and faction equipment for {faction_name}
    from the official Games Workshop Kill Team PDF text below.
    Preserve tactical_notes and point_value_weight values from the existing JSON where applicable.

    EXISTING JSON REFERENCE:
    {existing_json}

    OFFICIAL PDF TEXT:
    {pdf_text}
    """
    models_to_try = ["gemini-3.8-flash", "gemini-3.5-flash-lite"]
    last_error = None

    for model_name in models_to_try:
        try:
            print(f"[API] Trying {model_name}...")
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config={
                    "response_mime_type": "application/json",
                    "response_schema": TeamSchema,
                    "temperature": 0.1,
                },
            )
            return response.text
        except ServerError as e:
            print(f"[WARN] {model_name} unavailable ({e}), falling back...")
            last_error = e

    raise last_error


def main() -> None:
    RAW_PDF_DIR.mkdir(parents=True, exist_ok=True)
    sources = json.loads(SOURCES_FILE.read_text(encoding="utf-8"))
    updated_any = False

    for team_key, info in sources["teams"].items():
        url = info["pdf_url"]
        if "REPLACE_WITH" in url:
            print(f"[SKIP] {team_key}: Placeholder URL in data/sources.json")
            continue

        print(f"[CHECK] Downloading {info['faction_name']} PDF...")
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        pdf_bytes = resp.content
        new_hash = compute_sha256(pdf_bytes)

        if new_hash == info.get("last_sha256"):
            print(f"[OK] {info['faction_name']} is already up to date.")
            continue

        print(f"[UPDATE] New version detected for {info['faction_name']}! Parsing...")
        pdf_path = RAW_PDF_DIR / f"{team_key}.pdf"
        pdf_path.write_bytes(pdf_bytes)

        output_path = ROOT_DIR / info["output_json"]
        existing_json = output_path.read_text(encoding="utf-8") if output_path.exists() else "{}"

        raw_text = extract_pdf_text(pdf_bytes)
        structured_json = parse_team_with_gemini(info["faction_name"], raw_text, existing_json)

        # Pretty-print and write updated JSON
        parsed_obj = json.loads(structured_json)
        output_path.write_text(json.dumps(parsed_obj, indent=2) + "\n", encoding="utf-8")

        info["last_sha256"] = new_hash
        updated_any = True
        print(f"[SAVED] Updated {info['output_json']}")

    if updated_any:
        SOURCES_FILE.write_text(json.dumps(sources, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
