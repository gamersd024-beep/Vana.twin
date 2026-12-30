"""Transparent, UNVALIDATED heuristics. Output ranks hypotheses; scores are not probabilities."""
VERSION = "attr-0.1-unvalidated"

def attribute(frp, confidence, persistence_days, forest_km=None, kiln_km=None, road_km=None, month=None):
    s = {"forest_fire": 0, "crop_residue": 0, "kiln_or_industry": 0}
    why, missing = [], []
    def add(label, pts, reason):
        s[label] += pts; why.append(f"{reason} -> {label} +{pts}")
    for name, v in (("forest layer", forest_km), ("kiln layer", kiln_km), ("road layer", road_km)):
        if v is None:
            missing.append(name)
    if forest_km is not None and forest_km <= 0.375: add("forest_fire", 3, "within one pixel of forest")
    if kiln_km is not None and kiln_km <= 0.5: add("kiln_or_industry", 3, "near mapped kiln")
    if persistence_days >= 3: add("kiln_or_industry", 2, "same place on 3+ days")
    if month in (4, 5, 10, 11): add("crop_residue", 2, "residue burning season")
    if persistence_days == 1 and frp < 15: add("crop_residue", 1, "brief low-power source")
    if frp >= 15: add("forest_fire", 1, "high radiative power")
    if road_km is not None and road_km <= 0.2: why.append("near road: possible human ignition (not scored)")
    ranked = sorted(s.items(), key=lambda kv: -kv[1])
    margin = ranked[0][1] - ranked[1][1]
    label = ranked[0][0] if ranked[0][1] >= 2 and margin >= 2 and confidence != "l" else "indeterminate"
    uncertainty = "very_high" if label == "indeterminate" or missing else "high"
    return dict(label=label, scores=s, reasons=why, missing_inputs=missing,
                uncertainty=uncertainty, ruleset=VERSION)

def severity(frp, confidence, nearest_protected_km):
    near = nearest_protected_km is not None and nearest_protected_km <= 0.375
    if frp >= 15 or (near and confidence != "l"):
        return "high"
    return "medium" if near or frp >= 5 else "low"
