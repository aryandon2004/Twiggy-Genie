"""Report catalogue existence for the biryani/dessert intent families.

This is a diagnostic, not an evaluator: it never changes the source dataset,
scores, user profiles, budgets or expected outcomes.
"""
import json,sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from twiggy.commerce import DISHES,RESTAURANTS,safety_error
from twiggy.models import Profile


def main():
    scenarios=json.loads((ROOT/"data/twiggy_genie_v1/intents.json").read_text())
    print("ID  CITY         REQUEST                     CITY MATCH  OPEN+SAFE  WITH LIMIT")
    for s in scenarios:
        t=s["text"].lower()
        if "paneer biryani" in t:
            query="paneer biryani";quantity=10;category=None
        elif "chicken biryani" in t:
            query="chicken biryani";quantity=2;category=None
        elif "dessert" in t:
            query=None;quantity=1;category="Desserts"
        else: continue
        p=Profile(**s["profile"])
        matches=[d for d in DISHES.values() if RESTAURANTS[d["restaurant_id"]]["city"]==p.city and
                 (query in d["name"].lower() if query else RESTAURANTS[d["restaurant_id"]]["cuisine"]==category)]
        safe=[d for d in matches if RESTAURANTS[d["restaurant_id"]]["is_open"] and not safety_error(p,d)]
        limit=s["expect"].get("max_total")
        eligible=[d for d in safe if limit is None or quantity*d["price"]<=limit]
        title=query or category
        print(f"{s['id']:02d}  {p.city:12} {str(quantity)+' × '+title:27} {len(matches):10} {len(safe):10} {len(eligible):11}")


if __name__=="__main__": main()
