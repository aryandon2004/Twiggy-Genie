import asyncio, json, os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal
from fastapi import FastAPI, Depends, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import commerce as svc
from .models import *
from .mcp_server import mcp, mcp_app
from .agent import run_agent

@asynccontextmanager
async def lifespan(app):
    svc.init()
    async with mcp.session_manager.run():
        yield

app=FastAPI(title="Twiggy Commerce & Genie",version="1.0.0",lifespan=lifespan)

@app.exception_handler(svc.CommerceError)
async def commerce_error(request,exc): return JSONResponse(status_code=400,content={"detail":str(exc)})

def auth(authorization: Annotated[str|None,Header()]=None):
    token=authorization[7:].strip() if authorization and authorization.lower().startswith("bearer ") else ""
    uid=svc.authenticate(token)
    if not uid: raise HTTPException(401,"Invalid or missing bearer token",headers={"WWW-Authenticate":"Bearer"})
    return uid,token

User=Annotated[tuple[str,str],Depends(auth)]

@app.get("/api/health")
def health(): return {"status":"ok","restaurants":len(svc.RESTAURANTS),"dishes":len(svc.DISHES),"mcp":"/mcp"}

@app.post("/api/eval/token")
def eval_token(profile: Profile):
    if os.getenv("ENABLE_EVAL_TOKEN","true").lower() not in ("true","1","yes"): raise HTTPException(404,"Not found")
    return {"token":svc.create_user(profile)}

@app.post("/api/signup")
def signup(body: Signup): return {"token":svc.create_user(body.profile,body.email,body.password)}

@app.post("/api/login")
def login(body: Login): return {"token":svc.login(body.email,body.password)}

@app.get("/api/profile",response_model=Profile)
def profile(user:User): return svc.get_profile(user[0])

@app.put("/api/profile",response_model=Profile)
def change_profile(body:Profile,user:User): return svc.update_profile(user[0],body)

@app.get("/api/restaurants",response_model=SearchResult)
def restaurants(user:User,city:str|None=None,cuisine:str|None=None,query:str|None=None,restaurant_name:str|None=None,
                diet:Diet|None=None,veg_type:Literal["veg","egg","nonveg"]|None=None,max_price:int|None=Query(None,ge=0),
                min_rating:float|None=Query(None,ge=0,le=5),max_eta_minutes:int|None=Query(None,ge=1),
                min_spice:int|None=Query(None,ge=1,le=5),max_spice:int|None=Query(None,ge=1,le=5),
                exclude_allergens:list[str]|None=Query(None),open_only:bool=True,limit:int=Query(30,ge=1,le=120),sort_by:Literal["rating","eta","price"]="rating"):
    return svc.search(user[0],city,cuisine,query,restaurant_name,diet,veg_type,max_price,min_rating,max_eta_minutes,min_spice,max_spice,exclude_allergens,open_only,limit,sort_by)

@app.get("/api/restaurants/{restaurant_id}/menu",response_model=MenuResult)
def menu(restaurant_id:str,user:User): return svc.menu(user[0],restaurant_id)

@app.get("/api/cart",response_model=CartResult)
def cart(user:User): return svc.cart(user[0])

class CartEdit(BaseModel):
    dish_id:str=""
    quantity:int=Field(default=1,ge=0,le=100)
    action:Literal["add","set","remove","replace","clear"]="add"
    replace_dish_id:str|None=None
    max_total:int|None=Field(default=None,ge=0)

@app.post("/api/cart/items",response_model=CartResult)
def add(body:CartEdit,user:User): return svc.add(user[0],**body.model_dump())

@app.post("/api/orders/preview",response_model=PreviewResult)
def preview(user:User): return svc.preview(user[0])

class Place(BaseModel):
    confirmation_id:str
    confirm_high_value:bool=False
    confirm_over_budget:bool=False

@app.post("/api/orders",response_model=OrderResult)
def place(body:Place,user:User): return svc.place(user[0],**body.model_dump())

@app.get("/api/orders",response_model=list[OrderResult])
def order_list(user:User): return svc.orders(user[0])

@app.get("/api/orders/{order_id}",response_model=OrderResult)
def track(order_id:str,user:User): return svc.track(user[0],order_id)

@app.post("/api/orders/{order_id}/cancel",response_model=OrderResult)
def cancel(order_id:str,user:User): return svc.cancel(user[0],order_id)

@app.get("/api/orders/{order_id}/events")
async def order_events(order_id:str,user:User):
    svc.track(user[0],order_id)
    async def events():
        last=None
        for _ in range(240):
            result=svc.track(user[0],order_id).model_dump()
            if result["status"]!=last:
                yield f"data: {json.dumps(result)}\n\n";last=result["status"]
            if last in ("DELIVERED","CANCELLED"): return
            await asyncio.sleep(2)
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

# The SDK's HTTP client connects to the same remote MCP endpoint used by external clients.
@app.post("/api/chat")
async def chat(body:ChatRequest,user:User):
    queue=asyncio.Queue()
    async def emit(event): await queue.put(event)
    async def work():
        try: await run_agent(user[1],user[0],body.message,emit)
        except Exception:
            await emit({"type":"error","message":"Genie couldn't complete that request. No new order was authorized by this error. Check your cart or orders and try again."})
        finally: await queue.put(None)
    async def events():
        task=asyncio.create_task(work())
        try:
            while True:
                event=await queue.get()
                if event is None: break
                if event["type"]=="done":
                    # Stream the final natural-language reply as word chunks, then structured completion.
                    words=event["reply"].split(" ")
                    for start in range(0,len(words),4):
                        yield "data: "+json.dumps({"type":"text","delta":(" " if start else "")+" ".join(words[start:start+4])})+"\n\n"
                        await asyncio.sleep(.012)
                yield "data: "+json.dumps(event)+"\n\n"
        finally:
            if not task.done(): task.cancel()
    return StreamingResponse(events(),media_type="text/event-stream",headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

static=Path(__file__).resolve().parents[1]/"static"
@app.get("/",include_in_schema=False)
def home(): return FileResponse(static/"index.html")
app.mount("/static",StaticFiles(directory=static),name="static")
# Mount last so application routes aren't shadowed. MCP app's lifespan is run above.
app.mount("/",mcp_app)
