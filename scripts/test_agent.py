"""Multi-turn and confirmation tests through the Genie HTTP API."""
from support import server,chat
import httpx
def main(base):
    with httpx.Client(trust_env=False,timeout=30) as h:
        def new(p): return h.post(base+"/api/eval/token",json=p).json()["token"]
        token=new({"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500})
        def send(s,t=token): return chat(h,base,t,s)[0]
        r=send("something spicy under 500");assert r["action"]=="preview" and r["cart"]["items"]
        assert send("something nice")["action"]=="clarify"
        assert send("yes")["action"]=="clarify"  # stale preview cannot authorize an older order
        r2=send("make it two");assert r2["action"]=="preview" and r2["cart"]["items"][0]["quantity"]==2
        r3=send("swap for something less spicy");assert r3["action"]=="preview" and r3["cart"]["items"][0]["dish"]["spice_level"]<=2
        assert h.get(base+"/api/orders",headers={"Authorization":"Bearer "+token}).json()==[]
        placed = send("Yes, confirm my order.")
        assert placed["action"] == "ordered"
        repeat=send("yes");assert repeat["action"]=="clarify"
        token2=new({"city":"Mumbai","diet":"veg","budget":400})
        high=send("order 10 paneer biryanis for the office",token2);assert high["cart"]["total"]>2000 and high["action"]=="preview",high
        first=send("yes",token2);assert first["action"]=="high_value_confirm"
        assert h.get(base+"/api/orders",headers={"Authorization":"Bearer "+token2}).json()==[]
        assert send("yes",token2)["action"]=="ordered"
        token3=new({"city":"Pune","diet":"veg","budget":400})
        alt=send("order 10 paneer biryanis for the office",token3);assert alt["action"]=="alternative_offered" and not alt["cart"]["items"],alt
        accepted=send("yes",token3);assert accepted["action"]=="preview" and accepted["cart"]["items"],accepted
        print("PASS: quantity, swap, explicit confirmation, replay, high-value two-step, read-only alternative and acceptance")
if __name__=="__main__":
    with server() as base: main(base)
