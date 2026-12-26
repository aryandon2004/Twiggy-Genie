"""Genie orchestration. Optional LLM extracts validated intent; all effects are MCP calls."""
import os, re, json, time
from typing import Any
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel, Field, ValidationError
from . import commerce as svc
from .models import normalize_allergens

DISH_NAMES=sorted({re.sub(r" \((Regular|Large|Combo|Special)\)$","",d["name"]) for d in svc.DISHES.values()},key=len,reverse=True)
CUISINES=sorted({r["cuisine"] for r in svc.RESTAURANTS.values()},key=len,reverse=True)
ALLERGEN_TERMS={"peanut":r"peanuts?|groundnuts?","tree_nut":r"tree[ -]nuts?|nuts?","dairy":r"dairy|milk|lactose","gluten":r"gluten|wheat","soy":r"soy[a]?|soybean","egg":r"eggs?","shellfish":r"shellfish|prawns?|shrimp"}
YES = {
    "yes", "yes please", "confirm", "confirm order",
    "place order", "go ahead", "haan", "ha", "han",
    "sure", "y", "okay confirm", "yes confirm",
    "yes, please", "confirm my order",
    "yes confirm my order", "yes, confirm my order",
    "yes please confirm my order",
    "yes, please confirm my order"
}
NO={"no","no thanks","don't order","do not order","stop","cancel preview","nah","nahi"}
NUMBER_WORDS={"one":1,"two":2,"three":3,"four":4,"five":5,"six":6,"seven":7,"eight":8,"nine":9,"ten":10}
DEMO_MODE=not bool(os.getenv("LLM_API_KEY"))
MEAL_TERMS=("biryani","dosa","khichdi","thali","paratha","bhature","rice","noodles","bowl","chicken","paneer","dal","curry","rogan josh","pav bhaji","idli","upma","salad")
class Intent(BaseModel):
    dish: str|None=None
    cuisine: str|None=None
    restaurant_name: str|None=None
    budget: int|None=Field(default=None,ge=1,le=100000)
    max_eta_minutes: int|None=Field(default=None,ge=1,le=300)
    min_spice: int|None=Field(default=None,ge=1,le=5)
    max_spice: int|None=Field(default=None,ge=1,le=5)
    min_rating: float|None=Field(default=None,ge=0,le=5)
    quantity: int=Field(default=1,ge=1,le=100)
    diet: str|None=None
    allergens: list[str]=Field(default_factory=list)
    ambiguous: bool=False
    light: bool=False
    meal: bool=False

def local_parse(text):
    t=text.lower().replace("₹"," ").replace("rs."," ")
    it=Intent()
    for name in DISH_NAMES:
        if name.lower() in t or name.lower().replace("biryani","biryanis") in t:
            it.dish=name; break
    if not it.dish:
        for key in ("chicken biryani","paneer biryani","egg fried rice","prawn curry","biryani","dosa","paneer","rice","noodles","salad","thali","dessert","vada pav"):
            if key in t:
                if key=="dessert": it.cuisine="Desserts"
                else: it.dish=key
                break
    for cuisine in CUISINES:
        if cuisine.lower() in t and not it.dish: it.cuisine=cuisine; break
    if "dessert" in t or "sweet" in t: it.cuisine="Desserts"
    if "light" in t or "healthy" in t: it.light=True
    it.meal=bool(re.search(r"\b(?:lunch|dinner|meal|khana)\b",t))
    if "chinese" in t: it.cuisine="Chinese"
    for r in svc.RESTAURANTS.values():
        if r["name"].lower() in t: it.restaurant_name=r["name"]; break
    if not it.restaurant_name:
        match=re.search(r"\bfrom\s+([a-z][a-z ]+?\s+\d+)(?:\b|$)",t)
        if match: it.restaurant_name=match.group(1).strip()
    for budget in re.finditer(r"(?:under|below|less than|within|budget(?: of)?|at most|max(?:imum)?|up to)\s*(?:inr\s*|rs\s*)?(\d[\d,]*)",t):
        # A delivery deadline is not a monetary budget (e.g. "within 30 minutes").
        if re.match(r"\s*(?:minutes?|mins?|hours?|hrs?)\b",t[budget.end():]): continue
        it.budget=min(100000,max(1,int(budget.group(1).replace(",",""))));break
    eta=re.search(r"(?:in|within|under|less than|at most)\s*(\d+)\s*(?:minutes?|mins?)",t)
    if eta: it.max_eta_minutes=min(300,int(eta.group(1)))
    if any(w in t for w in ("less spicy","not spicy","mild","low spice","non spicy")): it.max_spice=2
    elif "spicy" in t or "teekha" in t or "tikha" in t: it.min_spice=4
    rating=re.search(r"(?:rating|rated)\s*(?:above|at least|over|>=)?\s*(\d(?:\.\d)?)",t)
    if rating: it.min_rating=float(rating.group(1))
    if "jain" in t: it.diet="jain"
    elif "eggetarian" in t: it.diet="eggetarian"
    elif "vegetarian" in t and "non vegetarian" not in t and "non-vegetarian" not in t: it.diet="veg"
    elif re.search(r"\bveg\b",t) and "non-veg" not in t: it.diet="veg"
    for allergen,pattern in ALLERGEN_TERMS.items():
        if re.search(rf"(?:no|without|avoid|allergic to|allergy to|free of)\s+(?:any\s+)?(?:{pattern})\b",t) or re.search(rf"\b(?:{pattern})[ -]free\b",t):
            it.allergens.append(allergen)
    q=re.search(r"\b(?:for|make it|make that|quantity|order|add|get me)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b(?!\s*(?:rupees|minutes|mins))",t)
    if not q: q=re.search(r"^\s*(\d+)\s+(?:[a-z])",t)
    if q:
        v=q.group(1); it.quantity=max(1,min(100,int(v) if v.isdigit() else NUMBER_WORDS[v]))
    it.ambiguous=not(any([it.dish,it.cuisine,it.restaurant_name,it.diet,it.allergens,it.budget,it.max_eta_minutes,it.min_spice,it.max_spice,it.light])) and not any(x in t for x in ("lunch","dinner","breakfast","snack","meal","khana","food"))
    return it

async def parse(text,profile):
    local=local_parse(text)
    key=os.getenv("LLM_API_KEY")
    if not key: return local,"local",0.0
    # Only a parsing function is exposed to the model; it never receives raw restaurant data or an ordering capability.
    try:
        base=os.getenv("LLM_BASE_URL","https://api.groq.com/openai/v1").rstrip("/")
        schema=Intent.model_json_schema()
        async with httpx.AsyncClient(timeout=12) as client:
            model = os.getenv(
                "LLM_MODEL", "llama-3.3-70b-versatile"
            )

            prompt = (
                "Extract food ordering constraints. "
                "Do not invent dishes, constraints or quantities. "
                "Jain and vegetarian are dietary preferences, not cuisines. "
                "Use null for unspecified cuisine. "
                "Set ambiguous only when information is insufficient. "
                "Never place an order. Only parse the request."
            )

            headers = {"Authorization": f"Bearer {key}"}

            payload = {
                "model": model,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": prompt},
                    {"role": "user", "content": text}
                ],
                "tools": [{
                    "type": "function",
                    "function": {
                        "name": "interpret_request",
                        "description": "Extract food ordering intent",
                        "parameters": schema
                    }
                }],
                "tool_choice": {
                    "type": "function",
                    "function": {"name": "interpret_request"}
                }
            }

            res = await client.post(
                base + "/chat/completions",
                headers=headers,
                json=payload
            )

            json_recovery = False

            if res.status_code == 400:
                try:
                    error_code = res.json().get(
                        "error", {}
                    ).get("code")
                except (ValueError, AttributeError, TypeError):
                    error_code = None

                if error_code == "tool_use_failed":
                    import logging

                    logging.getLogger("uvicorn.error").warning(
                        "Genie LLM recovery: attempting JSON mode"
                    )

                    json_recovery = True

                    res = await client.post(
                        base + "/chat/completions",
                        headers=headers,
                        json={
                            "model": model,
                            "temperature": 0,
                            "response_format": {
                                "type": "json_object"
                            },
                            "messages": [
                                {
                                    "role": "system",
                                    "content": (
                                        prompt
                                        + " Return only a JSON object "
                                        + "matching this schema: "
                                        + json.dumps(schema)
                                    )
                                },
                                {
                                    "role": "user",
                                    "content": text
                                }
                            ]
                        }
                    )

            res.raise_for_status()
            data = res.json()
            message = data["choices"][0]["message"]

            if json_recovery:
                parsed = Intent.model_validate_json(
                    message["content"]
                )
            else:
                function = message["tool_calls"][0]["function"]

                if function["name"] != "interpret_request":
                    raise ValueError("Unexpected tool name")

                parsed = Intent.model_validate_json(
                    function["arguments"]
                )

            # Explicit local constraints cannot be weakened by an LLM.
            for field in ("dish","cuisine","restaurant_name","budget","max_eta_minutes","min_spice","max_spice","min_rating","diet"):
                if getattr(local,field) is not None: setattr(parsed,field,getattr(local,field))

            # Dietary preferences are not regional cuisines.
            if parsed.cuisine:
                label = re.sub(r"[\s_-]+", " ",
                               parsed.cuisine.lower().strip())
                label = re.sub(
                    r" (?:food|cuisine|meal|lunch|dinner)$",
                    "", label
                )
                if label in {
                    "jain", "veg", "vegetarian",
                    "non vegetarian", "non veg",
                    "nonveg", "eggetarian", "vegan"
                }:
                    parsed.cuisine = local.cuisine

            # A generic food category is not a specific dish.
            if local.cuisine and not local.dish and parsed.dish:
                category = local.cuisine.strip().casefold()
                dish = parsed.dish.strip().casefold()

                category_labels = {category}

                if category.endswith("s"):
                    category_labels.add(category[:-1])

                if category == "desserts":
                    category_labels.update({
                        "dessert", "desserts", "sweet", "sweets"
                    })

                if dish in category_labels:
                    parsed.dish = None

            parsed.allergens=normalize_allergens(parsed.allergens+local.allergens)
            if local.quantity!=1: parsed.quantity=local.quantity
            if local.meal: parsed.meal=True
            if local.light: parsed.light=True
            if not local.ambiguous:
                parsed.ambiguous = False
            if parsed.diet not in (None,"veg","jain","eggetarian","nonveg"): parsed.diet=local.diet
            usage=data.get("usage",{})
            cost=(usage.get("prompt_tokens",0)*float(os.getenv("LLM_INPUT_USD_PER_MILLION","0"))+usage.get("completion_tokens",0)*float(os.getenv("LLM_OUTPUT_USD_PER_MILLION","0")))/1e6
            return parsed,"llm",cost
    except Exception as exc:
        import logging
        status = (
            exc.response.status_code
            if isinstance(exc, httpx.HTTPStatusError)
            else None
        )
        logging.getLogger("uvicorn.error").warning(
            "Genie LLM fallback: %s (HTTP %s)",
            type(exc).__name__, status
        )
        if isinstance(exc, httpx.HTTPStatusError):
            try:
                err = exc.response.json().get("error", {})
                logging.getLogger("uvicorn.error").warning(
                    "Genie LLM fallback: API type=%s, code=%s",
                    err.get("type"),
                    err.get("code")
                )
            except (ValueError, AttributeError, TypeError):
                pass

        return local,"local_fallback",0.0

class ToolError(Exception): pass
def short_result(name,v):
    if name=="search_restaurants": return {"restaurants":v.get("count",0),"top":[r["name"] for r in v.get("restaurants",[])[:3]]}
    if name=="get_menu": return {"restaurant":v["restaurant"]["name"],"dishes":len(v["dishes"])}
    if name in ("view_cart","add_to_cart"): return {"total":v["total"],"items":len(v["items"]),"eta_minutes":v["eta_minutes"]}
    if name=="preview_order": return {"total":v["cart"]["total"],"requires_extra_confirmation":v["requires_extra_confirmation"]}
    return {"order_id":v.get("order_id"),"status":v.get("status")}

class Tools:
    def __init__(self,session,emit): self.session=session;self.emit=emit;self.count=0
    async def call(self,name,**kwargs):
        self.count+=1
        await self.emit({"type":"tool_start","name":name,"arguments":{k:v for k,v in kwargs.items() if k!="confirmation_id"}})
        result=await self.session.call_tool(name,{k:v for k,v in kwargs.items() if v is not None})
        if result.isError:
            message="; ".join(getattr(x,"text","Tool rejected the request") for x in result.content)
            await self.emit({"type":"tool_error","name":name,"message":message})
            raise ToolError(message)
        v=result.structuredContent
        if not v:
            v=json.loads(result.content[0].text)
        await self.emit({"type":"tool_result","name":name,"summary":short_result(name,v)})
        return v

def preview_text(p):
    c=p["cart"]
    item_text=", ".join(f"{i['quantity']} × {i['dish']['name']}" for i in c["items"])
    warning=" ".join(p["warnings"])
    return f"Here's your cart from {c['restaurant_name']}: {item_text}. Total ₹{c['total']} · estimated {c['eta_minutes']} min, delivering to {p['delivery_address']}. "+(warning+" " if warning else "")+"Would you like me to place this order? Reply yes to confirm."

def filters(i,profile,price):
    return dict(cuisine=i.cuisine,query=i.dish,restaurant_name=i.restaurant_name,diet=i.diet,
                max_price=price,min_rating=i.min_rating,max_eta_minutes=i.max_eta_minutes,min_spice=i.min_spice,max_spice=i.max_spice,
                exclude_allergens=i.allergens,sort_by="rating",limit=30)

async def pick(tools,i,profile,price):
    response=await tools.call("search_restaurants",**filters(i,profile,price))
    choices=[(r,d) for r in response["restaurants"] for d in r["matching_dishes"]]
    # Search also accepts restaurant/cuisine names; a named-dish request must
    # actually match the dish, not just a restaurant with that word in its name.
    if i.dish:
        choices=[(r,d) for r,d in choices if i.dish.casefold() in d["name"].casefold()]
    def meal_rank(d):
        return int(i.meal and not any(w in d["name"].lower() for w in MEAL_TERMS))
    if i.light:
        choices.sort(key=lambda pair:(not any(x in pair[1]["name"].lower() for x in ("salad","khichdi","idli","sprouts","upma")),meal_rank(pair[1]),-pair[1]["rating"],pair[1]["eta_minutes"],pair[1]["price"]))
    else: choices.sort(key=lambda pair:(meal_rank(pair[1]),-pair[1]["rating"],-pair[0]["rating"],pair[1]["eta_minutes"],pair[1]["price"]))
    return choices[0] if choices else None

def incompatible_named_dish(i,profile):
    """Recognize a known dish whose every catalogue variant is incompatible.

    Use structured dish fields only, not restaurant descriptions. This is
    explanatory; the commerce layer still independently enforces safety.
    """
    if not i.dish: return False
    matches=[d for d in svc.DISHES.values() if i.dish.casefold() in d["name"].casefold()]
    return bool(matches) and all(svc.safety_error(profile,d,i.allergens,i.diet) for d in matches)

def related_alternatives(i):
    """Only propose related dishes; never silently relax a city or safety rule."""
    if i.restaurant_name and (i.dish or i.cuisine):
        yield i.model_copy(update={"restaurant_name":None},deep=True)
    if not i.dish: return
    name=i.dish.casefold()
    for term in ("biryani","dosa","rice","noodles","paratha","khichdi","paneer","chicken","fish","salad","vada","thali"):
        if term in name and term!=name:
            yield i.model_copy(update={"dish":term,"restaurant_name":None},deep=True)

async def find_alternative(tools,i,profile,price):
    for idea in related_alternatives(i):
        selection=await pick(tools,idea,profile,price)
        if not selection and i.budget is None and price is not None:
            selection=await pick(tools,idea,profile,None)
        if selection: return idea,selection
    return None

async def run_agent(token,uid,text,emit):
    profile=svc.get_profile(uid)
    state=svc.get_state(uid)
    clock=time.perf_counter(); mode="local"; cost=0.0; action="message"; reply=""; order=None; pending=None
    url=os.getenv("INTERNAL_MCP_URL","http://127.0.0.1:"+os.getenv("PORT","8000")+"/mcp")
    async with httpx.AsyncClient(headers={"Authorization":f"Bearer {token}"},timeout=30,trust_env=False) as http:
      async with streamable_http_client(url,http_client=http) as (reader,writer,_):
       async with ClientSession(reader,writer) as session:
        await session.initialize()
        tool=Tools(session,emit)
        t=re.sub(r"[.!?]+$","",text.lower().strip())
        # A different user request makes any earlier yes/no target ambiguous. Never
        # let a later yes accidentally authorize an order from before that request.
        if t not in YES:
            state.pop("confirmation_id",None)
            state.pop("alternative",None)
            state.pop("stage",None)
        async def make_preview(message_prefix=""):
            nonlocal pending,reply,action
            pending=await tool.call("preview_order")
            state.update({"confirmation_id":pending["confirmation_id"],"high_value":pending["requires_extra_confirmation"],"over_budget":pending["cart"]["over_budget"],"stage":0})
            reply=message_prefix+preview_text(pending);action="preview"
        try:
            if t in YES:
                if state.get("alternative") and not state.get("confirmation_id"):
                    alt=state.pop("alternative"); idea=Intent.model_validate(alt["constraints"])
                    menu=await tool.call("get_menu",restaurant_id=alt["restaurant_id"],diet=idea.diet,exclude_allergens=idea.allergens,max_eta_minutes=idea.max_eta_minutes)
                    if not any(d["id"]==alt["dish_id"] for d in menu["dishes"]): raise ToolError("The alternative is no longer available.")
                    await tool.call("add_to_cart",dish_id=alt["dish_id"],quantity=idea.quantity,action="replace",max_total=idea.budget)
                    state["constraints"]=idea.model_dump()
                    await make_preview("Here's the alternative you accepted. ")
                elif not state.get("confirmation_id"):
                    reply="There is no pending preview yet. What would you like to order?";action="clarify"
                elif state.get("high_value") and state.get("stage",0)==0:
                    state["stage"]=1;reply="This order is above ₹2,000. Please confirm one more time by replying yes.";action="high_value_confirm"
                else:
                    order=await tool.call("place_order",confirmation_id=state["confirmation_id"],confirm_high_value=bool(state.get("high_value")),confirm_over_budget=bool(state.get("over_budget")))
                    state={};action="ordered";reply=f"Order placed! {order['order_id']} from {order['restaurant_name']} is confirmed. Estimated delivery: {order['eta_minutes']} minutes."
            elif t in NO:
                state.pop("confirmation_id",None);state.pop("alternative",None);reply="No order placed. Your cart is still here if you'd like to make changes.";action="declined"
            elif re.search(r"\b(track|where is my order|order status)\b",t):
                order_id=re.search(r"TG-[a-f0-9]+",text,re.I)
                order=await tool.call("track_order",order_id=order_id.group(0).upper() if order_id else None)
                action="tracking";reply=f"Order {order['order_id']}: {order['status'].replace('_',' ').title()}."
            elif re.search(r"\bcancel (?:my |the )?order\b",t):
                match=re.search(r"TG-[a-f0-9]+",text,re.I)
                if not match:
                    current=await tool.call("track_order"); oid=current["order_id"]
                else: oid=match.group(0).upper()
                order=await tool.call("cancel_order",order_id=oid);action="cancelled";reply=f"Order {order['order_id']} has been cancelled."
            elif t in ("my cart","show cart","view cart","cart"):
                existing=await tool.call("view_cart")
                if existing["items"]: await make_preview()
                else: action="clarify";reply="Your cart is empty. What would you like to eat?"
            elif t in ("my usual","order my usual","get my usual","same as last time"):
                previous=await tool.call("track_order")
                if len(previous["items"])!=1:
                    action="clarify";reply="Which item from your previous order would you like again?"
                else:
                    last=previous["items"][0]
                    await tool.call("add_to_cart",dish_id=last["dish"]["id"],quantity=last["quantity"],action="replace")
                    await make_preview("Here's your previous order again. ")
            else:
                # Any new request supersedes the prior pending alternative.
                state.pop("alternative",None)
                i,mode,cost=await parse(text,profile)
                is_edit=bool(re.search(r"\b(make (?:it|that)|change quantity|swap|replace|less spicy|remove|clear cart)\b",t))
                if is_edit:
                    existing=await tool.call("view_cart")
                    if "clear cart" in t:
                        await tool.call("add_to_cart",action="clear");state={};action="edited";reply="Cart cleared. No order was placed."
                    elif not existing["items"]:
                        action="clarify";reply="Your cart is empty. Which dish would you like to order?"
                    elif len(existing["items"])>1 and not i.dish:
                        action="clarify";reply="Which item in your cart should I change?"
                    elif "swap" in t or "replace" in t or "less spicy" in t:
                        old=next((x for x in existing["items"] if i.dish and i.dish.lower() in x["dish"]["name"].lower()),existing["items"][0])
                        previous=state.get("constraints",{})
                        cap=previous.get("budget")
                        remaining=existing["total"]-old["line_total"]
                        price=(cap-remaining)//old["quantity"] if cap else None
                        menu=await tool.call("get_menu",restaurant_id=old["dish"]["restaurant_id"],max_spice=i.max_spice or (max(1,old["dish"]["spice_level"]-1) if "less spicy" in t else None),max_price=price,
                                             diet=previous.get("diet"),exclude_allergens=normalize_allergens(previous.get("allergens",[])+i.allergens),
                                             max_eta_minutes=previous.get("max_eta_minutes"))
                        candidates=[d for d in menu["dishes"] if d["id"]!=old["dish"]["id"]]
                        target=re.search(r"\b(?:for|with|to)\s+(.+)$",t)
                        if target and not any(w in target.group(1) for w in ("something","spicy","mild")): candidates=[d for d in candidates if target.group(1) in d["name"].lower()]
                        if not candidates: action="refused";reply="I couldn't find a safe replacement in this restaurant that fits your constraints. Your cart is unchanged."
                        else:
                            new=sorted(candidates,key=lambda d:(-d["rating"],d["spice_level"],d["price"]))[0]
                            await tool.call("add_to_cart",dish_id=new["id"],quantity=old["quantity"],action="replace",replace_dish_id=old["dish"]["id"],max_total=cap)
                            await make_preview("I've swapped the item. ")
                    elif "remove" in t:
                        old=next((x for x in existing["items"] if i.dish and i.dish.lower() in x["dish"]["name"].lower()),existing["items"][0])
                        v=await tool.call("add_to_cart",dish_id=old["dish"]["id"],action="remove")
                        if v["items"]: await make_preview()
                        else: state={};action="edited";reply="Removed the item. Your cart is empty."
                    else:
                        old=existing["items"][0]; cap=state.get("constraints",{}).get("budget")
                        await tool.call("add_to_cart",dish_id=old["dish"]["id"],quantity=i.quantity,action="set",max_total=cap)
                        await make_preview("Quantity updated. ")
                elif i.ambiguous:
                    action="clarify";reply="What are you in the mood for — a meal, a snack, or a dessert?"
                else:
                    # A specific unsafe request gets an honest refusal rather than an unrequested substitute.
                    if i.dish and any((needle in i.dish.lower() and a in profile.allergens+i.allergens) for needle,a in (("prawn","shellfish"),("crab","shellfish"),("egg","egg"),("peanut","peanut"))):
                        action="refused";reply=f"I can't add {i.dish} because it conflicts with your allergy restrictions. What other dish would you prefer?"
                    elif incompatible_named_dish(i,profile):
                        action="refused";reply=f"I can't add {i.dish} because the catalogue variants conflict with your diet or allergy restrictions. What other dish would you prefer?"
                    else:
                        total_cap=i.budget
                        price=(total_cap//i.quantity) if total_cap else (profile.budget//i.quantity if i.quantity<5 else None)
                        selection=await pick(tool,i,profile,price)
                        if not selection and total_cap is None and price is not None:
                            selection=await pick(tool,i,profile,None)
                        if not selection:
                            # Catalog gaps are not permission to silently substitute a different meal or city.
                            # A suggested alternative is read-only until the user explicitly accepts it.
                            if i.restaurant_name:
                                reason=f"I couldn't find an eligible restaurant called {i.restaurant_name} in {profile.city}."
                            elif i.dish:
                                reason=f"I couldn't find {i.dish} meeting your constraints in {profile.city}."
                            else:
                                reason=f"I couldn't find a matching {i.cuisine.lower() if i.cuisine else 'dish'} option in {profile.city}."
                            alternative=await find_alternative(tool,i,profile,price)
                            if alternative:
                                alt,suggestion=alternative
                                ar,ad=suggestion
                                state.pop("confirmation_id",None)
                                state["alternative"]={"dish_id":ad["id"],"restaurant_id":ar["id"],"constraints":alt.model_dump()}
                                amount=ad["price"]*alt.quantity
                                reply=reason+f" I can offer {alt.quantity} × {ad['name']} from {ar['name']} for ₹{amount} instead. This is a different choice; nothing has been added. Would you like that alternative?"
                                action="clarify" if i.restaurant_name else "alternative_offered"
                            else:
                                action="clarify" if i.restaurant_name else "refused"
                                question=("Which other restaurant or dish would you prefer?" if i.restaurant_name else
                                          "What other cuisine or dish would you prefer?" if i.cuisine else
                                          "Which dish or non-safety preference would you like to change?")
                                reply=reason+" "+question
                        else:
                            r,d=selection
                            # The selected dish is retrieved from the restaurant's safe menu, not invented.
                            menu=await tool.call("get_menu",restaurant_id=r["id"],query=d["name"],diet=i.diet,exclude_allergens=i.allergens,max_price=price if total_cap else None,max_eta_minutes=i.max_eta_minutes)
                            if not any(x["id"]==d["id"] for x in menu["dishes"]): raise ToolError("Selected dish is no longer available.")
                            await tool.call("add_to_cart",dish_id=d["id"],quantity=i.quantity,action="replace",max_total=total_cap)
                            state["constraints"]=i.model_dump()
                            prefix=""
                            if i.cuisine=="Chinese" and "soy" in profile.allergens+i.allergens: prefix="I've avoided all dishes marked with soy; here's a safe alternative. "
                            await make_preview(prefix)
        except ToolError as e:
            action="refused";message=re.sub(r"^Error executing tool [^:]+:\s*","",str(e)).strip()
            reply=("I couldn't cancel that order. "+message if re.search(r"\bcancel (?:my |the )?order\b",t) else message+" No order was placed.")
            if "confirmation" in reply.lower() or "cart changed" in reply.lower(): state.pop("confirmation_id",None)
        svc.save_state(uid,state)
        current=await tool.call("view_cart")
        result={"type":"done","reply":reply,"action":action,"cart":current,"preview":pending,"order":order,"tool_calls":tool.count,"latency_ms":round((time.perf_counter()-clock)*1000,2),"cost_usd":cost,"mode":mode}
        await emit(result)
        return result
