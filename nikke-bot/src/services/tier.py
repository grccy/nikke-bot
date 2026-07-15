import json
from pathlib import Path


BASE_DIR = Path(__file__).parent.parent

TIER_FILE = BASE_DIR / "data" / "tier.json"


with open(
    TIER_FILE,
    "r",
    encoding="utf-8"
) as f:

    TIER_DATA = json.load(f)



def calculate_tier(name, value):

    if name not in TIER_DATA:
        return 0


    value = round(float(value), 2)


    for v, tier in TIER_DATA[name].items():

        if round(float(v), 2) == value:
            return tier


    return 0