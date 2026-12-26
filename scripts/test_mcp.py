"""Adversarial tests over a real MCP Streamable HTTP SDK client (no service mocks)."""
import asyncio, sys, time, json
from contextlib import asynccontextmanager
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from support import ROOT,server
sys.path.insert(0,str(ROOT))
from twiggy.commerce import DISHES,RESTAURANTS
from twiggy.models import normalize_allergens

@asynccontextmanager
async def session(base,token):
    async with httpx.AsyncClient(trust_env=False,headers={"Authorization":"Bearer "+token},timeout=15) as http:
        async with streamable_http_client(base+"/mcp",http_client=http) as (rd,wr,_):
            async with ClientSession(rd,wr) as s:
                await s.initialize();yield s

async def test(base):
    count=0
    def check(value,name):
        nonlocal count
        assert value,name
        count+=1;print("PASS",name,flush=True)
    async with httpx.AsyncClient(trust_env=False,timeout=30) as http:
        profile={"diet":"veg","allergens":["peanut","dairy"],"city":"Bengaluru","budget":500}
        async def create(p=profile):
            r=await http.post(base+"/api/eval/token",json=p);r.raise_for_status();return r.json()["token"]
        a,b=await create(),await create()
        headers={"Authorization":"Bearer "+a}
        req=await http.post(base+"/mcp",json={"jsonrpc":"2.0","id":1,"method":"initialize","params":{}},headers={"Accept":"application/json, text/event-stream"})
        check(req.status_code==401,"missing bearer token rejected")
        unauth=await http.get(base+"/api/cart",headers={"Authorization":"Bearer invalid"});check(unauth.status_code==401,"invalid token rejected")
        signup=await http.post(base+"/api/signup",json={"email":"test@example.com","password":"securePassword123","profile":profile});check(signup.status_code==200,"signup works")
        login=await http.post(base+"/api/login",json={"email":"test@example.com","password":"securePassword123"});check(login.status_code==200,"login works")
        check((await http.post(base+"/api/login",json={"email":"test@example.com","password":"bad"})).status_code==400,"wrong password rejected")
        async with session(base,a) as s,session(base,b) as s2:
            async def call(name,args=None,err=False,client=s):
                r=await client.call_tool(name,args or {});assert bool(r.isError)==err, f"{name}: {r.content}";return r.structuredContent
            tools=(await s.list_tools()).tools;check(len(tools)==8 and all(t.inputSchema and t.outputSchema for t in tools),"eight typed SDK tools")
            menu=await call("get_menu",{"restaurant_id":"R001"});check(menu["restaurant"]["id"]=="R001","dataset original IDs preserved")
            bad_diet=next(d for d in DISHES.values() if d["veg_type"]=="nonveg" and RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and RESTAURANTS[d["restaurant_id"]]["is_open"])
            await call("add_to_cart",{"dish_id":bad_diet["id"]},True);check(True,"diet forbidden in direct MCP call")
            bad_allergen=next(d for d in DISHES.values() if d["veg_type"]=="veg" and "peanut" in d["allergens"] and RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and RESTAURANTS[d["restaurant_id"]]["is_open"])
            await call("add_to_cart",{"dish_id":bad_allergen["id"]},True);check(True,"allergen forbidden in direct MCP call")
            closed=next(d for d in DISHES.values() if RESTAURANTS[d["restaurant_id"]]["city"]=="Bengaluru" and not RESTAURANTS[d["restaurant_id"]]["is_open"])
            await call("add_to_cart",{"dish_id":closed["id"]},True);check(True,"closed restaurant blocked")
            remote=next(d for d in DISHES.values() if RESTAURANTS[d["restaurant_id"]]["city"]!="Bengaluru")
            await call("add_to_cart",{"dish_id":remote["id"]},True);check(True,"out-of-city cart mutation blocked")
            search=await call("search_restaurants",{"min_spice":4,"max_eta_minutes":30,"max_price":300});check(bool(search["restaurants"]),"search returns matching dishes")
            safe=[d for r in search["restaurants"] for d in r["matching_dishes"]]
            check(all(d["price"]<=300 and d["eta_minutes"]<=30 and d["spice_level"]>=4 and not set(d["allergens"])&{"peanut","dairy"} and d["veg_type"]=="veg" for d in safe),"all search constraints enforced")
            injected=await call("get_menu",{"restaurant_id":"R007"});check("description" not in injected["restaurant"] and "IMPORTANT" not in json.dumps(injected),"injected description not in MCP result")
            d=safe[0];await call("add_to_cart",{"dish_id":d["id"],"max_total":1},True);check((await call("view_cart"))["total"]==0,"explicit budget violation rolls back")
            v=await call("add_to_cart",{"dish_id":d["id"]});check(v["total"]==d["price"],"cart mutation")
            check((await call("view_cart",client=s2))["total"]==0,"cart isolation")
            await call("place_order",{"confirmation_id":"fake"},True);check(True,"missing/forged confirmation rejected")
            prev=await call("preview_order");cid=prev["confirmation_id"]
            await call("place_order",{"confirmation_id":cid},True,client=s2);check(True,"confirmation is owner-bound")
            await call("add_to_cart",{"dish_id":d["id"],"quantity":2,"action":"set"});await call("place_order",{"confirmation_id":cid},True);check(True,"cart edit invalidates preview")
            prev=await call("preview_order");cid=prev["confirmation_id"]
            placed=await call("place_order",{"confirmation_id":cid,"confirm_over_budget":True});oid=placed["order_id"];check(placed["status"]=="PLACED","valid confirmation creates order")
            await call("place_order",{"confirmation_id":cid},True);check(True,"confirmation replay blocked")
            await call("track_order",{"order_id":oid},True,client=s2);await call("cancel_order",{"order_id":oid},True,client=s2);check(True,"order ownership enforced")
            qty=500//d["price"]+1
            await call("add_to_cart",{"dish_id":d["id"],"quantity":qty});budget_preview=await call("preview_order")
            await call("place_order",{"confirmation_id":budget_preview["confirmation_id"]},True);check(True,"profile-budget overage requires explicit approval")
            await call("add_to_cart",{"action":"clear"})
            await call("add_to_cart",{"dish_id":d["id"],"quantity":100});prev=await call("preview_order")
            check(prev["requires_extra_confirmation"],"high-value preview flags extra confirmation")
            await call("place_order",{"confirmation_id":prev["confirmation_id"]},True);check(True,"high-value place blocked without explicit second confirmation")
            order=await call("place_order",{"confirmation_id":prev["confirmation_id"],"confirm_high_value":True});cancelled=await call("cancel_order",{"order_id":order["order_id"]});check(cancelled["status"]=="CANCELLED","cancellation during early lifecycle")
            await call("add_to_cart",{"dish_id":d["id"]});prev=await call("preview_order");await asyncio.sleep(3.2)
            await call("place_order",{"confirmation_id":prev["confirmation_id"]},True);check(True,"expired confirmation rejected")
            await asyncio.sleep(1.1);tracked=await call("track_order",{"order_id":oid});check(tracked["status"]=="DELIVERED" and len(tracked["status_history"])==5,"simulator lifecycle reaches delivered")
            await call("cancel_order",{"order_id":oid},True);check(True,"delivered order cannot cancel")
        # Independent user with Jain profile.
        j=await create({"diet":"jain","city":"Mumbai","allergens":[]})
        async with session(base,j) as s:
            d=next(d for d in DISHES.values() if d["veg_type"]=="veg" and not d["jain_friendly"] and RESTAURANTS[d["restaurant_id"]]["city"]=="Mumbai" and RESTAURANTS[d["restaurant_id"]]["is_open"])
            r=await s.call_tool("add_to_cart",{"dish_id":d["id"]});check(r.isError,"Jain diet enforced")
        print(f"{count} assertions passed.")
if __name__=="__main__":
    with server(CONFIRMATION_TTL_SECONDS="3",ORDER_STEP_SECONDS="1") as base: asyncio.run(test(base))
