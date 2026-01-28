

import json
from typing import Any, Optional


# Fields to evaluate (excluding 'id')
FIELDS = [
    "product_line",
    "origin_port_code",
    "origin_port_name",
    "destination_port_code",
    "destination_port_name",
    "incoterm",
    "cargo_weight_kg",
    "cargo_cbm",
    "is_dangerous"
]


def normalize_value(value: Any) -> Any:
    """
    Normalize value for comparison:
    - Strings: lowercase, strip whitespace
    - Floats: round to 2 decimal places
    - None: keep as None
    """
    if value is None:
        return None
    
    if isinstance(value, str):
        return value.strip().lower()
    
    if isinstance(value, (int, float)):
        return round(float(value), 2)
    
    if isinstance(value, bool):
        return value
    
    return value


def values_match(extracted: Any, ground_truth: Any) -> bool:
    """
    Compare two values with proper normalization.
    """
    norm_extracted = normalize_value(extracted)
    norm_gt = normalize_value(ground_truth)
    
    return norm_extracted == norm_gt


def evaluate():
    """
    Evaluate extraction accuracy against ground truth.
    """
    # Load results
    with open("output.json", "r", encoding="utf-8") as f:
        output = json.load(f)
    
    with open("ground_truth.json", "r", encoding="utf-8") as f:
        ground_truth = json.load(f)
    
    # Create ground truth lookup by ID
    gt_dict = {item["id"]: item for item in ground_truth}
    
    # Initialize counters
    field_correct = {field: 0 for field in FIELDS}
    field_total = {field: 0 for field in FIELDS}
    total_emails = len(output)
    
    # Evaluate each email
    for result in output:
        email_id = result.get("id")
        gt = gt_dict.get(email_id)
        
        if not gt:
            print(f"⚠️  Warning: No ground truth found for {email_id}")
            continue
        
        for field in FIELDS:
            field_total[field] += 1
            extracted_value = result.get(field)
            gt_value = gt.get(field)
            
            if values_match(extracted_value, gt_value):
                field_correct[field] += 1
    
    # Calculate and print metrics
    print("\n" + "="*60)
    print("ACCURACY REPORT")
    print("="*60)
    print(f"\nTotal emails evaluated: {total_emails}\n")
    
    print("Field-wise Accuracy:")
    print("-" * 60)
    
    for field in FIELDS:
        correct = field_correct[field]
        total = field_total[field]
        accuracy = (correct / total * 100) if total > 0 else 0.0
        print(f"{field:30s}: {accuracy:6.2f}% ({correct}/{total})")
    
    # Overall accuracy
    total_correct = sum(field_correct.values())
    total_fields = sum(field_total.values())
    overall_accuracy = (total_correct / total_fields * 100) if total_fields > 0 else 0.0
    
    print("-" * 60)
    print(f"{'Overall Accuracy':30s}: {overall_accuracy:6.2f}% ({total_correct}/{total_fields})")
    print("="*60)
    
    # Detailed breakdown for debugging
    print("\nDetailed Breakdown by Email:")
    print("-" * 60)
    
    for result in output[:10]:  # Show first 10 for debugging
        email_id = result.get("id")
        gt = gt_dict.get(email_id)
        
        if not gt:
            continue
        
        print(f"\n{email_id}:")
        for field in FIELDS:
            extracted = result.get(field)
            gt_val = gt.get(field)
            match = "✓" if values_match(extracted, gt_val) else "✗"
            print(f"  {field:25s}: {match}  Extracted: {extracted!r:20s}  GT: {gt_val!r}")


if __name__ == "__main__":
    evaluate()
