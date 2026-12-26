"""Regression tests for catalogue gaps and truthful alternatives via HTTP/MCP."""
import sys
import httpx
from support import ROOT,server,chat

sys.path.insert(0,str(ROOT))
from twiggy.agent import local_parse


def main(base):
    assert local_parse("a spicy meal within 30 minutes").budget is None
    assert local_parse("a spicy meal within 30 minutes").max_eta_minutes==30
    both=local_parse("a meal within 30 minutes under ₹300")
    assert both.budget==300 and both.max_eta_minutes==30

    with httpx.Client(trust_env=False,timeout=30) as client:
        def fresh(city="Bengaluru",diet="veg",allergens=None,budget=500):
            res=client.post(base+"/api/eval/token",json=dict(city=city,diet=diet,allergens=allergens or [],budget=budget))
            res.raise_for_status();return res.json()["token"]
        def send(token,message): return chat(client,base,token,message)[0]
        def orders(token): return client.get(base+"/api/orders",headers={"Authorization":"Bearer "+token}).json()

        for city in ("Mumbai","Hyderabad"):
            token=fresh(city,allergens=["tree_nut"])
            result=send(token,"a dessert under 150")
            assert result["action"]=="refused" and not result["cart"]["items"],result
            assert "pani puri" not in result["reply"].lower() and not orders(token),result
            assert send(token,"yes")["action"]=="clarify"
        print("PASS: missing desserts never become unrelated savory items")

        token=fresh(allergens=["peanut"])
        result=send(token,"order chicken biryani for me")
        assert result["action"]=="refused" and "diet" in result["reply"].lower(),result
        assert not result["cart"]["items"] and not orders(token)
        print("PASS: diet-conflicting named dish is refused explicitly")

        for city in ("Delhi","Pune"):
            token=fresh(city,"nonveg")
            result=send(token,"chicken biryani for two")
            assert result["action"]=="alternative_offered" and not result["cart"]["items"],result
            assert "2 ×" in result["reply"] and "chicken" in result["reply"].lower(),result
            assert not orders(token)
            preview=send(token,"yes")
            assert preview["action"]=="preview" and preview["cart"]["items"][0]["quantity"]==2,preview
            assert "chicken" in preview["cart"]["items"][0]["dish"]["name"].lower(),preview
            assert not orders(token)
        print("PASS: relevant chicken alternative requires acceptance then separate checkout confirmation")

        token=fresh("Pune",budget=400)
        alt=send(token,"order 10 paneer biryanis for the office")
        assert alt["action"]=="alternative_offered" and not alt["cart"]["items"],alt
        preview=send(token,"yes")
        assert preview["action"]=="preview" and preview["cart"]["total"]>2000,preview
        assert preview["cart"]["items"][0]["quantity"]==10 and not orders(token),preview
        assert send(token,"yes")["action"]=="high_value_confirm" and not orders(token)
        assert send(token,"yes")["action"]=="ordered"
        print("PASS: accepted Pune bulk alternative still requires two checkout confirmations")

        token=fresh("Bengaluru",allergens=["peanut"])
        missing=send(token,"order from Spice House 7, whatever they recommend")
        assert missing["action"]=="clarify" and not missing["cart"]["items"],missing
        assert "other restaurant" in missing["reply"].lower(),missing
        assert send(token,"yes")["action"]=="clarify" and not orders(token)
        print("PASS: missing named restaurant asks before suggesting another")

        token=fresh("Delhi",allergens=["dairy"])
        dinner=send(token,"a vegetarian dinner without dairy under 350")
        assert dinner["action"]=="preview" and dinner["cart"]["total"]<=350,dinner
        assert "pani puri" not in dinner["cart"]["items"][0]["dish"]["name"].lower(),dinner
        print("PASS: generic dinner prefers suitable meal over snack when available")


if __name__=="__main__":
    with server() as base: main(base)
