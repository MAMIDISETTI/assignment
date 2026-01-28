"""
Prompt versions for LLM-based email extraction.
Shows evolution from basic to comprehensive extraction.
"""

def get_prompt_v1(subject: str, body: str, ports_reference: str) -> str:
    """
    v1: Basic extraction prompt
    Initial attempt - minimal instructions
    """
    return f"""
Extract shipment details from this email.

Subject: {subject}
Body: {body}

Return JSON with: origin_port_code, destination_port_code, incoterm, cargo_weight_kg, cargo_cbm, is_dangerous
"""


def get_prompt_v2(subject: str, body: str, ports_reference: str) -> str:
    """
    v2: Added UN/LOCODE examples and port reference
    Improved port code extraction with reference data
    """
    return f"""
You are extracting shipment details from a freight forwarding email.

PORT REFERENCE (UN/LOCODE format - 5 letters: 2-letter country + 3-letter location):
{ports_reference}

EMAIL:
Subject: {subject}
Body: {body}

INSTRUCTIONS:
- Extract ONLY the FIRST shipment mentioned
- Use UN/LOCODE format for port codes (5 letters)
- Match port names from the reference list
- Return ONLY raw JSON, no markdown, no explanations

Return JSON with these exact keys:
{{
  "origin_port_code": "5-letter code or null",
  "destination_port_code": "5-letter code or null",
  "incoterm": "FOB, CIF, CFR, EXW, DDP, DAP, FCA, CPT, CIP, DPU or null",
  "cargo_weight_kg": number or null,
  "cargo_cbm": number or null,
  "is_dangerous": true or false
}}
"""


def get_prompt_v3(subject: str, body: str, ports_reference: str) -> str:
    """
    v3: Comprehensive prompt with all business rules
    Final version with explicit rules for all edge cases
    """
    return f"""
You are a data extraction system for freight forwarding emails. Extract shipment details following these STRICT rules.

PORT REFERENCE (UN/LOCODE format - 5 letters: 2-letter country + 3-letter location):
{ports_reference}

EMAIL:
Subject: {subject}
Body: {body}

CRITICAL RULES:
1. EXTRACT ONLY THE FIRST SHIPMENT - If multiple shipments are mentioned, extract only the first one from the email body.
2. BODY TAKES PRECEDENCE - If subject and body conflict, use information from the body.
3. PORT CODES - Must be 5-letter UN/LOCODE format. Match port names from the reference list. If port not found, use null.
4. INCOTERMS - Valid: FOB, CIF, CFR, EXW, DDP, DAP, FCA, CPT, CIP, DPU. If not mentioned or ambiguous, use null (will default to FOB in post-processing).
5. DANGEROUS GOODS - Set is_dangerous=true if email contains: "DG", "dangerous", "hazardous", "Class" + number (e.g., "Class 3", "Class 9"), "IMO", "IMDG". Set is_dangerous=false if contains negations: "non-hazardous", "non-DG", "not dangerous", "non hazardous" (with or without hyphen). If no mention, set false.
6. WEIGHT UNITS - Extract weight in kg. If mentioned in lbs, convert (lbs × 0.453592). If mentioned in tonnes/MT, convert (tonnes × 1000). Round to 2 decimal places.
7. CBM - Extract cargo volume in CBM. Round to 2 decimal places. Do NOT calculate from dimensions.
8. TBD/N/A - If weight or CBM is "TBD", "N/A", "to be confirmed", extract as null.
9. ZERO VALUES - If explicitly "0 kg" or "0 CBM", extract as 0, not null.
10. MULTIPLE PORTS - Use origin→destination pair, ignore intermediate/transshipment ports.

OUTPUT FORMAT:
- Return ONLY raw JSON, no markdown fences, no explanations
- Use null for missing values (not empty strings or 0)
- Use exact JSON keys below

Return JSON with these exact keys:
{{
  "origin_port_code": "5-letter UN/LOCODE or null",
  "destination_port_code": "5-letter UN/LOCODE or null",
  "incoterm": "FOB/CIF/CFR/EXW/DDP/DAP/FCA/CPT/CIP/DPU or null",
  "cargo_weight_kg": number or null,
  "cargo_cbm": number or null,
  "is_dangerous": true or false
}}
"""
