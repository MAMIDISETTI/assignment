"""
Main extraction script for email shipment data extraction.
Uses Groq LLM API with retry logic and comprehensive post-processing.
"""

import json
import os
import time
import re
from typing import Optional, Dict, Any

from groq import Groq
from dotenv import load_dotenv
from tqdm import tqdm

from schemas import EmailExtraction
from prompts import get_prompt_v3

# =====================
# Configuration
# =====================
load_dotenv()
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

VALID_INCOTERMS = {"FOB", "CIF", "CFR", "EXW", "DDP", "DAP", "FCA", "CPT", "CIP", "DPU"}

# Dangerous goods keywords
DG_POSITIVE_KEYWORDS = [
    r"\bDG\b",
    r"\bdangerous\b",
    r"\bhazardous\b",
    r"\bClass\s+\d+",  # Class 3, Class 9, etc.
    r"\bIMO\b",
    r"\bIMDG\b"
]

DG_NEGATIVE_KEYWORDS = [
    r"non[- ]?hazardous",
    r"non[- ]?DG",
    r"not\s+dangerous",
    r"non\s+hazardous"
]


# =====================
# JSON Extraction
# =====================
def extract_json(text: str) -> Optional[Dict[str, Any]]:
    """
    Safely extract JSON from LLM response.
    Handles markdown code fences and extra text.
    """
    if not text:
        return None

    # Remove markdown code fences
    text = text.replace("```json", "").replace("```", "").strip()

    # Try direct parsing
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Try to find JSON object boundaries
    start = text.find("{")
    end = text.rfind("}")

    if start == -1 or end == -1:
        return None

    try:
        return json.loads(text[start:end+1])
    except json.JSONDecodeError:
        return None


# =====================
# Unit Conversion & Normalization
# =====================
def normalize_weight(email_text: str, value: Any) -> Optional[float]:
    """
    Normalize weight to kg and handle unit conversions.
    Checks email text for unit indicators as fallback.
    """
    if value is None:
        return None
    
    # Check if value is already a number
    try:
        weight_value = float(value)
    except (ValueError, TypeError):
        return None
    
    email_lower = email_text.lower()
    
    # Check for TBD/N/A in email text
    if any(term in email_lower for term in ["tbd", "n/a", "to be confirmed", "tbc"]):
        return None
    
    # Extract weight mention from email to detect units
    # Look for patterns like "500 lbs", "2 tonnes", "1000 kg"
    weight_patterns = [
        (r"(\d+(?:\.\d+)?)\s*(?:lbs?|pounds?)", 0.453592),  # lbs to kg
        (r"(\d+(?:\.\d+)?)\s*(?:tonnes?|mt|metric\s+tons?)", 1000),  # tonnes to kg
    ]
    
    for pattern, multiplier in weight_patterns:
        matches = re.findall(pattern, email_lower)
        if matches:
            # If we found lbs/tonnes in email and value matches, convert
            for match in matches:
                if abs(float(match) - weight_value) < 0.01:  # Value matches
                    return round(weight_value * multiplier, 2)
    
    # Already in kg or no unit specified (assume kg, LLM should have converted)
    return round(weight_value, 2)


def normalize_cbm(cbm_value: Any) -> Optional[float]:
    """
    Normalize CBM value, handle TBD/N/A, and round to 2 decimals.
    """
    if cbm_value is None:
        return None
    
    if isinstance(cbm_value, str):
        cbm_lower = cbm_value.lower()
        if any(term in cbm_lower for term in ["tbd", "n/a", "to be confirmed", "tbc"]):
            return None
        try:
            cbm_value = float(cbm_value)
        except (ValueError, TypeError):
            return None
    
    if isinstance(cbm_value, (int, float)):
        # Round to 2 decimal places
        return round(float(cbm_value), 2)
    
    return None


# =====================
# Dangerous Goods Detection
# =====================
def detect_dangerous_goods(subject: str, body: str) -> bool:
    """
    Detect dangerous goods from email content.
    Checks for positive and negative keywords.
    """
    text = f"{subject} {body}".lower()
    
    # Check negative keywords first (explicit negations)
    for pattern in DG_NEGATIVE_KEYWORDS:
        if re.search(pattern, text, re.IGNORECASE):
            return False
    
    # Check positive keywords
    for pattern in DG_POSITIVE_KEYWORDS:
        if re.search(pattern, text, re.IGNORECASE):
            return True
    
    return False


# =====================
# LLM API Call with Retry
# =====================
def call_llm(prompt: str, retries: int = 3) -> Optional[str]:
    """
    Call Groq LLM API with exponential backoff retry logic.
    """
    for attempt in range(retries):
        try:
            response = client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=[{"role": "user", "content": prompt}],
                temperature=0  # Required for reproducibility
            )
            return response.choices[0].message.content
        except Exception as e:
            if attempt < retries - 1:
                wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                time.sleep(wait_time)
            else:
                print(f"⚠️  LLM call failed after {retries} attempts: {e}")
                return None
    return None


# =====================
# Post-Processing
# =====================
def post_process_extraction(
    parsed: Dict[str, Any],
    subject: str,
    body: str,
    port_map: Dict[str, str]
) -> Dict[str, Any]:
    """
    Post-process LLM extraction with business rules.
    """
    origin_code = parsed.get("origin_port_code")
    dest_code = parsed.get("destination_port_code")
    
    # Product line determination (rule-based)
    if origin_code and origin_code.startswith("IN"):
        product_line = "pl_sea_export_lcl"
    elif dest_code and dest_code.startswith("IN"):
        product_line = "pl_sea_import_lcl"
    else:
        product_line = None
    
    # Incoterm validation and default
    incoterm = parsed.get("incoterm")
    if incoterm:
        incoterm = incoterm.upper().strip()
        if incoterm not in VALID_INCOTERMS:
            incoterm = "FOB"  # Default to FOB
    else:
        incoterm = "FOB"  # Default to FOB if not mentioned
    
    # Weight normalization
    cargo_weight_kg = parsed.get("cargo_weight_kg")
    if cargo_weight_kg is not None:
        # Check email text for unit conversion (fallback)
        email_text = f"{subject} {body}"
        cargo_weight_kg = normalize_weight(email_text, cargo_weight_kg)
        # Validate positive number
        if cargo_weight_kg is not None and cargo_weight_kg < 0:
            cargo_weight_kg = None
    
    # CBM normalization
    cargo_cbm = normalize_cbm(parsed.get("cargo_cbm"))
    if cargo_cbm is not None:
        # Sanity check: CBM should be reasonable (max 100)
        if cargo_cbm > 100:
            cargo_cbm = None
        elif cargo_cbm < 0:
            cargo_cbm = None
    
    # Dangerous goods detection (combine LLM output with rule-based check)
    llm_dangerous = parsed.get("is_dangerous", False)
    rule_dangerous = detect_dangerous_goods(subject, body)
    is_dangerous = llm_dangerous or rule_dangerous
    
    # Build final result
    result = {
        "id": "",  # Will be set by caller
        "product_line": product_line,
        "origin_port_code": origin_code if origin_code else None,
        "origin_port_name": port_map.get(origin_code) if origin_code else None,
        "destination_port_code": dest_code if dest_code else None,
        "destination_port_name": port_map.get(dest_code) if dest_code else None,
        "incoterm": incoterm,
        "cargo_weight_kg": cargo_weight_kg,
        "cargo_cbm": cargo_cbm,
        "is_dangerous": bool(is_dangerous)
    }
    
    return result


# =====================
# Main Extraction Function
# =====================
def main():
    """
    Main extraction pipeline.
    """
    # Load input data
    with open("emails_input.json", "r", encoding="utf-8") as f:
        emails = json.load(f)
    
    with open("port_codes_reference.json", "r", encoding="utf-8") as f:
        ports = json.load(f)
    
    # Build port code to name mapping
    port_map = {}
    for port in ports:
        code = port.get("code")
        name = port.get("name")
        if code and name:
            # Use first name if multiple codes map to same name
            if code not in port_map:
                port_map[code] = name
    
    ports_text = json.dumps(ports, indent=2)
    
    results = []
    
    # Process each email
    for email in tqdm(emails, desc="Processing emails"):
        email_id = email.get("id", "")
        subject = email.get("subject", "")
        body = email.get("body", "")
        
        # Default empty result
        empty_result = {
            "id": email_id,
            "product_line": None,
            "origin_port_code": None,
            "origin_port_name": None,
            "destination_port_code": None,
            "destination_port_name": None,
            "incoterm": "FOB",  # Default
            "cargo_weight_kg": None,
            "cargo_cbm": None,
            "is_dangerous": False
        }
        
        # Call LLM
        prompt = get_prompt_v3(subject, body, ports_text)
        output = call_llm(prompt)
        
        if not output:
            results.append(empty_result)
            continue
        
        # Parse JSON
        parsed = extract_json(output)
        if not parsed:
            results.append(empty_result)
            continue
        
        # Post-process
        try:
            processed = post_process_extraction(parsed, subject, body, port_map)
            processed["id"] = email_id
            
            # Validate with Pydantic
            result = EmailExtraction(**processed)
            results.append(result.dict())
        except Exception as e:
            print(f"⚠️  Error processing {email_id}: {e}")
            results.append(empty_result)
    
    # Save results
    with open("output.json", "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    
    print(f"\n✅ Successfully processed {len(results)} emails")
    print("✅ output.json generated")


if __name__ == "__main__":
    main()
